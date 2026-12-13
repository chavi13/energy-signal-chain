-- =====================================================================
-- 02_storage_vs_history.sql  ->  table: eu_storage_vs_history
--
-- "Is storage high or low for the time of year?"
-- A raw 58% full means little on its own: 58% is fine in March and
-- worrying in December. Traders compare each day with the same calendar
-- day in the previous five years: the "5-year range".
--
-- For every date we find the same month-day in each of the 5 years
-- before it, and take the lowest, average and highest fill level.
-- years_in_range tells you how many past years were available, because
-- our data starts in 2021 (so 2021 has none and 2025 has only 4).
-- =====================================================================

CREATE OR REPLACE TABLE eu_storage_vs_history AS
SELECT
    cur.date,
    cur.full_pct,
    cur.storage_twh,
    count(past.full_pct)                     AS years_in_range,
    min(past.full_pct)                       AS min_5y_pct,
    avg(past.full_pct)                       AS avg_5y_pct,
    max(past.full_pct)                       AS max_5y_pct,
    -- Percentage points above (+) or below (-) the 5-year average.
    cur.full_pct - avg(past.full_pct)        AS vs_avg_pp
FROM eu_storage AS cur
-- LEFT JOIN keeps every current day, even when no past years exist.
LEFT JOIN eu_storage AS past
    ON  month(past.date) = month(cur.date)      -- same calendar month
    AND day(past.date)   = day(cur.date)        -- same day of the month
    AND year(past.date) BETWEEN year(cur.date) - 5 AND year(cur.date) - 1
GROUP BY cur.date, cur.full_pct, cur.storage_twh
ORDER BY cur.date;
