"""
How much gas does cold weather add?

We fit one simple rule to past days:

    gas used = base + per_degree x HDD + weekend_effect (Sat and Sun only)

The rule is learned from 2023 to 2025, then tested on 2026, which it has
never seen. 2021-2022 are left out because Europe's gas use fell sharply
in 2022 (very high prices), so older years no longer describe today.
"""

import duckdb
import numpy as np

TRAIN_YEARS = (2023, 2025)
TEST_YEAR = 2026


def fit_weather(con: duckdb.DuckDBPyConnection) -> None:
    """Create weather_model (the three numbers) and eu_gas_predicted."""
    days = con.sql("SELECT date, year, hdd, weekend, used_gwh FROM eu_gas_weather ORDER BY date").df()
    # The "1" column is what gives us the base level.
    inputs = np.column_stack([np.ones(len(days)), days["hdd"], days["weekend"]])
    train = days["year"].between(*TRAIN_YEARS).to_numpy()
    # Least squares: pick the three numbers that make the misses smallest.
    base, per_degree, weekend = np.linalg.lstsq(inputs[train], days["used_gwh"][train], rcond=None)[0]

    predicted = days.assign(predicted_gwh=inputs @ np.array([base, per_degree, weekend]))
    con.register("predicted_view", predicted)
    con.sql("CREATE OR REPLACE TABLE eu_gas_predicted AS SELECT * FROM predicted_view")
    con.unregister("predicted_view")

    test = predicted[predicted["year"] == TEST_YEAR]
    miss = test["predicted_gwh"] - test["used_gwh"]
    explained = 1 - (miss**2).sum() / ((test["used_gwh"] - test["used_gwh"].mean()) ** 2).sum()
    weekly = test.set_index("date")[["used_gwh", "predicted_gwh"]].resample("W").mean().dropna()
    weekly_miss = ((weekly["predicted_gwh"] - weekly["used_gwh"]).abs() / weekly["used_gwh"]).mean()
    con.sql(
        f"""CREATE OR REPLACE TABLE weather_model AS SELECT
            {base} AS base_gwh, {per_degree} AS per_degree_gwh, {weekend} AS weekend_gwh,
            {explained} AS test_explained, {miss.abs().mean()} AS test_daily_miss_gwh,
            {100 * weekly_miss} AS test_weekly_miss_pct"""
    )
