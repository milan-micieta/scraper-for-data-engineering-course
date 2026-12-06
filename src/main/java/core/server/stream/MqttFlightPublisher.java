package core.server.stream;

import com.fasterxml.jackson.databind.ObjectMapper;
import core.entity.FlightPrice;
import org.eclipse.paho.client.mqttv3.DisconnectedBufferOptions;
import org.eclipse.paho.client.mqttv3.IMqttActionListener;
import org.eclipse.paho.client.mqttv3.IMqttDeliveryToken;
import org.eclipse.paho.client.mqttv3.IMqttToken;
import org.eclipse.paho.client.mqttv3.MqttAsyncClient;
import org.eclipse.paho.client.mqttv3.MqttCallback;
import org.eclipse.paho.client.mqttv3.MqttConnectOptions;
import org.eclipse.paho.client.mqttv3.MqttException;
import org.eclipse.paho.client.mqttv3.MqttMessage;
import org.eclipse.paho.client.mqttv3.persist.MqttDefaultFilePersistence;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Publikuje simulovaný predaj leteniek do MQTT brokera CloudAMQP.
 * Topic: di/{team}/flights (QoS 1).
 *
 * Formát (schema_version 2) vychádza zo špecifikácie SKUPINA2; 1 správa = predaj
 * {@code sold_tickets > 0} lístkov z jedného snapshotu (snapshoty s 0 predajom sa neposielajú):
 * {"schema_version":2, "event_id":"flight-<id>", "bundle_id":..., "sold_at":"...",
 *  "ticket_id":"<deterministický z event_id>", "source":"kiwi|ryanair", "from":"VIE", "to":"MIL",
 *  "departure_local":"...", "arrival":null, "airline":"", "flight_number":"", "stops":0,
 *  "sold_tickets":1, "price_eur":19.0, "price":19.0, "currency":"EUR"}
 * {@code price_eur} je prepočet kurzom ECB (null, ak kurz nie je k dispozícii),
 * {@code price} a {@code currency} sú pôvodná cena a mena zo zdroja.
 *
 * Doručenie: stabilné clientId + cleanSession=false + súborová persistencia, správy počas
 * výpadku spojenia sa bufferujú. Chyba MQTT nikdy nezhodí zber dát – zaloguje sa a započíta.
 */
@Component
public class MqttFlightPublisher {
    private static final Logger log = LoggerFactory.getLogger(MqttFlightPublisher.class);
    private static final DateTimeFormatter LOCAL_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm");
    static final int SCHEMA_VERSION = 2;

    private final ObjectMapper mapper;
    private final EcbExchangeRates rates;
    private final AtomicLong dropped = new AtomicLong();
    private MqttAsyncClient client;

    @Value("${mqtt.enabled:false}")
    private boolean enabled;
    @Value("${mqtt.host:swallow.lmq.cloudamqp.com}")
    private String host;
    @Value("${mqtt.port:8883}")
    private int port;
    @Value("${mqtt.username:}")
    private String username;
    @Value("${mqtt.password:}")
    private String password;
    @Value("${mqtt.team:team9}")
    private String team;
    @Value("${mqtt.client-id:}")
    private String configuredClientId;
    @Value("${mqtt.persistence-dir:${java.io.tmpdir}/team9-mqtt-persistence}")
    private String persistenceDir;

    private String topic;

    public MqttFlightPublisher(ObjectMapper mapper, EcbExchangeRates rates) {
        this.mapper = mapper;
        this.rates = rates;
    }

    @PostConstruct
    public void init() {
        if (!enabled) {
            log.info("MQTT flight publisher disabled");
            return;
        }
        this.topic = "di/" + team + "/flights";
        try {
            // Stabilné clientId: broker po reštarte obnoví reláciu (cleanSession=false).
            String clientId = configuredClientId.isBlank() ? team + "-producer" : configuredClientId;
            MqttConnectOptions options = new MqttConnectOptions();
            options.setCleanSession(false);
            options.setConnectionTimeout(15);
            options.setKeepAliveInterval(60);
            options.setAutomaticReconnect(true);
            options.setMaxInflight(1000);
            options.setUserName(username);
            options.setPassword(password.toCharArray());
            // Súborová persistencia: nepotvrdené QoS 1 správy prežijú reštart aplikácie.
            client = new MqttAsyncClient("ssl://" + host + ":" + port, clientId,
                    new MqttDefaultFilePersistence(persistenceDir));
            DisconnectedBufferOptions buffer = new DisconnectedBufferOptions();
            buffer.setBufferEnabled(true);
            buffer.setBufferSize(10_000);
            buffer.setPersistBuffer(true);
            buffer.setDeleteOldestMessages(false);
            client.setBufferOpts(buffer);
            client.setCallback(new MqttCallback() {
                @Override
                public void connectionLost(Throwable cause) {
                    log.warn("MQTT connection lost: {}", cause != null ? cause.getMessage() : "unknown");
                }

                @Override
                public void messageArrived(String t, MqttMessage m) {
                    // We only publish; ignore received messages.
                }

                @Override
                public void deliveryComplete(IMqttDeliveryToken d) {
                    // QoS 1 ack received
                }
            });
            client.connect(options).waitForCompletion(30_000);
            log.info("MQTT connected to {}:{} topic={} clientId={}", host, port, topic, clientId);
        } catch (MqttException e) {
            log.error("MQTT connect failed - flight streaming disabled: {}", e.getMessage());
            closeQuietly();
            client = null;
        }
    }

    /** Publishes the simulated sale of one flight snapshot; snapshots without a sale are skipped. */
    public void publishFlight(FlightPrice price) {
        if (!enabled || !hasSale(price)) {
            return;
        }
        if (client == null) {
            drop(price, "MQTT client not connected");
            return;
        }
        try {
            Map<String, Object> msg = payload(price,
                    rates.toEur(price.getPrice(), price.getCurrency()));
            String json = mapper.writeValueAsString(msg);
            MqttMessage mqttMsg = new MqttMessage(json.getBytes(StandardCharsets.UTF_8));
            mqttMsg.setQos(1);
            mqttMsg.setRetained(false);
            // Pri výpadku spojenia (automaticReconnect) správu Paho uloží do buffra a odošle po reconnecte.
            client.publish(topic, mqttMsg, null, new IMqttActionListener() {
                @Override
                public void onSuccess(IMqttToken token) {
                    log.debug("MQTT: published flight {}", price.getId());
                }

                @Override
                public void onFailure(IMqttToken token, Throwable e) {
                    drop(price, e != null ? e.getMessage() : "unknown");
                }
            });
        } catch (Exception e) {
            drop(price, e.getMessage());
        }
    }

    /** Number of messages that could not be handed to the broker or buffer since start. */
    public long droppedMessages() {
        return dropped.get();
    }

    private void drop(FlightPrice price, String reason) {
        long total = dropped.incrementAndGet();
        log.error("MQTT: flight {} NOT published ({}); dropped since start: {}", price.getId(), reason, total);
    }

    static boolean hasSale(FlightPrice price) {
        return price.getSimulatedSoldTickets() != null && price.getSimulatedSoldTickets() > 0;
    }

    /** Message body (schema_version 2); {@code priceEur} is null if no EUR rate is available. */
    static Map<String, Object> payload(FlightPrice price, BigDecimal priceEur) {
        String eventId = "flight-" + price.getId();
        Map<String, Object> msg = new LinkedHashMap<>();
        msg.put("schema_version", SCHEMA_VERSION);
        msg.put("event_id", eventId);
        msg.put("bundle_id", bundleId(price));
        msg.put("sold_at", price.getScrapedAt() != null ? price.getScrapedAt().toString() : "");
        // Deterministické: opakované doručenie tej istej správy má rovnaké ticket_id.
        msg.put("ticket_id", UUID.nameUUIDFromBytes(eventId.getBytes(StandardCharsets.UTF_8))
                .toString().replace("-", "").substring(0, 24));
        msg.put("source", price.getSource() != null ? price.getSource() : "kiwi");
        msg.put("from", toIata(price.getOrigin()));
        msg.put("to", toIata(price.getDestination()));
        msg.put("departure_local", price.getDepartureTime() != null
                ? price.getDepartureTime().format(LOCAL_FMT) : "");
        msg.put("arrival", null);
        msg.put("airline", "");
        msg.put("flight_number", "");
        msg.put("stops", 0);
        msg.put("sold_tickets", price.getSimulatedSoldTickets());
        msg.put("price_eur", priceEur != null ? priceEur.doubleValue() : null);
        msg.put("price", price.getPrice() != null ? price.getPrice().doubleValue() : null);
        msg.put("currency", price.getCurrency() != null ? price.getCurrency() : "EUR");
        return msg;
    }

    /** Deterministic bundle ID based on route + date. */
    private static long bundleId(FlightPrice price) {
        String key = (price.getSource() != null ? price.getSource() : "kiwi") + "|"
                + (price.getOrigin() != null ? price.getOrigin() : "") + "|"
                + (price.getDestination() != null ? price.getDestination() : "") + "|"
                + (price.getDepartureTime() != null ? price.getDepartureTime().toString() : "");
        return Math.abs((long) key.hashCode()) & 0x7FFFFFFF;
    }

    /** Maps origin/destination label to IATA-like 3-letter code. */
    static String toIata(String label) {
        if (label == null || label.isBlank()) return "";
        if (label.length() == 3 && label.equals(label.toUpperCase())) {
            return label;
        }
        String lower = label.toLowerCase();
        if (lower.contains("vienna") || lower.contains("wien")) return "VIE";
        if (lower.contains("budapest") || lower.contains("hungary")) return "BUD";
        if (lower.contains("bratislava") || lower.contains("slovakia")) return "BTS";
        if (lower.contains("kosice")) return "KSC";
        if (lower.contains("milan") || lower.contains("italy")) return "MIL";
        if (lower.contains("munich") || lower.contains("munchen")) return "MUC";
        if (lower.contains("london")) return "LON";
        String letters = label.replaceAll("[^a-zA-Z]", "");
        return letters.substring(0, Math.min(3, letters.length())).toUpperCase();
    }

    @PreDestroy
    public void shutdown() {
        if (client != null) {
            try {
                if (client.isConnected()) {
                    client.disconnect().waitForCompletion(10_000);
                }
            } catch (MqttException e) {
                log.warn("MQTT disconnect: {}", e.getMessage());
            }
            closeQuietly();
        }
    }

    private void closeQuietly() {
        if (client == null) {
            return;
        }
        try {
            client.close();
        } catch (MqttException e) {
            log.warn("MQTT close: {}", e.getMessage());
        }
    }
}
