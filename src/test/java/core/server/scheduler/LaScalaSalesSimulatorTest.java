package core.server.scheduler;

import core.entity.LaScala;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class LaScalaSalesSimulatorTest {
    private final LaScalaStorage storage = mock(LaScalaStorage.class);
    private final LaScalaSalesSimulator simulator = new LaScalaSalesSimulator(storage);

    LaScalaSalesSimulatorTest() {
        ReflectionTestUtils.setField(simulator, "enabled", true);
        ReflectionTestUtils.setField(simulator, "capacity", 2000);
        ReflectionTestUtils.setField(simulator, "seed", 42L);
    }

    private static LaScala event(int availableSeats) {
        LaScala event = new LaScala();
        event.setEventId("18662");
        event.setStartsAt(OffsetDateTime.parse("2026-12-19T20:00:00+01:00"));
        event.setScrapedAt(Instant.parse("2026-12-06T10:00:00Z"));
        event.setMinPrice(new BigDecimal("10.00"));
        event.setMaxPrice(new BigDecimal("180.00"));
        event.setAvailableSeats(availableSeats);
        return event;
    }

    @Test
    void soldIsDropInAvailabilityAgainstSnapshotOfSameMethod() {
        when(storage.findPreviousAvailableSeats(eq("18662"), any(), eq(LaScalaSalesSimulator.METHOD)))
                .thenReturn(Optional.of(120));
        LaScala event = event(100);
        simulator.simulate(event);
        assertEquals(20, event.getSimulatedSoldTickets());
        assertEquals(LaScalaSalesSimulator.METHOD, event.getSimulationMethod());
        BigDecimal price = event.getSimulatedSoldPrice();
        assertTrue(price.compareTo(new BigDecimal("10")) >= 0 && price.compareTo(new BigDecimal("180")) <= 0);
    }

    @Test
    void firstSnapshotAfterSeatCountingChangeIsNotASale() {
        // older snapshots (old per-tariff seat count, old method) are not visible to the v2 lookup
        when(storage.findPreviousAvailableSeats(eq("18662"), any(), eq(LaScalaSalesSimulator.METHOD)))
                .thenReturn(Optional.empty());
        LaScala event = event(100);
        simulator.simulate(event);
        assertEquals(0, event.getSimulatedSoldTickets());
        assertNull(event.getSimulatedSoldPrice());
    }
}
