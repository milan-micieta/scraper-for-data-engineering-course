package core.server.stream;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.time.Instant;
import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Converts prices to EUR using the ECB daily reference rates (same source as the DWH).
 * Rates are cached; if they cannot be loaded, {@link #toEur} returns {@code null} instead of a wrong value.
 */
@Component
public class EcbExchangeRates {
    private static final Logger log = LoggerFactory.getLogger(EcbExchangeRates.class);
    private static final Pattern RATE = Pattern.compile(
            "currency=['\"]([A-Z]{3})['\"]\\s+rate=['\"]([0-9.]+)['\"]");
    private static final Duration REFRESH = Duration.ofHours(6);
    private static final Duration RETRY_AFTER_FAILURE = Duration.ofMinutes(15);

    private final String url;
    private Map<String, BigDecimal> rates = Map.of();
    private Instant loadedAt = Instant.EPOCH;
    private Instant lastAttempt = Instant.EPOCH;

    public EcbExchangeRates(
            @Value("${ecb.rates-url:https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml}") String url) {
        this.url = url;
    }

    /** Amount in EUR (2 decimals), or {@code null} if the currency rate is unknown. */
    public synchronized BigDecimal toEur(BigDecimal amount, String currency) {
        if (amount == null) {
            return null;
        }
        if (currency == null || "EUR".equalsIgnoreCase(currency)) {
            return amount.setScale(2, RoundingMode.HALF_UP);
        }
        refreshIfStale();
        BigDecimal rate = rates.get(currency.toUpperCase());
        return rate == null ? null : amount.divide(rate, 2, RoundingMode.HALF_UP);
    }

    private void refreshIfStale() {
        Instant now = Instant.now();
        boolean stale = now.isAfter(loadedAt.plus(REFRESH));
        if (!stale || now.isBefore(lastAttempt.plus(RETRY_AFTER_FAILURE))) {
            return;
        }
        lastAttempt = now;
        try {
            HttpResponse<String> response = HttpClient.newBuilder()
                    .connectTimeout(Duration.ofSeconds(10)).build()
                    .send(HttpRequest.newBuilder(URI.create(url)).timeout(Duration.ofSeconds(10)).build(),
                            HttpResponse.BodyHandlers.ofString());
            Map<String, BigDecimal> parsed = parse(response.body());
            if (response.statusCode() != 200 || parsed.isEmpty()) {
                throw new IllegalStateException("HTTP " + response.statusCode() + ", " + parsed.size() + " rates");
            }
            rates = parsed;
            loadedAt = now;
        } catch (Exception e) {
            if (e instanceof InterruptedException) {
                Thread.currentThread().interrupt();
            }
            log.warn("ECB rates could not be loaded ({}); keeping {} cached rate(s)", e.getMessage(), rates.size());
        }
    }

    static Map<String, BigDecimal> parse(String xml) {
        Map<String, BigDecimal> parsed = new HashMap<>();
        if (xml == null) {
            return parsed;
        }
        Matcher m = RATE.matcher(xml);
        while (m.find()) {
            parsed.put(m.group(1), new BigDecimal(m.group(2)));
        }
        return parsed;
    }

    /** For tests: use fixed rates instead of downloading them. */
    synchronized void setRates(Map<String, BigDecimal> fixed) {
        rates = Map.copyOf(fixed);
        loadedAt = Instant.now();
    }
}
