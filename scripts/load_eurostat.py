"""Load the Eurostat file into DuckDB as the table `eurostat_used`."""

import duckdb

from download_eurostat import EUROSTAT_FILE


def load_eurostat(con: duckdb.DuckDBPyConnection) -> int:
    if not EUROSTAT_FILE.exists():
        raise FileNotFoundError("No Eurostat file yet. Run first: python scripts/download_eurostat.py")
    con.sql(
        f"""CREATE OR REPLACE TABLE eurostat_used AS
            SELECT * FROM read_csv('{EUROSTAT_FILE.as_posix()}', header = true,
                                   columns = {{'month': 'VARCHAR', 'used_twh': 'DOUBLE'}})"""
    )
    return con.sql("SELECT count(*) FROM eurostat_used").fetchall()[0][0]
