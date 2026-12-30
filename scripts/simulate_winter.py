"""
Winter risk engine, stage 1: "weather luck".

    python scripts/simulate_winter.py

One question: if the rest of this winter had the weather of a past winter,
where would EU storage be on 31 March? We ask it 30 times, once for each
past winter. Supply is held still on purpose, so that only the weather
changes. (Stage 2 lets LNG and Norway change too.)

Needs:  data/energy.duckdb            (python scripts/build_m1.py)
        data/raw/weather/history/     (python scripts/download_weather_history.py)
Makes:  tables winter_paths and winter_ends, and a chart in charts/.
"""

import datetime as dt

import duckdb
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

from download_weather_history import HISTORY_DIR
from load_storage import DB_PATH, REPO_ROOT

SUPPLY_DAYS = 60  # "normal supply" = the average of the last 60 days
CHART_PATH = REPO_ROOT / "charts" / "winter_paths.png"


def past_winters() -> dict:
    """Return {(winter, month, day): HDD}, one European cold number per past day."""
    files = sorted(HISTORY_DIR.glob("winter_*.csv"))
    if not files:
        raise SystemExit("No past winters yet. Run: python scripts/download_weather_history.py")
    days = pd.concat(pd.read_csv(f, parse_dates=["date"]) for f in files).dropna(subset=["temp_c"])
    # HDD: how far below 18 degrees, counted only when the day is 15 or colder.
    days["hdd"] = (18 - days["temp_c"]).where(days["temp_c"] <= 15, 0)
    # One number for Europe: bigger gas users count for more.
    days["hdd_x_weight"] = days["hdd"] * days["weight"]
    europe = days.groupby(["winter", "date"])[["hdd_x_weight", "weight"]].sum()
    hdd = europe["hdd_x_weight"] / europe["weight"]
    return {(winter, date.month, date.day): value for (winter, date), value in hdd.items()}


def simulate(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """One storage path per past winter, from the latest day to 31 March."""
    # Where we start: the newest day of storage data.
    start, storage_now, capacity = con.sql(
        "SELECT date, storage_twh, capacity_twh FROM eu_storage ORDER BY date DESC LIMIT 1"
    ).fetchall()[0]
    end = dt.date(start.year + (start.month > 3), 3, 31)

    # Supply, held still: the average of the last 60 days (GWh per day).
    supply = con.sql(
        f"""SELECT avg(supply_gwh) FROM eu_gas_balance
            WHERE date > DATE '{start}' - INTERVAL {SUPPLY_DAYS} DAY"""
    ).fetchall()[0][0]
    # The weather rule from M1.
    base, per_degree, weekend = con.sql(
        """SELECT base_gwh::DOUBLE, per_degree_gwh::DOUBLE, weekend_gwh::DOUBLE
           FROM weather_model"""
    ).fetchall()[0]

    weather = past_winters()
    winters = sorted({key[0] for key in weather})
    rows = []
    for winter in winters:
        storage = storage_now  # TWh. Every run starts from the same place.
        day = start
        rows.append((winter, day, storage, 100 * storage / capacity))
        while day < end:
            day += dt.timedelta(days=1)
            day_of_month = 28 if (day.month, day.day) == (2, 29) else day.day
            used = base + per_degree * weather[(winter, day.month, day_of_month)]
            if day.weekday() >= 5:  # 5 = Saturday, 6 = Sunday
                used += weekend
            # The balance from M1: supply - used = storage change.
            storage += (supply - used) / 1000  # GWh to TWh
            storage = min(max(storage, 0), capacity)  # never below empty or above full
            rows.append((winter, day, storage, 100 * storage / capacity))
    return pd.DataFrame(rows, columns=["winter", "date", "storage_twh", "full_pct"])


def label(winter: int) -> str:
    return f"{winter}/{(winter + 1) % 100:02d}"


def draw(paths: pd.DataFrame, ends: pd.DataFrame) -> None:
    """Every path in grey, with the best, middle and worst picked out."""
    fig, ax = plt.subplots(figsize=(11, 6))
    for _, path in paths.groupby("winter"):
        ax.plot(path["date"], path["full_pct"], color="#c9c8c3", linewidth=0.8)

    # ends is sorted from lowest to highest finish.
    picks = [
        (ends.iloc[-1], "#1baa7a", "Kindest winter"),
        (ends.iloc[len(ends) // 2], "#2a78d6", "Middle winter"),
        (ends.iloc[0], "#e34948", "Harshest winter"),
    ]
    for row, colour, name in picks:
        path = paths[paths["winter"] == row["winter"]]
        ax.plot(path["date"], path["full_pct"], color=colour, linewidth=2.5)
        ax.annotate(f"{name} ({label(int(row['winter']))}): {row['full_pct']:.0f}%",
                    (path["date"].iloc[-1], row["full_pct"]), xytext=(8, 0),
                    textcoords="offset points", va="center", fontsize=10, color="#0b0b0b")

    start, end = paths["date"].min(), paths["date"].max()
    low = (ends["full_pct"] < 20).sum()
    ax.set_title(f"First pass: {low} of {len(ends)} past winters would leave storage below 20%",
                 loc="left", fontsize=14, fontweight="bold", pad=30)
    ax.text(0, 1.025, f"EU storage from {start:%d %b %Y} to {end:%d %b %Y}, "
            f"supply held still, each line with one past winter's weather", transform=ax.transAxes,
            fontsize=11, color="#52514e")
    ax.set_ylim(-3, 70)  # a little room under 0% for the label
    ax.yaxis.set_major_formatter(lambda value, _: f"{value:.0f}%")
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.grid(axis="y", color="#ecebe7", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    fig.text(0.02, 0.015, "Sources: GIE AGSI+, ENTSOG, Open-Meteo (CC BY 4.0). Own model: "
             "gas used is calculated.", fontsize=9, color="#52514e")
    fig.subplots_adjust(left=0.07, right=0.74, top=0.86, bottom=0.1)
    CHART_PATH.parent.mkdir(exist_ok=True)
    fig.savefig(CHART_PATH, dpi=160)


def main() -> None:
    with duckdb.connect(str(DB_PATH)) as con:
        paths = simulate(con)
        con.sql("CREATE OR REPLACE TABLE winter_paths AS SELECT * FROM paths")
        con.sql(
            """CREATE OR REPLACE TABLE winter_ends AS
               SELECT winter, storage_twh, full_pct FROM winter_paths
               WHERE date = (SELECT max(date) FROM winter_paths)
               ORDER BY full_pct"""
        )
        ends = con.sql("SELECT * FROM winter_ends ORDER BY full_pct").df()
    draw(paths, ends)

    print(f"{len(ends)} past winters. Storage on 31 March:")
    print(f"  harshest  {ends['full_pct'].iloc[0]:.0f}%  ({label(int(ends['winter'].iloc[0]))} weather)")
    print(f"  middle    {ends['full_pct'].median():.0f}%")
    print(f"  kindest   {ends['full_pct'].iloc[-1]:.0f}%  ({label(int(ends['winter'].iloc[-1]))} weather)")
    for level in (30, 20, 10):
        count = (ends["full_pct"] < level).sum()
        print(f"  below {level}%: {count} of {len(ends)} winters")
    print(f"Saved {CHART_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
