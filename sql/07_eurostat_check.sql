-- =====================================================================
-- 07_eurostat_check.sql  ->  table: eu_used_check  (one row per month)
--
-- Our "used" is calculated. Here we compare it with Eurostat's figure.
--
-- gap_pct        how far we are from Eurostat (minus = we are lower)
-- usual_gap_pct  the middle gap of the 12 months before this one
-- warning        true if this month's gap is more than 3 points away from
--                usual, OR more than 6% from Eurostat whatever is usual
-- =====================================================================

CREATE OR REPLACE TABLE eu_used_check AS
WITH ours AS (
    SELECT strftime(date, '%Y-%m') AS month, sum(implied_demand_gwh) / 1000 AS ours_twh
    FROM eu_gas_balance
    GROUP BY 1
    -- Only whole months: half a month would look like a huge gap.
    HAVING count(*) = day(last_day(min(date)))
),
gaps AS (
    SELECT
        o.month,
        o.ours_twh,
        e.used_twh AS eurostat_twh,
        100 * (o.ours_twh / e.used_twh - 1) AS gap_pct
    FROM ours AS o
    JOIN eurostat_used AS e ON e.month = o.month
),
with_usual AS (
    SELECT
        *,
        -- Needs at least 6 earlier months before we call anything "usual".
        CASE WHEN count(*) OVER before >= 6 THEN median(gap_pct) OVER before END AS usual_gap_pct
    FROM gaps
    WINDOW before AS (ORDER BY month ROWS BETWEEN 12 PRECEDING AND 1 PRECEDING)
)
SELECT
    *,
    coalesce(abs(gap_pct - usual_gap_pct) > 3, false) OR abs(gap_pct) > 6 AS warning
FROM with_usual
ORDER BY month;
