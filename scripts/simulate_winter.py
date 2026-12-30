"""
Winter risk engine: where will EU gas storage be on 31 March?

    python scripts/simulate_winter.py

We replay the rest of the winter many times. Each day uses the best we have:

  Days that have happened   the gas ENTSOG saw going into or out of storage
  (or, if a report is missing, real temperature and real gas arriving)
  Next 10 days or so        forecast temperature
  After that                temperature from the same date in one of 30 past winters
  Gas arriving, future      recent level, with shipments (LNG), Norway and the other
                            supplies rising and falling as they did in one of
                            4 past winters (ignoring the Ukraine border)

The EU bans the rest of Russia's shipped gas from 1 January 2027. We run two
cases: all of it replaced, or none of it (15% fewer shipments).

30 weather winters x 4 arrival winters = 120 replays. Nothing is random, so
the same data always gives the same answer.

Needs:  data/energy.duckdb            (python scripts/build_m1.py)
        data/raw/weather/             (history/, temperatures.csv, forecast.csv)
Makes:  table winter_ends and a chart in charts/.
"""

import datetime as dt

import duckdb
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from download_weather import WEATHER_FILE
from download_weather_forecast import FORECAST_FILE
from download_weather_history import HISTORY_DIR
from load_storage import DB_PATH, REPO_ROOT

BASE_DAYS = 60                       # "recent level" = average of the last 60 days
# Russian LNG is about 15% of EU LNG imports (ACER, 2026). The ban starts on this day.
RUSSIA_SHARE = 0.15
RUSSIA_BAN = dt.date(2027, 1, 1)
# Winters whose supply swings we reuse. 2021/22 is left out: shipments then
# started very low, so its 50% jump would mean more LNG than Europe has ever taken in.
ARRIVAL_WINTERS = range(2022, 2026)
CHART_PATH = REPO_ROOT / "charts" / "winter_paths.png"


def european_hdd(days: pd.DataFrame, by: list) -> pd.Series:
    """Turn city temperatures into one European cold number (HDD) per day."""
    days = days.dropna(subset=["temp_c"]).copy()
    # HDD: how far below 18 degrees, counted only when the day is 15 or colder.
    days["hdd"] = (18 - days["temp_c"]).where(days["temp_c"] <= 15, 0)
    # One number for Europe: bigger gas users count for more.
    days["hdd_x_weight"] = days["hdd"] * days["weight"]
    europe = days.groupby(by)[["hdd_x_weight", "weight"]].sum()
    return europe["hdd_x_weight"] / europe["weight"]


def month_day(date: dt.date) -> tuple:
    """(month, day), treating 29 February as 28 February."""
    return (2, 28) if (date.month, date.day) == (2, 29) else (date.month, date.day)


def past_winters() -> dict:
    """Return {winter: {(month, day): HDD}}."""
    files = sorted(HISTORY_DIR.glob("winter_*.csv"))
    if not files:
        raise SystemExit("No past winters yet. Run: python scripts/download_weather_history.py")
    days = pd.concat(pd.read_csv(f, parse_dates=["date"]) for f in files)
    winters = {}
    for (winter, date), value in european_hdd(days, ["winter", "date"]).items():
        winters.setdefault(winter, {})[month_day(date)] = value
    return winters


def known_weather() -> dict:
    """Return {date: (HDD, "real" or "forecast")} for days we do not need to guess."""
    for path, script in ((WEATHER_FILE, "download_weather.py"),
                         (FORECAST_FILE, "download_weather_forecast.py")):
        if not path.exists():
            raise SystemExit(f"Missing weather file. Run: python scripts/{script}")
    forecast = pd.read_csv(FORECAST_FILE, parse_dates=["date"])
    archive = pd.read_csv(WEATHER_FILE, parse_dates=["date"])
    known = {}
    # Later entries overwrite earlier ones, so the archive (real) goes last.
    for kind, rows in (("forecast", forecast[forecast["kind"] == "forecast"]),
                       ("real", forecast[forecast["kind"] == "recent"]),
                       ("real", archive)):
        for date, value in european_hdd(rows, ["date"]).items():
            known[date.date()] = (value, kind)
    return known


def arrivals(con) -> pd.DataFrame:
    """Daily gas arriving, without ENTSOG's newest day, which is still incomplete."""
    table = con.sql(
        """SELECT date, lng_gwh AS lng, norway_gwh AS norway,
                  other_pipeline_gwh + production_gwh AS rest,
                  other_pipeline_gwh + production_gwh - ukraine_gwh AS rest_swing,
                  entsog_storage_change_gwh AS stored, storage_reports AS reports
           FROM eu_gas_arrivals ORDER BY date"""
    ).df()
    table["date"] = table["date"].dt.date
    return table.set_index("date").iloc[:-1]


def base_level(flows: pd.DataFrame, start: dt.date) -> pd.Series:
    """Average arrivals over the 60 days ending on `start`."""
    return flows.loc[start - dt.timedelta(days=BASE_DAYS - 1):start].mean()


def measured_storage(flows: pd.DataFrame, start: dt.date, days: list) -> np.ndarray:
    """ENTSOG's daily storage change (GWh) for the days straight after the last reading.

    Stops at the first day with fewer countries reporting than on the reading's
    own day, so a missing report never looks like gas that did not move.
    """
    usual = flows.loc[start, "reports"]
    out = []
    for day in days:
        if day not in flows.index or flows.loc[day, "reports"] < usual:
            break
        out.append(flows.loc[day, "stored"])
    return np.array(out, dtype=float)


def arrival_swings(flows: pd.DataFrame, start: dt.date, days: list, winters) -> tuple:
    """For each past winter: shipments, Norway and the rest, as a multiple of that winter's early level.

    1.2 means "20% above what was arriving in the 60 days before this date".
    """
    lng, norway, rest = [], [], []
    for winter in winters:
        early = base_level(flows, dt.date(winter, start.month, start.day))
        same_days = [dt.date(winter + (month_day(d)[0] < 9), *month_day(d)) for d in days]
        lng.append(flows.loc[same_days, "lng"].to_numpy() / early["lng"])
        norway.append(flows.loc[same_days, "norway"].to_numpy() / early["norway"])
        rest.append(flows.loc[same_days, "rest_swing"].to_numpy() / early["rest_swing"])
    return np.array(lng), np.array(norway), np.array(rest)


class Winter:
    """Everything needed to replay one winter, loaded once, then run many times."""

    def __init__(self, con, start: dt.date = None, weather_winters=None,
                 arrival_winters=ARRIVAL_WINTERS, use_known: bool = True):
        where = f"WHERE date = DATE '{start}'" if start else ""
        self.start, self.storage_now, self.capacity = con.sql(
            f"SELECT date, storage_twh, capacity_twh FROM eu_storage {where} ORDER BY date DESC LIMIT 1"
        ).fetchall()[0]
        end = dt.date(self.start.year + (self.start.month > 3), 3, 31)
        self.days = [self.start + dt.timedelta(days=i) for i in range(1, (end - self.start).days + 1)]

        flows = arrivals(con)
        self.base = base_level(flows, self.start)
        history = past_winters()
        self.weather_winters = list(weather_winters or sorted(history))
        self.arrival_winters = list(arrival_winters)
        base, per_degree, weekend, cold_extra, cold_above = con.sql(
            """SELECT base_gwh::DOUBLE, per_degree_gwh::DOUBLE, weekend_gwh::DOUBLE,
                      cold_extra_gwh::DOUBLE, cold_above_hdd::DOUBLE
               FROM weather_model"""
        ).fetchall()[0]

        # Cold: one row per weather winter, one column per day.
        known = known_weather() if use_known else {}
        self.hdd = np.array([[known[d][0] if d in known else history[w][month_day(d)]
                              for d in self.days] for w in self.weather_winters])
        self.guessed = np.array([d not in known for d in self.days])
        self.weekends = np.array([d.weekday() >= 5 for d in self.days])
        self.rule = (base, per_degree, weekend, cold_extra, cold_above)

        # Gas arriving: swings from past winters, replaced by real figures where we have them.
        self.lng, self.norway, self.rest = arrival_swings(flows, self.start, self.days, self.arrival_winters)
        self.real = np.array([use_known and d in flows.index for d in self.days])
        self.real_total = np.array(
            [flows.loc[d, ["lng", "norway", "rest"]].sum() if real else 0.0 for d, real in zip(self.days, self.real)])

        # Days after the reading where ENTSOG saw the storage flows themselves.
        self.measured = measured_storage(flows, self.start, self.days) if use_known else np.array([])

        # Where the temperatures come from, for the chart.
        self.sources = [known[d][1] if d in known else "past winters" for d in self.days]

    def used(self, colder: float = 0.0) -> np.ndarray:
        """Gas burned. `colder` degrees are added only to days we are still guessing."""
        base, per_degree, weekend, cold_extra, cold_above = self.rule
        hdd = np.maximum(self.hdd + colder * self.guessed, 0)
        return (base + per_degree * hdd + weekend * self.weekends
                + cold_extra * np.maximum(hdd - cold_above, 0))     # very cold days

    def run(self, lng_change: float = 0.0, norway_change: float = 0.0,
            colder: float = 0.0, russia_lost: bool = False) -> np.ndarray:
        """Storage in % full. One row per replay, one column per day (first column = start).

        lng_change = -0.1 means "10% less LNG than the replay would have had".
        colder = 1 means "1 degree colder than the past winters, after the forecast".
        russia_lost = True means none of the banned Russian LNG is replaced.
        None of these change days that have already happened.
        """
        banned = np.array([russia_lost and d >= RUSSIA_BAN for d in self.days])
        lng = self.lng * np.where(banned, 1 - RUSSIA_SHARE, 1.0)
        supply = (self.base["lng"] * lng * (1 + lng_change)
                  + self.base["norway"] * self.norway * (1 + norway_change)
                  + self.base["rest"] * self.rest)          # arrival winters x days
        supply = np.where(self.real, self.real_total, supply)
        # Every weather winter with every arrival winter.
        change = (supply[None, :, :] - self.used(colder)[:, None, :]) / 1000   # TWh
        change = change.reshape(-1, len(self.days))
        change[:, :len(self.measured)] = self.measured / 1000      # what really moved
        storage = np.empty((len(change), len(self.days) + 1))
        storage[:, 0] = self.storage_now
        for i in range(len(self.days)):
            # Storage cannot go below empty or above full.
            storage[:, i + 1] = np.clip(storage[:, i] + change[:, i], 0, self.capacity)
        return 100 * storage / self.capacity


def draw(winter: Winter, paths: np.ndarray) -> None:
    """The middle replay, and the range around it."""
    dates = [winter.start] + winter.days
    fig, ax = plt.subplots(figsize=(11, 6))
    ax.fill_between(dates, paths.min(0), paths.max(0), color="#d6e6f8", label="Worst to best")
    ax.fill_between(dates, np.percentile(paths, 10, axis=0), np.percentile(paths, 90, axis=0),
                    color="#a9c9ee", label="8 in 10 replays")
    ax.plot(dates, np.median(paths, axis=0), color="#2a78d6", linewidth=2.5, label="Middle")
    ax.set_title(f"Middle replay ends March {np.median(paths[:, -1]):.0f}% full",
                 loc="left", fontsize=14, fontweight="bold", pad=30)
    ax.text(0, 1.025, f"EU storage from {winter.start:%d %b %Y}, {len(paths)} replays",
            transform=ax.transAxes, fontsize=11, color="#52514e")
    ax.set_ylim(0, 70)
    ax.yaxis.set_major_formatter(lambda value, _: f"{value:.0f}%")
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.grid(axis="y", color="#ecebe7", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False)
    fig.text(0.02, 0.015, "Sources: GIE AGSI+, ENTSOG, Open-Meteo (CC BY 4.0). Own model: "
             "gas used is calculated.", fontsize=9, color="#52514e")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    CHART_PATH.parent.mkdir(exist_ok=True)
    fig.savefig(CHART_PATH, dpi=160)


def main() -> None:
    with duckdb.connect(str(DB_PATH)) as con:
        winter = Winter(con)
        paths = winter.run()
        ends = pd.DataFrame(
            [(w, a) for w in winter.weather_winters for a in winter.arrival_winters],
            columns=["weather_winter", "arrival_winter"])
        ends["full_pct"] = paths[:, -1]
        con.sql("CREATE OR REPLACE TABLE winter_ends AS SELECT * FROM ends ORDER BY full_pct")
    draw(winter, paths)

    for name, last in (("Russian gas replaced", paths[:, -1]),
                       ("Russian gas not replaced", winter.run(russia_lost=True)[:, -1])):
        print(f"{name}: {len(last)} replays. Storage on 31 March:")
        print(f"  worst  {last.min():.1f}%\n  middle {np.median(last):.1f}%\n  best   {last.max():.1f}%")
        for level in (30, 11):
            print(f"  below {level}%: {(last < level).sum()} of {len(last)}")
    print(f"Saved {CHART_PATH.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
