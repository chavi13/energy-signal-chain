-- =====================================================================
-- 01_storage_balance.sql  ->  table: eu_storage_balance
--
-- The storage side of the EU gas balance, one row per gas day.
--
-- The balance idea:   supply - demand = storage change
-- Storage is where the difference ends up. If Europe gets more gas than
-- it burns, the extra is injected; if it burns more than it gets, the
-- gap is withdrawn. So storage change is the part of the balance we can
-- measure today. Supply by source and demand come in the next step
-- (ENTSOG flows + weather), and they must add up to the numbers here.
--
-- AGSI+ gives us storage change two independent ways:
--   1. net flow       = injection - withdrawal   (what operators metered)
--   2. reported change = today's stock - yesterday's stock
-- If the data is consistent, the two should be close. The gap between
-- them is our first data-quality check.
--
-- Units: stock is in TWh, flows are in GWh per day. 1 TWh = 1,000 GWh,
-- so we convert the stock change to GWh to compare like with like.
-- =====================================================================

CREATE OR REPLACE TABLE eu_storage_balance AS
WITH with_previous_day AS (
    SELECT
        *,
        -- LAG looks one row back (here: the previous gas day).
        -- On the very first day there is no previous row, so it's NULL.
        LAG(storage_twh)  OVER (ORDER BY date) AS prev_storage_twh,
        LAG(capacity_twh) OVER (ORDER BY date) AS prev_capacity_twh
    FROM eu_storage
)
SELECT
    date,
    status,

    -- Gas year runs 1 Oct to 30 Sep, so 1 Oct 2026 starts gas year 2026/27.
    -- Winter is the withdrawal season (Oct-Mar), summer the injection season.
    CASE WHEN month(date) >= 10
         THEN year(date)     || '/' || right(CAST(year(date) + 1 AS VARCHAR), 2)
         ELSE year(date) - 1 || '/' || right(CAST(year(date)     AS VARCHAR), 2)
    END AS gas_year,
    CASE WHEN month(date) IN (10, 11, 12, 1, 2, 3) THEN 'winter' ELSE 'summer' END AS season,

    -- Stock at the start of the day (= yesterday's closing stock) and at the end.
    -- AGSI+ reports the stock after the day's flows, as the gap check shows.
    prev_storage_twh                                     AS opening_storage_twh,
    storage_twh,
    full_pct,
    capacity_twh,
    injection_gwh,
    withdrawal_gwh,

    -- Way 1: what went in minus what came out today.
    injection_gwh - withdrawal_gwh                       AS net_flow_gwh,

    -- Way 2: how much the stock moved since yesterday, in GWh.
    (storage_twh - prev_storage_twh) * 1000              AS reported_change_gwh,

    -- The difference between the two ways. Positive means the stock rose
    -- more (or fell less) than the metered flows explain.
    (storage_twh - prev_storage_twh) * 1000
        - (injection_gwh - withdrawal_gwh)               AS gap_gwh,

    -- Capacity changes are one known cause of gaps: when a site joins,
    -- leaves or re-declares its size, the stock total jumps without any gas moving.
    capacity_twh - prev_capacity_twh                     AS capacity_change_twh
FROM with_previous_day
ORDER BY date;
