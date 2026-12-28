import duckdb

# open (or create) the database file
con = duckdb.connect("energy.duckdb")

# a small practice table (made-up numbers)
con.sql("""
    CREATE OR REPLACE TABLE practice AS
    SELECT * FROM (VALUES
        (DATE '2026-11-01', 95.1),
        (DATE '2026-11-15', 92.4),
        (DATE '2026-12-01', 85.0)
    ) AS t(gas_day, eu_full_pct)
""")

# ask questions in SQL
con.sql("SELECT * FROM practice ORDER BY gas_day").show()
con.sql("SELECT ROUND(AVG(eu_full_pct), 1) AS avg_full_pct FROM practice").show()

con.close()