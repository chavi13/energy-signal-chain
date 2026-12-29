"""Load the downloaded temperatures into DuckDB as the table `temperatures`."""

import duckdb

from download_weather import WEATHER_FILE


def load_weather(con: duckdb.DuckDBPyConnection) -> int:
    if not WEATHER_FILE.exists():
        raise FileNotFoundError("No weather file yet. Run first: python scripts/download_weather.py")
    con.sql(
        f"""CREATE OR REPLACE TABLE temperatures AS
            SELECT * FROM read_csv('{WEATHER_FILE.as_posix()}', header = true)"""
    )
    return con.sql("SELECT count(*) FROM temperatures").fetchall()[0][0]
