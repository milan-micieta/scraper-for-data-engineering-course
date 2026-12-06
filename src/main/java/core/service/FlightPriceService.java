package core.service;

import core.entity.FlightPrice;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

public interface FlightPriceService {
    void addFlightTicket(List<FlightPrice> prices);
    List<FlightPrice> getFlightTicket(String origin, String destination, LocalDate departureDate, String source);
    List<FlightPrice> getActiveLatestFlightTickets(String origin, String destination, LocalDate departureDate,
                                                   String source);

    /** Tickets already sold by the current generator method for the same flight (0 if none). */
    int sumSimulatedSoldTickets(FlightPrice flight);

}
