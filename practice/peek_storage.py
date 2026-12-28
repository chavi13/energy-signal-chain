import duckdb
print(duckdb.sql("SELECT * FROM read_csv('data/raw/StorageData_GIE_2021-01-01_2026-12-13.csv', delim=';') LIMIT 5"))