-- =====================================================================
-- 04_supply_demand.sql  ->  table: eu_gas_balance  (one row per gas day)
--
--   supply - demand = storage change
--
--   supply = LNG + Norway + other pipeline imports (minus exports) + EU production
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

-- The border points where gas pipes from Norway land in the EU.
-- ENTSOG's point list marks each of these as coming from "NO".
-- (Norway's gas to the UK is not here: the UK is outside the EU.)
CREATE OR REPLACE TABLE entsog_norway (point VARCHAR, place VARCHAR);
INSERT INTO entsog_norway VALUES
    ('ITP-00045', 'Dunkerque, France'),
    ('ITP-00106', 'Zeebrugge, Belgium'),
    ('ITP-00160', 'Emden, Netherlands side'),
    ('ITP-00080', 'Emden, Germany (OGE)'),
    ('ITP-00081', 'Emden, Germany (GUD)'),
    ('ITP-00126', 'Dornum, Germany'),
    ('ITP-00630', 'North Sea entry, Denmark');

-- The border points with Ukraine and Moldova. Russian gas stopped coming through
-- Ukraine on 1 January 2025. That was a one-off, so the winter estimate leaves
-- these points out when it copies how supplies moved in past winters.
CREATE OR REPLACE TABLE entsog_ukraine (point VARCHAR);
INSERT INTO entsog_ukraine VALUES
    ('ITP-00117'), ('ITP-00421'), ('ITP-10006'), ('ITP-10008'), ('ITP-00087'),
    ('ITP-00299'), ('ITP-00300'), ('ITP-00438'), ('ITP-00154');

-- Gas arriving, for EVERY day ENTSOG has, including days after the last
-- storage reading. The winter estimate uses these for days already past.
CREATE OR REPLACE TABLE eu_gas_arrivals AS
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
        -- Norway: pipeline rows whose point IS on the Norway list.
        coalesce(sum(gwh) FILTER (source = 'pipeline' AND direction = 'entry'
                                  AND point IN (SELECT point FROM entsog_norway)), 0)
          - coalesce(sum(gwh) FILTER (source = 'pipeline' AND direction = 'exit'
                                  AND point IN (SELECT point FROM entsog_norway)), 0) AS norway_gwh,
        -- Every other pipeline: the same sum for points NOT on the list.
        coalesce(sum(gwh) FILTER (source = 'pipeline' AND direction = 'entry'
                                  AND point NOT IN (SELECT point FROM entsog_norway)), 0)
          - coalesce(sum(gwh) FILTER (source = 'pipeline' AND direction = 'exit'
                                  AND point NOT IN (SELECT point FROM entsog_norway)), 0) AS other_pipeline_gwh,
        -- The part of "other pipelines" that crosses the Ukraine or Moldova border.
        coalesce(sum(gwh) FILTER (source = 'pipeline' AND direction = 'entry'
                                  AND point IN (SELECT point FROM entsog_ukraine)), 0)
          - coalesce(sum(gwh) FILTER (source = 'pipeline' AND direction = 'exit'
                                  AND point IN (SELECT point FROM entsog_ukraine)), 0) AS ukraine_gwh,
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
          AS entsog_storage_change_gwh,
        -- How many countries reported storage that day, to spot a missing report.
        count(DISTINCT point) FILTER (source = 'storage') AS storage_reports
    FROM counted
    GROUP BY date
)
SELECT * FROM daily ORDER BY date;

-- The balance itself: arrivals next to storage (AGSI+, from 01).
CREATE OR REPLACE TABLE eu_gas_balance AS
SELECT
    d.date,
    s.gas_year,
    d.lng_gwh,
    d.norway_gwh,
    d.other_pipeline_gwh,
    d.production_gwh,
    d.lng_gwh + d.norway_gwh + d.other_pipeline_gwh + d.production_gwh  AS supply_gwh,
    s.net_flow_gwh                                                      AS storage_change_gwh,
    d.lng_gwh + d.norway_gwh + d.other_pipeline_gwh + d.production_gwh
        - s.net_flow_gwh                                                AS implied_demand_gwh,
    d.measured_demand_gwh,
    d.entsog_storage_change_gwh,
    -- Two independent sources for the same thing: how far apart are they?
    d.entsog_storage_change_gwh - s.net_flow_gwh                        AS storage_mismatch_gwh
FROM eu_gas_arrivals AS d
JOIN eu_storage_balance AS s ON s.date = d.date   -- AGSI+ storage (from 01)
ORDER BY d.date;
