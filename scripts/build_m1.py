"""
Rebuild everything for M1 (the EU gas balance) in one go.

Run from the project folder, with the venv active:
    python scripts/build_m1.py

What happens, in order:
  1. Load the AGSI+ CSV into the table eu_storage    (load_storage.py)
     and the ENTSOG files into entsog_flows          (load_entsog.py)
  2. Run every SQL file in sql/, in name order       (01_, 02_, 03_ ...)
  3. Run data checks and stop loudly if one fails
  4. Print a short summary you can sanity-check by eye

Every step replaces its table, so you can run this as often as you like
and always get the same result from the same CSV.
"""

import sys

import duckdb

from fit_weather import fit_weather
from load_entsog import load_entsog
from load_eurostat import load_eurostat
from load_storage import DB_PATH, REPO_ROOT, load_storage
from load_weather import load_weather

SQL_DIR = REPO_ROOT / "sql"

# Each check is a question whose correct answer is 0 bad rows.
# Writing checks this way means a new check is just one more line.
CHECKS = [
    (
        "every date appears once",
        "SELECT count(*) - count(DISTINCT date) FROM eu_storage",
    ),
    (
        "no gaps in the calendar",
        # If there are no missing days, the number of rows equals the number
        # of days between the first and last date (counting both ends).
        "SELECT (max(date) - min(date) + 1) - count(*) FROM eu_storage",
    ),
    (
        "fill level between 0% and 100%",
        "SELECT count(*) FROM eu_storage WHERE full_pct < 0 OR full_pct > 100",
    ),
    (
        "no empty stock or flow values",
        """SELECT count(*) FROM eu_storage
           WHERE storage_twh IS NULL OR injection_gwh IS NULL OR withdrawal_gwh IS NULL""",
    ),
    (
        "stock never above capacity",
        "SELECT count(*) FROM eu_storage WHERE storage_twh > capacity_twh",
    ),
    (
        "every storage day also has ENTSOG flows",
        """SELECT count(*) FROM eu_storage
           WHERE date NOT IN (SELECT date FROM eu_gas_balance)""",
    ),
    (
        "no day with a whole source missing",
        """SELECT count(*) FROM eu_gas_balance
           WHERE lng_gwh <= 0 OR norway_gwh <= 0 OR other_pipeline_gwh <= 0 OR production_gwh <= 0
              OR measured_demand_gwh <= 0""",
    ),
    (
        "ENTSOG and AGSI+ storage move together (correlation above 0.9)",
        """SELECT CAST(corr(entsog_storage_change_gwh, storage_change_gwh) <= 0.9 AS INT)
           FROM eu_gas_balance""",
    ),
    (
        "every gas day has a temperature",
        "SELECT (SELECT count(*) FROM eu_gas_balance) - (SELECT count(*) FROM eu_gas_weather)",
    ),
]


def run_sql_files(con: duckdb.DuckDBPyConnection) -> None:
    """Run each .sql file in sql/ in alphabetical order.

    The number at the start of each file name sets the order, because
    later files read tables made by earlier ones (02 and 03 need 01).
    """
    for sql_file in sorted(SQL_DIR.glob("*.sql")):
        con.sql(sql_file.read_text())
        print(f"  ran {sql_file.name}")


def run_checks(con: duckdb.DuckDBPyConnection) -> bool:
    """Run every check, print pass/fail, and return True only if all pass."""
    all_ok = True
    for name, query in CHECKS:
        bad_rows = con.sql(query).fetchall()[0][0]
        ok = bad_rows == 0
        all_ok = all_ok and ok
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f" ({bad_rows} bad rows)"))
    return all_ok


def print_summary(con: duckdb.DuckDBPyConnection) -> None:
    """A few numbers to eyeball after every build."""
    print("\nLatest day vs the 5-year range:")
    con.sql(
        """
        SELECT date, round(full_pct, 2) AS full_pct,
               round(min_5y_pct, 2) AS min_5y, round(avg_5y_pct, 2) AS avg_5y,
               round(max_5y_pct, 2) AS max_5y, round(vs_avg_pp, 2) AS vs_avg_pp
        FROM eu_storage_vs_history
        ORDER BY date DESC
        LIMIT 1
        """
    ).show()

    print("How well do metered flows explain the stock change? (GWh/d)")
    con.sql(
        """
        SELECT round(median(abs(gap_gwh)))                AS median_abs_gap,
               round(median(abs(net_flow_gwh)))           AS median_abs_flow,
               round(corr(net_flow_gwh, reported_change_gwh), 4) AS correlation
        FROM eu_storage_balance
        WHERE gap_gwh IS NOT NULL
        """
    ).show()

    print("EU gas balance by year, TWh (the latest year is not complete):")
    con.sql("SELECT * EXCLUDE (entsog_storage_change_twh) FROM eu_gas_yearly").show(max_width=250)

    print("Same storage change from two sources (TWh):")
    con.sql(
        "SELECT year, storage_change_twh AS agsi, entsog_storage_change_twh AS entsog FROM eu_gas_yearly"
    ).show()

    print("Weather and gas use (learned on 2023-2025, tested on 2026):")
    con.sql(
        """SELECT round(per_degree_gwh) AS extra_gwh_per_colder_degree,
                  round(cold_extra_gwh) AS more_per_degree_below_3c,
                  round(base_gwh) AS warm_weekday_gwh, round(weekend_gwh) AS weekend_gwh,
                  round(test_explained, 2) AS share_of_swings_explained,
                  round(test_weekly_miss_pct, 1) AS typical_weekly_miss_pct
           FROM weather_model"""
    ).show(max_width=200)

    print("Our calculated 'used' against Eurostat, last 12 months (TWh):")
    con.sql(
        """SELECT month, round(ours_twh) AS ours, round(eurostat_twh) AS eurostat,
                  round(gap_pct, 1) AS gap_pct, round(usual_gap_pct, 1) AS usual_gap_pct, warning
           FROM (SELECT * FROM eu_used_check ORDER BY month DESC LIMIT 12)
           ORDER BY month"""
    ).show(max_width=200, max_rows=20)


def main() -> int:
    print(f"Building {DB_PATH.relative_to(REPO_ROOT)}")
    with duckdb.connect(str(DB_PATH)) as con:
        print("1. Load")
        n = load_storage(con, source="csv")
        print(f"  eu_storage: {n} rows")
        n = load_entsog(con)
        print(f"  entsog_flows: {n} rows")
        n = load_weather(con)
        print(f"  temperatures: {n} rows")
        n = load_eurostat(con)
        print(f"  eurostat_used: {n} months")

        print("2. Transform")
        run_sql_files(con)
        fit_weather(con)
        print("  fitted the weather rule")

        print("3. Check")
        if not run_checks(con):
            print("\nA check failed. Look at the rows it found before trusting the tables.")
            return 1  # a non-zero exit code tells GitHub Actions (later) that the build failed

        print_summary(con)
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
