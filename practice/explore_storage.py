import duckdb
con = duckdb.connect("data/energy.duckdb")
print(con.sql("""
SELECT year(date) AS yr, min(full_pct) AS lowest_pct, max(full_pct) AS highest_pct
FROM eu_storage GROUP BY yr ORDER BY yr
"""))
print(con.sql("""
SELECT date, storage_twh, injection_gwh - withdrawal_gwh AS net_gwh
FROM eu_storage WHERE date >= '2026-12-01' ORDER BY date
"""))