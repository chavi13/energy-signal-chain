-- =====================================================================
-- 04_supply_demand.sql  ->  table: eu_gas_balance  (one row per gas day)
--
--   supply - demand = storage change
--
--   supply = LNG + pipeline imports (minus exports) + EU production
--
-- DEMAND comes two ways:
--   measured_demand  what ENTSOG publishes. INCOMPLETE: for example most
--                    local-network gas in Germany is not there.
--   implied_demand   supply - storage change. Complete, but worked out,
--                    not measured, so it also carries every supply error.
--
-- All numbers are GWh per day.
-- =====================================================================

-- Lines that report the same gas as another line. Counting both would
-- count the gas twice. Each was found because the two series were (almost)
-- identical day after day.
CREATE OR REPLACE TABLE entsog_duplicates (operator VARCHAR, point VARCHAR, reason VARCHAR);
INSERT INTO entsog_duplicates VALUES
    ('DE-TSO-0005', 'ITP-00188', 'Dornum: same series as ITP-00126'),
    ('DE-TSO-0009', 'ITP-00525', 'Dornum virtual point: same series as ITP-00126'),
    ('DE-TSO-0002', 'ITP-00105', 'Emden (Thyssengas): same series as ITP-00081'),
    ('DE-TSO-0018', 'ITP-00297', 'Nord Stream landing: same series as ITP-00247'),
    ('DE-TSO-0005', 'ITP-00491', 'Nord Stream landing: same series as ITP-00247'),
    ('DE-TSO-0020', 'ITP-00454', 'Nord Stream landing: same series as ITP-00251'),
    ('DE-TSO-0007', 'ITP-00294', 'Wallbach: already inside VIP Germany-CH'),
    ('DE-TSO-0018', 'LNG-00079', 'Baltic Energy Gate LNG: reported by two operators'),
    ('ES-TSO-0006', 'VTP-00043', 'Spain virtual LNG tank: the sum of the real terminals');

CREATE OR REPLACE TABLE eu_gas_balance AS
WITH counted AS (
    -- ANTI JOIN = keep only rows that do NOT match the duplicates list.
    SELECT f.*
    FROM entsog_flows AS f
    ANTI JOIN entsog_duplicates AS d
        ON f.operator = d.operator AND f.point = d.point
),
daily AS (
    -- "entry" = gas going into the pipe network, "exit" = gas leaving it.
    -- FILTER adds up only the rows that match, so one query makes many columns.
    -- coalesce(x, 0) turns "no rows" into 0.
    SELECT
        date,
        coalesce(sum(gwh) FILTER (source = 'lng'        AND direction = 'entry'), 0) AS lng_gwh,
        coalesce(sum(gwh) FILTER (source = 'pipeline'   AND direction = 'entry'), 0)
          - coalesce(sum(gwh) FILTER (source = 'pipeline' AND direction = 'exit'), 0) AS pipeline_gwh,
        coalesce(sum(gwh) FILTER (source = 'production' AND direction = 'entry'), 0)
          - coalesce(sum(gwh) FILTER (source = 'production' AND direction = 'exit'), 0) AS production_gwh,
        -- Demand: gas leaving to local networks and big users,
        -- minus the little that local networks send back.
        coalesce(sum(gwh) FILTER (source IN ('distribution', 'final_consumers') AND direction = 'exit'), 0)
          - coalesce(sum(gwh) FILTER (source IN ('distribution', 'final_consumers') AND direction = 'entry'), 0)
          AS measured_demand_gwh,
        -- Storage seen from the pipes: exit = injected, entry = withdrawn.
        coalesce(sum(gwh) FILTER (source = 'storage' AND direction = 'exit'), 0)
          - coalesce(sum(gwh) FILTER (source = 'storage' AND direction = 'entry'), 0)
          AS entsog_storage_change_gwh
    FROM counted
    GROUP BY date
)
SELECT
    d.date,
    s.gas_year,
    d.lng_gwh,
    d.pipeline_gwh,
    d.production_gwh,
    d.lng_gwh + d.pipeline_gwh + d.production_gwh                       AS supply_gwh,
    s.net_flow_gwh                                                      AS storage_change_gwh,
    d.lng_gwh + d.pipeline_gwh + d.production_gwh - s.net_flow_gwh      AS implied_demand_gwh,
    d.measured_demand_gwh,
    d.entsog_storage_change_gwh,
    -- Two independent sources for the same thing: how far apart are they?
    d.entsog_storage_change_gwh - s.net_flow_gwh                        AS storage_mismatch_gwh
FROM daily AS d
JOIN eu_storage_balance AS s ON s.date = d.date   -- AGSI+ storage (from 01)
ORDER BY d.date;
