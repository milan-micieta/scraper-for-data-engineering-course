package core.service;

import core.entity.FlightPrice;

import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.List;
import java.util.SplittableRandom;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.function.ToIntFunction;

/**
 * Generates clearly labelled synthetic sales snapshots for flights.
 *
 * <p>The hourly sales rate is scaled so that a flight observed over the whole
 * 60-day horizon sells {@code capacity} tickets in expectation, and the
 * cumulative sales of one flight never exceed {@code capacity}.
 */
public class FlightTicketSalesGenerator {
    public static final String METHOD = "incremental-per-scrape-deterministic-v2";
    /** All origins (VIE, BUD, BTS, KSC) are in CET/CEST; departure_time is airport-local. */
    static final ZoneId DEPARTURE_ZONE = ZoneId.of("Europe/Bratislava");
    private static final double HORIZON_HOURS = 24.0 * 60.0;
    /** Integral of (0.25 + 1.25 * demand) over the 60-day horizon = 1440 tickets. */
    private static final double UNSCALED_HORIZON_TICKETS = 1440.0;

    private final boolean enabled;
    private final int capacity;
    private final long seed;
    private final long defaultIntervalSeconds;
    private final ToIntFunction<FlightPrice> soldSoFarLoader;
    private final ConcurrentMap<String, Instant> lastScrapedAt = new ConcurrentHashMap<>();
    private final ConcurrentMap<String, Integer> soldSoFar = new ConcurrentHashMap<>();

    public FlightTicketSalesGenerator(boolean enabled, int capacity, long seed,
                                      long defaultIntervalSeconds) {
        this(enabled, capacity, seed, defaultIntervalSeconds, price -> 0);
    }

    /**
     * @param soldSoFarLoader returns tickets already sold for the flight (from the DB), called once
     *                        per flight after application start so the capacity survives restarts
     */
    public FlightTicketSalesGenerator(boolean enabled, int capacity, long seed,
                                      long defaultIntervalSeconds,
                                      ToIntFunction<FlightPrice> soldSoFarLoader) {
        if (capacity < 1) {
            throw new IllegalArgumentException("flight.sales-simulation.capacity must be positive");
        }
        if (defaultIntervalSeconds < 1) {
            throw new IllegalArgumentException(
                    "flight.sales-simulation.default-interval-seconds must be positive");
        }
        this.enabled = enabled;
        this.capacity = capacity;
        this.seed = seed;
        this.defaultIntervalSeconds = defaultIntervalSeconds;
        this.soldSoFarLoader = soldSoFarLoader;
    }

    public void generate(List<FlightPrice> prices) {
        if (!enabled || prices == null) {
            return;
        }
        for (FlightPrice price : prices) {
            if (price.getDepartureTime() == null || price.getOrigin() == null
                    || price.getDestination() == null) {
                throw new IllegalArgumentException("Cannot generate sales for an incomplete flight");
            }
            Instant scrapedAt = price.getScrapedAt() == null ? Instant.now() : price.getScrapedAt();
            String flightKey = price.getSource() + "|" + price.getOrigin() + "|"
                    + price.getDestination() + "|"
                    + price.getDepartureTime();
            Instant previousScrape = lastScrapedAt.put(flightKey, scrapedAt);
            long intervalSeconds = previousScrape == null
                    ? defaultIntervalSeconds
                    : Math.max(0, scrapedAt.getEpochSecond() - previousScrape.getEpochSecond());
            int drawn = ticketsSoldDuring(intervalSeconds, scrapedAt, price.getDepartureTime(), flightKey);
            int alreadySold = soldSoFar.computeIfAbsent(flightKey, k -> soldSoFarLoader.applyAsInt(price));
            int sold = Math.max(0, Math.min(drawn, capacity - alreadySold));
            soldSoFar.put(flightKey, alreadySold + sold);

            price.setSimulatedSoldTickets(sold);
            price.setSimulationCapacity(capacity);
            price.setSimulationSeed(String.valueOf(seed));
            price.setSimulationMethod(METHOD);
        }
    }

    private int ticketsSoldDuring(long intervalSeconds, Instant scrapedAt,
                                  LocalDateTime departure, String flightKey) {
        if (intervalSeconds == 0) {
            return 0;
        }
        double demand = demandAt(scrapedAt, departure);
        double ticketsPerHour = (0.25 + demand * 1.25) * capacity / UNSCALED_HORIZON_TICKETS;
        double expectedTickets = intervalSeconds / 3600.0 * ticketsPerHour;
        long timeBucket = scrapedAt.getEpochSecond() / defaultIntervalSeconds;
        long randomSeed = seed ^ (long) flightKey.hashCode() ^ timeBucket;
        double randomPart = new SplittableRandom(randomSeed).nextDouble();
        return Math.max(0, (int) Math.floor(expectedTickets + randomPart));
    }

    static double demandAt(Instant scrapedAt, LocalDateTime departure) {
        long hoursUntilDeparture = Duration.between(
                scrapedAt, departure.atZone(DEPARTURE_ZONE).toInstant()).toHours();
        if (hoursUntilDeparture <= 0) {
            return 1.0;
        }
        return Math.max(0.1, Math.min(1.0,
                1.0 - (hoursUntilDeparture / HORIZON_HOURS) * 0.8));
    }
}
