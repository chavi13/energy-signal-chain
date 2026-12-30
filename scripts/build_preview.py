"""
Build the web page: verdict, the two Russian gas cases, "what if" sliders,
checks and track record.

    python scripts/build_preview.py

Writes web/preview.html from web/template.html. Also keeps two records that
are never rewritten after the fact:
  record/verdicts.csv          each day's verdict, as it was made
  record/calculated_level.csv  the storage level we calculated for days with no
                               reading yet, to compare with the real one later
Put a newer AGSI+ file in data/raw/ and rebuild: the comparison fills itself in.
"""

import csv
import datetime as dt
import json

import duckdb
import numpy as np
import pandas as pd

from backtest import backtest
from download_weather_forecast import FORECAST_FILE
from load_storage import DB_PATH, REPO_ROOT
from signals import signals
from simulate_winter import Winter, known_weather
from story import oil_history, oil_switch, refinery, switch_2022, winters

LOW_LINE = 11                        # about the share of storage held back for emergencies (ENTSOG)
LNG_STEPS = range(-30, 11, 5)        # % change in shipments
NORWAY_STEPS = range(-20, 1, 5)      # % change in Norway's gas
COLDER_STEPS = range(-2, 3)          # degrees colder (+) or milder (-), after the forecast
METHOD = "pipelines also vary, 11% low line"
SETTLE_DAYS = 3                      # operators still correct the newest days of gas flows
FLOWS_MAX_AGE = 4                    # days; older than this and no new page is built
CASES = {"replaced": "Russian gas replaced", "lost": "Russian gas not replaced"}
TEMPLATE = REPO_ROOT / "web" / "template.html"
NOTES = REPO_ROOT / "story" / "notes.json"   # weekly notes, newest first
WHY = REPO_ROOT / "web" / "why.txt"  # c's explanation, in c's own words
PAGE = REPO_ROOT / "web" / "preview.html"
RECORD = REPO_ROOT / "record" / "verdicts.csv"
CALCULATED = REPO_ROOT / "record" / "calculated_level.csv"
# Storage readings seen in the news, newer than our own storage file. Typed in by hand.
PUBLISHED = REPO_ROOT / "record" / "published_readings.csv"


def likelihood(below: int, total: int) -> str:
    """The IPCC's (UN climate panel) words for how likely something is.

    Here the "chance" is only the share of our replays.
    """
    share = 100 * below / total
    for limit, word in ((1, "exceptionally unlikely"), (10, "very unlikely")):
        if share <= limit:
            return word
    if share < 33:
        return "unlikely"
    if share <= 66:
        return "about as likely as not"
    if share < 90:
        return "likely"
    return "very likely" if share < 99 else "virtually certain"


def counted(s: dict) -> str:
    return f"{s['low']} of {s['runs']} replays, {100 * s['low'] / s['runs']:.0f}%"


def verdict(replaced: dict, lost: dict) -> str:
    """One plain sentence covering both Russian gas cases."""
    first = likelihood(replaced["low"], replaced["runs"])
    second = likelihood(lost["low"], lost["runs"])
    return (f"Europe ending March below {LOW_LINE}% full is {first} if the banned Russian gas "
            f"is replaced ({counted(replaced)}), and {second} if none of it is ({counted(lost)}).")


def summary(paths: np.ndarray) -> dict:
    """The numbers the page needs for one slider position."""
    ends = paths[:, -1]
    return {
        "middle": round(float(np.median(ends)), 1),
        "worst": round(float(ends.min()), 1),
        "best": round(float(ends.max()), 1),
        "low": int((ends < LOW_LINE).sum()),
        "below30": int((ends < 30).sum()),
        "runs": len(ends),
        # For the chart: lowest, middle and highest replay on each day.
        "path": np.round(np.column_stack(
            [paths.min(0), np.median(paths, axis=0), paths.max(0)]), 1).tolist(),
    }


def read_csv(path) -> list:
    if not path.exists():
        return []
    with path.open() as f:
        return list(csv.DictReader(f))


def write_csv(path, rows: list) -> None:
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def save_verdict(entry: dict) -> list:
    """One row per day and method, so an older method's verdict is never overwritten."""
    key = (entry["made_on"], entry["method"])
    rows = [r for r in read_csv(RECORD) if (r["made_on"], r["method"]) != key] + [entry]
    write_csv(RECORD, rows)
    return rows


def compare_with_real(con, winter: Winter, paths: np.ndarray) -> list:
    """Freeze what we calculated the first time, then set real readings beside it."""
    # "method" says how a row was worked out; the first rows came from temperatures.
    saved = [{**r, "method": r.get("method") or "temperature rule"} for r in read_csv(CALCULATED)]
    done = {r["date"] for r in saved}
    middle = np.median(paths, axis=0)
    # Days are added once their gas flows have had time to settle, and never changed.
    settled = dt.date.today() - dt.timedelta(days=SETTLE_DAYS)
    new = [{"date": d.isoformat(), "calculated_pct": round(float(middle[i + 1]), 2),
            "made_on": dt.date.today().isoformat(),
            "method": "ENTSOG storage flows" if i < len(winter.measured) else "temperature rule"}
           for i, d in enumerate(winter.days)
           if winter.real[i] and d <= settled and d.isoformat() not in done]
    if new:
        write_csv(CALCULATED, saved + new)
    real = {d.isoformat(): pct for d, pct in con.sql("SELECT date, full_pct FROM eu_storage").fetchall()}
    return [{"date": r["date"], "calculated": float(r["calculated_pct"]), "real": real[r["date"]]}
            for r in read_csv(CALCULATED) if r["date"] in real]


def day_by_day(con, until: dt.date) -> list:
    """The last 60 days up to `until`: what arrived, and what was used (TWh)."""
    rows = con.sql(
        """SELECT date, lng_gwh, norway_gwh, other_pipeline_gwh, production_gwh,
                  storage_change_gwh, implied_demand_gwh
           FROM eu_gas_balance
           UNION ALL
           -- Days after the last reading: ENTSOG's own storage flows.
           SELECT date, lng_gwh, norway_gwh, other_pipeline_gwh, production_gwh,
                  entsog_storage_change_gwh,
                  lng_gwh + norway_gwh + other_pipeline_gwh + production_gwh - entsog_storage_change_gwh
           FROM eu_gas_arrivals
           WHERE date > (SELECT max(date) FROM eu_gas_balance) AND date <= ?
           ORDER BY date DESC LIMIT 60""", params=[until]).fetchall()
    names = ("lng", "norway", "pipes", "own", "change", "used")
    return [{"date": r[0].isoformat(), **{n: round(float(v) / 1000, 2) for n, v in zip(names, r[1:])}}
            for r in reversed(rows)]


def against_eurostat(con) -> list:
    """Our "used" beside Eurostat's, month by month, with the warning from sql/07."""
    rows = con.sql(
        """SELECT month, ours_twh, eurostat_twh, gap_pct, usual_gap_pct, warning
           FROM eu_used_check ORDER BY month DESC LIMIT 12""").fetchall()
    return [{"month": m, "ours": round(float(o)), "eurostat": round(float(e)),
             "gap": round(float(g), 1), "usual": None if u is None else round(float(u), 1),
             "warning": bool(w)} for m, o, e, g, u, w in reversed(rows)]


def flows_date(winter: Winter) -> str:
    """The last day with real gas flows. Stops the build if the flows have gone stale."""
    real = [d for i, d in enumerate(winter.days) if winter.real[i]]
    last = max(real, default=winter.start)
    if last < dt.date.today() - dt.timedelta(days=FLOWS_MAX_AGE):
        raise SystemExit(f"Gas flows stop at {last}. Too old to publish as today's page.")
    return last.isoformat()


def weather_dates() -> dict:
    """How new the weather behind this build is, so old weather never looks new."""
    known = known_weather()
    real_to = max(d for d, (_, kind) in known.items() if kind == "real")
    forecast = pd.read_csv(FORECAST_FILE)
    made = dt.date.fromisoformat(forecast.loc[forecast["kind"] == "forecast", "date"].min())
    today = dt.date.today()
    # Real temperatures normally run a day or two behind.
    old = made < today or real_to < today - dt.timedelta(days=3)
    return {"real_to": real_to.isoformat(), "forecast_made": made.isoformat(), "old": old}


def main() -> None:
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        winter = Winter(con)
        settings = {
            f"{lng},{norway},{colder},{case}":
                summary(winter.run(lng / 100, norway / 100, colder, case == "lost"))
            for lng in LNG_STEPS for norway in NORWAY_STEPS
            for colder in COLDER_STEPS for case in CASES}
        flows_to = flows_date(winter)
        check = compare_with_real(con, winter, winter.run())
        measured_to = winter.days[len(winter.measured) - 1] if len(winter.measured) else winter.start
        level_now = round(float(winter.run()[0, len(winter.measured)]), 1)
        daily = day_by_day(con, measured_to)
        eurostat = against_eurostat(con)
        tests = backtest(con)
        # What was really left on each past 31 March.
        march = [{"year": d.year, "pct": round(float(p), 1)} for d, p in con.sql(
            "SELECT date, full_pct FROM eu_storage WHERE month(date) = 3 AND day(date) = 31 "
            "ORDER BY date").fetchall()]

    today = {case: settings[f"0,0,0,{case}"] for case in CASES}
    sentence = verdict(today["replaced"], today["lost"])
    for case, label in CASES.items():
        s = today[case]
        entry = {
            "made_on": dt.date.today().isoformat(),
            "method": f"{METHOD}, {label}",
            "storage_data_to": winter.start.isoformat(),
            "low_line_pct": LOW_LINE,
            "verdict": f"{likelihood(s['low'], s['runs']).capitalize()}: {counted(s)}, "
                       f"end below {LOW_LINE}% full on 31 March.",
            "middle_pct": s["middle"],
            "worst_pct": s["worst"],
            "best_pct": s["best"],
            "runs_below_line": s["low"],
            "runs": s["runs"],
        }
        record = save_verdict(entry)
    calculated = read_csv(CALCULATED)
    why = WHY.read_text().strip()
    calculated_on = {r["date"]: float(r["calculated_pct"]) for r in calculated}
    published = [{"date": r["date"], "published": float(r["published_pct"]), "source": r["source"],
                  "url": r["url"], "calculated": calculated_on[r["date"]]}
                 for r in read_csv(PUBLISHED) if r["date"] in calculated_on]
    data = {
        "capacity": round(winter.capacity, 1),
        "weather": weather_dates(),
        "flows_to": flows_to,
        "measured_to": measured_to.isoformat(),
        "level_now": level_now,
        "notes": json.loads(NOTES.read_text()),
        "published": published,
        # Older methods stay in the file, but the page shows only the current one.
        "low_line": LOW_LINE,
        "dates": [d.isoformat() for d in [winter.start] + winter.days],
        "settings": settings,
        "record": [r for r in record if r["method"].startswith(METHOD)],
        "made_on": entry["made_on"],
        "storage_data_to": entry["storage_data_to"],
        "today": {case: {**{k: v for k, v in s.items() if k != "path"},
                         "word": likelihood(s["low"], s["runs"])} for case, s in today.items()},
        "check": check,
        "daily": daily,
        "eurostat": eurostat,
        "calculated_last": calculated[-1] if calculated else None,
        "tests": tests,
        "march": march,
        "prices": winters(),
        "oil": oil_switch(),
        "oil_history": oil_history(),
        "switch": switch_2022(),
        "signals": signals(today["replaced"]["middle"], today["lost"]["middle"],
                           entry["made_on"]),
        "refinery": refinery(),
        "why": "" if why.startswith("TO WRITE") else why,
    }
    # "<" is escaped so that no text can break out of the page's script.
    blob = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    PAGE.write_text(TEMPLATE.read_text().replace("__DATA__", blob))
    w = data["weather"]
    print(f"Weather: real temperatures to {w['real_to']}, forecast made {w['forecast_made']}"
          + (". OLD: the weather service gave nothing newer." if w["old"] else "."))
    print(sentence)
    for key in ("0,0,0,replaced", "0,0,0,lost", "-10,0,0,replaced", "0,-10,0,replaced",
                "0,0,1,replaced", "0,0,-1,replaced"):
        s = settings[key]
        print(f"  LNG,Norway,colder,case {key}: {s['worst']} / {s['middle']} / {s['best']}, "
              f"{s['low']}/{s['runs']} below {LOW_LINE}%")
    for t in tests:
        print(f"  test {t['winter']}: said {t['middle']} ({t['worst']} to {t['best']}), was {t['actual']}")
    print(f"Saved {PAGE.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
