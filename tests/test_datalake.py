"""Testy scripts/datalake.py (stdlib unittest): py -3.12 -m unittest discover -s tests"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import datalake as dl  # noqa: E402

E1 = '{"schema_version": 1, "event_id": "0d8c9a1b-4b0b-4d47-86c6-2e0b5ccc178e", "sold_at": "2026-11-27T08:00:00+00:00", "performance_id": "P1", "price": 10.0}\n'
E2 = '{"schema_version": 1, "event_id": "24deb06d-ec98-4383-9c09-94aac97a4f48", "sold_at": "2026-11-28T23:30:00-02:00", "performance_id": "P2", "price": null}\n'
E3 = '{"schema_version": 1, "event_id": "158f1b91-2ddd-4221-872e-baad195b3679", "sold_at": "2026-11-28T10:00:00Z", "performance_id": "P3", "price": 5}\n'
BAD_VER = '{"schema_version": 2, "event_id": "e8301cad-d3ff-4f4f-955c-094806fa5696", "sold_at": "2026-11-28T10:00:00Z", "performance_id": "P4", "price": 1}\n'
NEG = '{"schema_version": 1, "event_id": "9438e2ff-9b6b-4d86-b812-fec607c166f2", "sold_at": "2026-11-28T10:00:00Z", "performance_id": "P5", "price": -1}\n'


class DataLakeTest(unittest.TestCase):
    def setUp(self):
        self.lake = Path(tempfile.mkdtemp())
        (self.lake / "landing" / "t").mkdir(parents=True)
        self.lf = self.lake / "landing" / "t" / "sales.jsonl"
        self.cfg = {"t/sales": {**dl.DATASETS["skupina1/theatre_sales"], "landing": ["landing/t/sales.jsonl"]}}

    def tearDown(self):
        for p in self.lake.rglob("*"):
            if p.is_file():
                os.chmod(p, 0o666)
        shutil.rmtree(self.lake)

    def run_ingest(self):
        return dl.cmd_ingest(self.lake, self.cfg, None)["datasets"]["t/sales"]

    def raw_lines(self):
        return [l for p in sorted((self.lake / "raw" / "t" / "sales").glob("*/part-*.jsonl"))
                for l in p.read_text(encoding="utf-8").splitlines(keepends=True)]

    def test_partitions_by_utc_day_and_keeps_bytes(self):
        self.lf.write_text(E1 + E2, encoding="utf-8")
        self.run_ingest()
        parts = sorted(p.parent.name for p in (self.lake / "raw" / "t" / "sales").glob("*/part-*.jsonl"))
        self.assertEqual(parts, ["dt=2026-11-27", "dt=2026-11-29"])  # 23:30-02:00 = 29. 11. UTC
        self.assertEqual(sorted(self.raw_lines()), sorted([E1, E2]))

    def test_rerun_is_idempotent_and_incremental(self):
        self.lf.write_text(E1, encoding="utf-8")
        self.run_ingest()
        self.assertEqual(self.run_ingest().get("new", 0), 0)
        with self.lf.open("a", encoding="utf-8") as f:
            f.write(E1 + E3)          # receiver re-delivered E1 (at-least-once) and added E3
        s = self.run_ingest()
        self.assertEqual((s["records"], s["new"], s["duplicates"]), (2, 1, 1))
        self.assertEqual(len(self.raw_lines()), 2)

    def test_partial_last_line_waits_in_append_mode(self):
        self.lf.write_text(E1 + E3[:20], encoding="utf-8")
        self.assertEqual(self.run_ingest()["new"], 1)
        with self.lf.open("a", encoding="utf-8") as f:
            f.write(E3[20:])
        self.assertEqual(self.run_ingest()["new"], 1)
        self.assertIn(E3, self.raw_lines())

    def test_invalid_records_go_to_quarantine_with_reason(self):
        self.lf.write_text(E1 + "{broken\n" + BAD_VER + NEG, encoding="utf-8")
        s = self.run_ingest()
        self.assertEqual((s["new"], s["invalid"]), (1, 3))
        q = [json.loads(l) for p in (self.lake / "quarantine").rglob("*.jsonl")
             for l in p.read_text(encoding="utf-8").splitlines()]
        reasons = sorted(r["reason"].split(":")[0].split(" (")[0] for r in q)
        self.assertEqual(reasons, ["invalid JSON", "price < 0", "unsupported schema_version 2"])
        self.assertEqual(sorted(r["landing_line"] for r in q), [2, 3, 4])

    def test_conflicting_duplicate_is_quarantined(self):
        self.lf.write_text(E1 + E1.replace("10.0", "11.0"), encoding="utf-8")
        s = self.run_ingest()
        self.assertEqual((s["new"], s["invalid"]), (1, 1))

    def test_verify_detects_tampering(self):
        self.lf.write_text(E1, encoding="utf-8")
        self.run_ingest()
        dl.cmd_catalog(self.lake, self.cfg)
        self.assertEqual(dl.cmd_verify(self.lake), 0)
        part = next((self.lake / "raw").rglob("part-*.jsonl"))
        os.chmod(part, 0o666)
        part.write_text(E1.replace("10.0", "99.0"), encoding="utf-8")
        self.assertEqual(dl.cmd_verify(self.lake), 1)

    def test_landing_rewrite_is_refused(self):
        self.lf.write_text(E1 + E3, encoding="utf-8")
        self.run_ingest()
        self.lf.write_text(E2, encoding="utf-8")     # shorter = truncated/rotated
        self.assertEqual(self.run_ingest().get("new", 0), 0)

    def test_sql_tuple_parser(self):
        self.assertEqual(dl.sql_tuple("1, 'O''Hare, US', null, 48.00"), ["1", "O'Hare, US", None, "48.00"])


# príklady správ z návodu skupiny 2 (Pripojenie_k_datam_skupina_Cajko_Dziak_Kontur.pdf)
T2_FLIGHT = {"schema_version": 1, "event_id": "flight-123", "bundle_id": 123,
             "sold_at": "2026-10-09T08:00:12+02:00", "ticket_id": "0e8b40e6462a7b5c930c9cee",
             "source": "eSky.sk", "from": "VIE", "to": "MUC", "departure_local": "2026-10-10T09:25",
             "arrival": "2026-10-10T10:25+02:00", "airline": "Austrian", "flight_number": "OS 183",
             "stops": 0, "price_eur": 320.61, "currency": "EUR"}
T2_THEATRE = {"schema_version": 1, "event_id": "theatre-123", "bundle_id": 123,
              "sold_at": "2026-10-09T08:00:12+02:00", "perf_id": 16113, "title": "1. Kammerkonzert",
              "venue": "Allerheiligen Hofkirche", "type": "Konzert", "starts_at": "2026-10-10T19:00+02:00",
              "category": 2, "seat_no": 14, "price_eur": 21.0, "currency": "EUR"}


class Team2ValidatorTest(unittest.TestCase):
    def test_flight_example_is_valid(self):
        key, ts = dl.v_team2_flight(dict(T2_FLIGHT))
        self.assertEqual(key, "flight-123")
        self.assertEqual(ts.isoformat(), "2026-10-09T08:00:12+02:00")

    def test_theatre_example_is_valid(self):
        key, _ = dl.v_team2_theatre(dict(T2_THEATRE))
        self.assertEqual(key, "theatre-123")

    def test_unknown_fields_are_ignored(self):
        dl.v_team2_flight(dict(T2_FLIGHT, new_field="x"))   # návod: nové polia môžu pribudnúť

    def test_invalid_records_are_rejected(self):
        bad = [dict(T2_FLIGHT, event_id="theatre-1"), dict(T2_FLIGHT, price_eur=-1),
               dict(T2_FLIGHT, **{"from": "Vienna"}), dict(T2_FLIGHT, currency="HUF"),
               dict(T2_FLIGHT, schema_version=9)]
        for d in bad:
            with self.assertRaises(dl.Invalid, msg=d):
                dl.v_team2_flight(d)
        with self.assertRaises(dl.Invalid):
            dl.v_team2_theatre(dict(T2_THEATRE, starts_at="zajtra"))

    def test_datasets_are_registered(self):
        for name in ("skupina2/flight_sales", "skupina2/theatre_sales"):
            self.assertEqual(dl.DATASETS[name]["receiver"], "scripts/prijimac_skupina2.py")


if __name__ == "__main__":
    unittest.main()
