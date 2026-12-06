package core.server.stream;

import com.fasterxml.jackson.databind.ObjectMapper;
import core.entity.FlightPrice;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

class MqttFlightPublisherTest {

    private static FlightPrice ryanairBudapest(Integer sold) {
        FlightPrice price = new FlightPrice();
        price.setId(195049L);
        price.setSource("ryanair");
        price.setOrigin("Budapest");
        price.setDestination("milan-italy");
        price.setDepartureTime(LocalDateTime.of(2026, 12, 19, 6, 30));
        price.setPrice(new BigDecimal("7400.00"));
        price.setCurrency("HUF");
        price.setScrapedAt(Instant.parse("2026-12-06T10:00:00Z"));
        price.setSimulatedSoldTickets(sold);
        return price;
    }

    @Test
    void payloadConvertsToEurAndCarriesSoldTickets() {
        EcbExchangeRates rates = new EcbExchangeRates("http://unused");
        rates.setRates(Map.of("HUF", new BigDecimal("370.00")));
        FlightPrice price = ryanairBudapest(2);

        Map<String, Object> msg = MqttFlightPublisher.payload(price, rates.toEur(price.getPrice(), "HUF"));

        assertEquals(2, msg.get("schema_version"));
        assertEquals("flight-195049", msg.get("event_id"));
        assertEquals(2, msg.get("sold_tickets"));
        assertEquals(20.0, msg.get("price_eur"));
        assertEquals(7400.0, msg.get("price"));
        assertEquals("HUF", msg.get("currency"));
        assertEquals("BUD", msg.get("from"));
    }

    @Test
    void priceEurIsNullWhenRateUnknown() {
        Map<String, Object> msg = MqttFlightPublisher.payload(ryanairBudapest(1), null);
        assertTrue(msg.containsKey("price_eur"));
        assertNull(msg.get("price_eur"));
    }

    @Test
    void ticketIdIsDeterministicForRedelivery() {
        FlightPrice price = ryanairBudapest(1);
        String ticketId = (String) MqttFlightPublisher.payload(price, null).get("ticket_id");
        assertEquals(ticketId, MqttFlightPublisher.payload(price, null).get("ticket_id"));
        assertEquals(24, ticketId.length());
    }

    @Test
    void snapshotsWithoutSaleAreNotPublished() {
        assertFalse(MqttFlightPublisher.hasSale(ryanairBudapest(0)));
        assertFalse(MqttFlightPublisher.hasSale(ryanairBudapest(null)));
        assertTrue(MqttFlightPublisher.hasSale(ryanairBudapest(1)));
    }

    @Test
    void messageWithoutConnectionIsCountedAsDropped() {
        MqttFlightPublisher publisher =
                new MqttFlightPublisher(new ObjectMapper(), new EcbExchangeRates("http://unused"));
        ReflectionTestUtils.setField(publisher, "enabled", true);

        publisher.publishFlight(ryanairBudapest(0));
        assertEquals(0, publisher.droppedMessages());
        publisher.publishFlight(ryanairBudapest(3));
        assertEquals(1, publisher.droppedMessages());
    }
}
