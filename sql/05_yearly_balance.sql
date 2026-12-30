-- =====================================================================
-- 05_yearly_balance.sql  ->  table: eu_gas_yearly
--
-- The daily balance added up per calendar year, in TWh (1 TWh = 1,000 GWh).
-- The latest year is only part of a year: see the `days` column.
-- =====================================================================

CREATE OR REPLACE TABLE eu_gas_yearly AS
SELECT
    year(date)                                   AS year,
    count(*)                                     AS days,
    round(sum(lng_gwh) / 1000)                   AS lng_twh,
    round(sum(norway_gwh) / 1000)                AS norway_twh,
    round(sum(other_pipeline_gwh) / 1000)        AS other_pipeline_twh,
    round(sum(production_gwh) / 1000)            AS production_twh,
    round(sum(supply_gwh) / 1000)                AS supply_twh,
    round(sum(storage_change_gwh) / 1000)        AS storage_change_twh,
    round(sum(implied_demand_gwh) / 1000)        AS implied_demand_twh,
    round(sum(measured_demand_gwh) / 1000)       AS measured_demand_twh,
    -- How much of the implied demand ENTSOG actually measures.
    round(100 * sum(measured_demand_gwh) / sum(implied_demand_gwh)) AS demand_seen_pct,
    round(sum(entsog_storage_change_gwh) / 1000) AS entsog_storage_change_twh
FROM eu_gas_balance
GROUP BY 1
ORDER BY 1;
