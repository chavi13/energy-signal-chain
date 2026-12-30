"""
Would our method have been right on past winters?

    python scripts/backtest.py

For each winter we stand on 11 December, hide everything after it, replay,
and compare with where storage really was on 31 March.

The weather rule learned from 2023-2025, so it has already seen some of the
winters it is tested on. That makes the test kinder than real life.

Then we split the miss (with real weather) into three causes:
  arriving    we assumed gas kept arriving at its recent level
  gas use     the weather rule guessed gas use wrong
  records     the storage total moved for reasons that are not gas in or out
"""

import datetime as dt

import duckdb
import numpy as np

from load_storage import DB_PATH
from simulate_winter import ARRIVAL_WINTERS, Winter, base_level, arrivals

TEST_WINTERS = range(2021, 2026)


def test_one(con, year: int) -> dict:
    start = dt.date(year, 12, 11)
    end = dt.date(year + 1, 3, 31)
    # The full method, never allowed to see the winter being tested.
    others = [w for w in range(1996, 2026) if w != year]
    replay = Winter(con, start, weather_winters=others,
                    arrival_winters=[w for w in ARRIVAL_WINTERS if w != year], use_known=False)
    ends = replay.run()[:, -1]
    final = con.sql(
        f"SELECT storage_twh, capacity_twh FROM eu_storage WHERE date = DATE '{end}'").fetchall()[0]
    actual = 100 * final[0] / final[1]

    # The causes. Here the weather is the real one, so only our assumptions are left.
    rows = con.sql(
        f"""SELECT b.supply_gwh, b.storage_change_gwh, p.used_gwh, p.predicted_gwh
            FROM eu_gas_balance AS b JOIN eu_gas_predicted AS p USING (date)
            WHERE b.date > DATE '{start}' AND b.date <= DATE '{end}'""").df()
    assumed = base_level(arrivals(con), start)[["lng", "norway", "rest"]].sum() * len(rows)
    share = 100 / 1000 / final[1]  # GWh -> points of "% full"
    arriving = (assumed - rows["supply_gwh"].sum()) * share
    gas_use = (rows["used_gwh"].sum() - rows["predicted_gwh"].sum()) * share
    start_twh = replay.storage_now
    moved = final[0] - start_twh - rows["storage_change_gwh"].sum() / 1000
    records = -100 * moved / final[1]
    return {
        "winter": f"{year}/{(year + 1) % 100:02d}",
        "actual": round(actual, 1),
        "middle": round(float(np.median(ends)), 1),
        "worst": round(float(ends.min()), 1),
        "best": round(float(ends.max()), 1),
        "miss": round(float(np.median(ends)) - actual, 1),
        "arriving": round(float(arriving), 1),
        "gas_use": round(float(gas_use), 1),
        "records": round(float(records), 1),
    }


def backtest(con) -> list:
    return [test_one(con, year) for year in TEST_WINTERS]


if __name__ == "__main__":
    import pandas as pd

    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        print(pd.DataFrame(backtest(con)).to_string(index=False))
