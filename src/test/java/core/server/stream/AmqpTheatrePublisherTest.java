package core.server.stream;

import com.fasterxml.jackson.databind.ObjectMapper;
import core.entity.LaScala;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.test.util.ReflectionTestUtils;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

class AmqpTheatrePublisherTest {

    private static LaScala snapshot(long id, String scrapedAt, Integer sold) {
        LaScala event = new LaScala();
        event.setId(id);
        event.setEventId("18662");
        event.setTitle("Giselle");
        event.setCategory("Ballet");
        event.setStartsAt(OffsetDateTime.parse("2026-12-19T20:00:00+01:00"));
        event.setScrapedAt(Instant.parse(scrapedAt));
        event.setMinPrice(new BigDecimal("10.00"));
        event.setMaxPrice(new BigDecimal("180.00"));
        event.setCurrency("EUR");
        event.setSimulatedSoldTickets(sold);
        event.setSimulatedSoldPrice(sold != null && sold > 0 ? new BigDecimal("95.40") : null);
        return event;
    }

    @Test
    void eventIdIsUniquePerSnapshot() {
        String first = AmqpTheatrePublisher.eventId(snapshot(25315, "2026-12-06T10:00:00Z", 1));
        String second = AmqpTheatrePublisher.eventId(snapshot(25400, "2026-12-06T10:15:00Z", 1));
        assertEquals("theatre-18662-25315", first);
        assertNotEquals(first, second);
    }

    @Test
    void payloadCarriesSimulatedSale() {
        Map<String, Object> msg = AmqpTheatrePublisher.payload(snapshot(25315, "2026-12-06T10:00:00Z", 3));
        assertEquals(2, msg.get("schema_version"));
        assertEquals(3, msg.get("sold_tickets"));
        assertEquals(95.40, msg.get("price_eur"));
        assertEquals(1, msg.get("category"));
    }

    @Test
    void snapshotsWithoutSaleAreNotPublished() {
        RabbitTemplate rabbit = mock(RabbitTemplate.class);
        AmqpTheatrePublisher publisher = new AmqpTheatrePublisher(new ObjectMapper(), rabbit);
        ReflectionTestUtils.setField(publisher, "enabled", true);
        ReflectionTestUtils.setField(publisher, "team", "team9");
        publisher.initializeExchange();

        publisher.publishTheatre(snapshot(1, "2026-12-06T10:00:00Z", 0));
        verifyNoInteractions(rabbit);
        publisher.publishTheatre(snapshot(2, "2026-12-06T10:15:00Z", 4));
        verify(rabbit, times(1)).convertAndSend(eq("di.team9.theatre"), eq("theatre.sales"), anyString());
    }
}
