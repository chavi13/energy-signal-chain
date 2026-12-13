import duckdb
con = duckdb.connect("data/energy.duckdb")
con.sql("""
CREATE OR REPLACE TABLE eu_storage AS
SELECT "Gas Day Start (status at 6AM  CET)" AS date,
       "Gas in storage (TWh)" AS storage_twh,
       "Full (%)" AS full_pct,
       "Injection (GWh/d)" AS injection_gwh,
       "Withdrawal (GWh/d)" AS withdrawal_gwh,
       "Trend (%)" AS trend_pct,
FROM read_csv('data/raw/StorageData_GIE_2021-01-01_2026-12-13.csv', delim=';')
""")
print(con.sql("SELECT count(*) FROM eu_storage"))