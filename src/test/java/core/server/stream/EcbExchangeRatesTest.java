package core.server.stream;

import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

class EcbExchangeRatesTest {

    @Test
    void parsesEcbDailyXml() {
        String xml = "<Cube time='2026-12-04'><Cube currency='USD' rate='1.0512'/>"
                + "<Cube currency='HUF' rate='372.15'/></Cube>";
        Map<String, BigDecimal> rates = EcbExchangeRates.parse(xml);
        assertEquals(new BigDecimal("372.15"), rates.get("HUF"));
        assertEquals(2, rates.size());
    }

    @Test
    void eurIsPassedThroughAndUnknownCurrencyGivesNull() {
        EcbExchangeRates rates = new EcbExchangeRates("http://unused");
        rates.setRates(Map.of("HUF", new BigDecimal("372.15")));
        assertEquals(new BigDecimal("19.00"), rates.toEur(new BigDecimal("19"), "EUR"));
        assertEquals(new BigDecimal("19.88"), rates.toEur(new BigDecimal("7400"), "HUF"));
        assertNull(rates.toEur(new BigDecimal("10"), "CZK"));
    }
}
