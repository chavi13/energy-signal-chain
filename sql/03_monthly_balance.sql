-- =====================================================================
-- 03_monthly_balance.sql  ->  table: eu_storage_monthly
--
-- The daily balance rolled up to months. Daily numbers are noisy
-- (weekends, cold snaps); months show the shape of each season and make
-- one year easy to compare with another.
--
-- Flows are GWh per day, so adding up the days of a month gives GWh for
-- the month. Dividing by 1,000 turns that into TWh, the same unit as the
-- stock, so you can check:
--     opening stock + net flow + gap = closing stock   (exactly)
--     opening stock + net flow       ≈ closing stock   (roughly)
-- =====================================================================

CREATE OR REPLACE TABLE eu_storage_monthly AS
SELECT
    date_trunc('month', date)::DATE        AS month,
    any_value(gas_year)                    AS gas_year,
    count(*)                               AS days,
    sum(injection_gwh)  / 1000             AS injection_twh,
    sum(withdrawal_gwh) / 1000             AS withdrawal_twh,
    sum(net_flow_gwh)   / 1000             AS net_flow_twh,
    -- arg_min(x, date) = "the value of x on the earliest date in the group".
    -- arg_max(x, date) = "the value of x on the latest date in the group".
    arg_min(opening_storage_twh, date)     AS opening_storage_twh,
    arg_max(storage_twh, date)             AS closing_storage_twh,
    arg_max(full_pct, date)                AS last_day_full_pct,
    sum(gap_gwh) / 1000                    AS total_gap_twh
FROM eu_storage_balance
GROUP BY 1
ORDER BY 1;
