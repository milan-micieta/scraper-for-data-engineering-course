import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "main" / "python"))
from stream_subscriber import JsonlStore, parse_flight_payload, parse_rss


RSS = """<?xml version="1.0"?><rss><channel><item>
<title>Činohra</title><guid>ticket-1-event-2-production-3</guid>
<pubDate>2026-10-10T12:00:00+00:00</pubDate><category>Drama</category>
<description><![CDATA[<p>Venue:Malá scéna</p><p>Availability:53/145</p>
<p>Pricing:</p><ul><li>Zóna 1:17.00 EUR</li></ul>]]></description>
</item></channel></rss>"""


class StreamSubscriberTests(unittest.TestCase):
    def test_parses_rss_description(self):
        item = parse_rss(RSS)[0]
        self.assertEqual(item["guid"], "ticket-1-event-2-production-3")
        self.assertEqual(item["details"]["Venue"], "Malá scéna")
        self.assertEqual(item["details"]["Availability"], "53/145")
        self.assertEqual(item["details"]["Pricing"], ["Zóna 1:17.00 EUR"])

    def test_validates_flight_snapshot(self):
        self.assertEqual(parse_flight_payload('[{"price": 12}]')[0]["price"], 12)
        with self.assertRaises(ValueError):
            parse_flight_payload('{"price": 12}')

    def test_jsonl_store_deduplicates_and_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            record = {"topic": "DI/plane_new", "flights": []}
            store = JsonlStore(directory)
            self.assertTrue(store.append_once("flights", record))
            self.assertFalse(store.append_once("flights", record))
            restarted = JsonlStore(directory)
            self.assertFalse(restarted.append_once("flights", record))
            self.assertEqual(len(Path(directory, "flights.jsonl").read_text().splitlines()), 1)
            json.loads(Path(directory, "flights.jsonl").read_text())


if __name__ == "__main__":
    unittest.main()
