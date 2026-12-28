"""
Load the downloaded ENTSOG files into DuckDB as the table `entsog_flows`.

Same idea as load_storage.py: this file only moves raw data into the
database. All the thinking (what counts as supply or demand) is in SQL.
"""

import duckdb

from load_storage import RAW_DIR

ENTSOG_DIR = RAW_DIR / "entsog"


def load_entsog(con: duckdb.DuckDBPyConnection) -> int:
    """Rebuild entsog_flows from every file in data/raw/entsog/. Returns the row count."""
    files = sorted(ENTSOG_DIR.glob("entsog_*.csv.gz"))
    if not files:
        raise FileNotFoundError(
            "No ENTSOG files yet. Run first: python scripts/download_entsog.py"
        )
    pattern = (ENTSOG_DIR / "entsog_*.csv.gz").as_posix()
    # DISTINCT drops any row ENTSOG sent twice, exactly the same.
    con.sql(
        f"""
        CREATE OR REPLACE TABLE entsog_flows AS
        SELECT DISTINCT *
        FROM read_csv('{pattern}', header = true, quote = '"',
                      columns = {{'date': 'DATE', 'source': 'VARCHAR', 'direction': 'VARCHAR',
                                 'operator': 'VARCHAR', 'point': 'VARCHAR',
                                 'label': 'VARCHAR', 'gwh': 'DOUBLE'}})
        """
    )
    return con.sql("SELECT count(*) FROM entsog_flows").fetchall()[0][0]
