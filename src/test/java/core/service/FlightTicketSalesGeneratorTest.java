package core.service;

import core.entity.FlightPrice;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

class FlightTicketSalesGeneratorTest {
    private static final LocalDateTime DEPARTURE = LocalDateTime.of(2026, 11, 19, 16, 20);

    private static FlightPrice flight(Instant scrapedAt) {
        FlightPrice price = new FlightPrice();
        price.setSource("kiwi");
        price.setOrigin("Bratislava, SK");
        price.setDestination("milan-italy");
        price.setDepartureTime(DEPARTURE);
        price.setPrice(new BigDecimal("19.00"));
        price.setCurrency("EUR");
        price.setScrapedAt(scrapedAt);
        return price;
    }

    /** Hourly scrapes over the whole 60-day horizon; returns total sold. */
    private static int sellWholeHorizon(FlightTicketSalesGenerator generator) {
        Instant departureUtc = DEPARTURE.atZone(FlightTicketSalesGenerator.DEPARTURE_ZONE).toInstant();
        int total = 0;
        for (Instant t = departureUtc.minus(Duration.ofDays(60)); t.isBefore(departureUtc);
             t = t.plus(Duration.ofHours(1))) {
            FlightPrice price = flight(t);
            generator.generate(List.of(price));
            total += price.getSimulatedSoldTickets();
        }
        return total;
    }

    @Test
    void cumulativeSalesNeverExceedCapacity() {
        FlightTicketSalesGenerator generator = new FlightTicketSalesGenerator(true, 5, 42, 900);
        Instant start = DEPARTURE.minusDays(30).toInstant(java.time.ZoneOffset.UTC);
        int total = 0;
        for (int i = 0; i < 20; i++) {
            FlightPrice price = flight(start.plus(Duration.ofHours(100L * i)));
            generator.generate(List.of(price));
            assertTrue(price.getSimulatedSoldTickets() >= 0);
            total += price.getSimulatedSoldTickets();
        }
        assertEquals(5, total);
    }

    @Test
    void salesAlreadyStoredInDbCountTowardsCapacity() {
        FlightTicketSalesGenerator generator =
                new FlightTicketSalesGenerator(true, 189, 42, 900, price -> 189);
        FlightPrice price = flight(DEPARTURE.minusDays(1).toInstant(java.time.ZoneOffset.UTC));
        generator.generate(List.of(price));
        assertEquals(0, price.getSimulatedSoldTickets());
        assertEquals(FlightTicketSalesGenerator.METHOD, price.getSimulationMethod());
    }

    @Test
    void expectedSalesOverHorizonMatchCapacity() {
        int total = sellWholeHorizon(new FlightTicketSalesGenerator(true, 189, 42, 900));
        // E[total] = capacity; the old unscaled rate gave ~1440 tickets
        assertTrue(total > 150 && total <= 189, "total=" + total);
    }

    @Test
    void departureTimeIsInterpretedAsLocalCentralEuropeanTime() {
        // 31. 7. 10:00 CEST = 08:00 UTC -> 718 h, not 720 h as with UTC
        Instant scrapedAt = Instant.parse("2026-07-01T10:00:00Z");
        double demand = FlightTicketSalesGenerator.demandAt(scrapedAt, LocalDateTime.of(2026, 7, 31, 10, 0));
        assertEquals(1.0 - 718 / 1440.0 * 0.8, demand, 1e-9);
    }
}
