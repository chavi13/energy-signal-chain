-- =====================================================================
-- 06_weather_demand.sql  ->  table: eu_gas_weather  (one row per gas day)
--
-- HDD (heating degree days) = how cold a day is, counted from the point
-- where heating matters. Eurostat's rule: if the day averages 15°C or
-- less, HDD = 18 - temperature; otherwise 0.  So 5°C = 13, 20°C = 0.
-- =====================================================================

CREATE OR REPLACE TABLE eu_gas_weather AS
WITH europe AS (
    -- One European number per day: bigger gas users count for more.
    SELECT
        date,
        sum(temp_c * weight) / sum(weight) AS temp_c,
        sum(CASE WHEN temp_c <= 15 THEN 18 - temp_c ELSE 0 END * weight) / sum(weight) AS hdd
    FROM temperatures
    WHERE temp_c IS NOT NULL
    GROUP BY date
)
SELECT
    g.date,
    year(g.date)                                  AS year,
    e.temp_c,
    e.hdd,
    CASE WHEN isodow(g.date) >= 6 THEN 1 ELSE 0 END AS weekend,  -- Sat, Sun
    g.implied_demand_gwh                          AS used_gwh     -- calculated, not measured
FROM eu_gas_balance AS g
JOIN europe AS e ON e.date = g.date
ORDER BY g.date;
