"""
Load EU gas storage history into DuckDB.

What this file does
-------------------
Reads the AGSI+ storage CSV in data/raw/ and saves it as the table
`eu_storage` inside data/energy.duckdb. Every later step (the balance,
the seasonal comparison, M2's winter simulations) reads from that table,
never from the CSV directly.

Why it's split into two functions
---------------------------------
`read_storage_csv` only knows how to read the CSV. `load_storage` only
knows how to save rows into the database. When the GIE API key arrives,
we add a `read_storage_api` function that returns the same columns, and
`load_storage` doesn't change at all. That's the "swap the source, keep
the table" idea.
"""

from pathlib import Path

import duckdb

# Folder paths are worked out from where this file sits, so the script
# works no matter which folder you run it from.
REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = REPO_ROOT / "data" / "raw"
DB_PATH = REPO_ROOT / "data" / "energy.duckdb"


def latest_storage_csv() -> Path:
    """Return the newest AGSI+ download in data/raw/.

    AGSI+ names its downloads like StorageData_GIE_2021-01-01_2026-12-13.csv.
    The end date is in the name, so sorting the names alphabetically puts
    the newest file last. That means you can drop in a fresh download and
    nothing in the code needs editing.
    """
    files = sorted(RAW_DIR.glob("StorageData_GIE_*.csv"))
    if not files:
        raise FileNotFoundError(
            f"No AGSI+ CSV found in {RAW_DIR}. Download one from "
            "agsi.gie.eu (Storage > Historical data, EU level) and save it there."
        )
    return files[-1]


def read_storage_csv(con: duckdb.DuckDBPyConnection, csv_path: Path) -> duckdb.DuckDBPyRelation:
    """Read the AGSI+ CSV and return it with short, clean column names.

    The SQL below does three jobs at once:
      1. read_csv(..., delim=';')  AGSI+ uses semicolons, not commas.
      2. AS short_name             long CSV headers become easy names.
      3. ::DATE / ::DOUBLE         set the type, so DuckDB treats dates as
                                   dates and numbers as numbers.
    """
    return con.sql(
        f"""
        SELECT
            "Gas Day Start (status at 6AM  CET)"::DATE AS date,
            "Status"                                   AS status,
            "Gas in storage (TWh)"::DOUBLE             AS storage_twh,
            "Full (%)"::DOUBLE                         AS full_pct,
            "Trend (%)"::DOUBLE                        AS trend_pct,
            "Injection (GWh/d)"::DOUBLE                AS injection_gwh,
            "Withdrawal (GWh/d)"::DOUBLE               AS withdrawal_gwh,
            "Technical Capacity (TWh)"::DOUBLE         AS capacity_twh
        FROM read_csv('{csv_path.as_posix()}', delim = ';', header = true)
        """
    )


def read_storage_api(con: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyRelation:
    """Placeholder for the AGSI+ API, used once the key arrives.

    It must return exactly the same columns as read_storage_csv, in the
    same units (TWh for stock, GWh/d for flows), so nothing downstream
    has to change.
    """
    raise NotImplementedError("AGSI+ API key not received yet. Use source='csv'.")


def load_storage(con: duckdb.DuckDBPyConnection, source: str = "csv") -> int:
    """Rebuild the eu_storage table from the chosen source. Returns the row count."""
    if source == "csv":
        csv_path = latest_storage_csv()
        print(f"  reading {csv_path.name}")
        rows = read_storage_csv(con, csv_path)
    elif source == "api":
        rows = read_storage_api(con)
    else:
        raise ValueError(f"Unknown source {source!r}. Use 'csv' or 'api'.")

    # Drop the old table and rebuild it from scratch, so running the script
    # twice gives the same result instead of doubling the rows.
    # .order("date") stores the rows oldest first, which is how we read them.
    con.sql("DROP TABLE IF EXISTS eu_storage")
    rows.order("date").to_table("eu_storage")
    return con.sql("SELECT count(*) FROM eu_storage").fetchall()[0][0]


# This block only runs when you call the file directly
# (python scripts/load_storage.py), not when build_m1.py imports it.
if __name__ == "__main__":
    with duckdb.connect(str(DB_PATH)) as con:
        n = load_storage(con)
        print(f"  eu_storage: {n} rows")
