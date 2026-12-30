"""
Build the web page: verdict, "what if" sliders, checks and track record.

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

from backtest import backtest
from load_storage import DB_PATH, REPO_ROOT
from simulate_winter import Winter

LOW_LINE = 10                        # "low" means below this % on 31 March. PROVISIONAL.
LNG_STEPS = range(-30, 11, 5)        # % change in shipments
NORWAY_STEPS = range(-20, 1, 5)      # % change in Norway's gas
METHOD = "weather, shipments and Norway, extra gas on very cold days"
TEMPLATE = REPO_ROOT / "web" / "template.html"
WHY = REPO_ROOT / "web" / "why.txt"  # c's explanation, in c's own words
PAGE = REPO_ROOT / "web" / "preview.html"
RECORD = REPO_ROOT / "record" / "verdicts.csv"
CALCULATED = REPO_ROOT / "record" / "calculated_level.csv"


def verdict(below: int, total: int) -> str:
    """One plain sentence, chosen by how many replays end below the low line."""
    if below == 0:
        word = "Comfortable so far"
    elif below <= total / 6:
        word = "Tight, but usually above the low line"
    elif below <= total / 2:
        word = "At real risk"
    else:
        word = "Likely to run low"
    return (f"{word}: {below} of {total} replays of the winter leave Europe's gas stores "
            f"below {LOW_LINE}% full on 31 March.")


def summary(paths: np.ndarray) -> dict:
    """The numbers the page needs for one slider position."""
    ends = paths[:, -1]
    return {
        "middle": round(float(np.median(ends)), 1),
        "worst": round(float(ends.min()), 1),
        "best": round(float(ends.max()), 1),
        "low": int((ends < LOW_LINE).sum()),
        "below20": int((ends < 20).sum()),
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
    if not CALCULATED.exists():
        middle = np.median(paths, axis=0)
        write_csv(CALCULATED, [
            {"date": d.isoformat(), "calculated_pct": round(float(middle[i + 1]), 2),
             "made_on": dt.date.today().isoformat()}
            for i, d in enumerate(winter.days) if winter.real[i]])
    real = {d.isoformat(): pct for d, pct in con.sql("SELECT date, full_pct FROM eu_storage").fetchall()}
    return [{"date": r["date"], "calculated": float(r["calculated_pct"]), "real": real[r["date"]]}
            for r in read_csv(CALCULATED) if r["date"] in real]


def main() -> None:
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        winter = Winter(con)
        settings = {f"{lng},{norway}": summary(winter.run(lng / 100, norway / 100))
                    for lng in LNG_STEPS for norway in NORWAY_STEPS}
        check = compare_with_real(con, winter, winter.run())
        tests = backtest(con)

    today = settings["0,0"]
    entry = {
        "made_on": dt.date.today().isoformat(),
        "method": METHOD,
        "storage_data_to": winter.start.isoformat(),
        "low_line_pct": LOW_LINE,
        "verdict": verdict(today["low"], today["runs"]),
        "middle_pct": today["middle"],
        "worst_pct": today["worst"],
        "best_pct": today["best"],
        "runs_below_line": today["low"],
        "runs": today["runs"],
    }
    calculated = read_csv(CALCULATED)
    why = WHY.read_text().strip()
    data = {
        "low_line": LOW_LINE,
        "dates": [d.isoformat() for d in [winter.start] + winter.days],
        "settings": settings,
        "record": save_verdict(entry),
        "today": entry,
        "check": check,
        "calculated_last": calculated[-1] if calculated else None,
        "tests": tests,
        "why": "" if why.startswith("TO WRITE") else why,
    }
    # "<" is escaped so that no text can break out of the page's script.
    blob = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    PAGE.write_text(TEMPLATE.read_text().replace("__DATA__", blob))
    print(entry["verdict"])
    for key in ("0,0", "-10,0", "0,-10", "-20,-10"):
        s = settings[key]
        print(f"  shipments,Norway {key}: middle {s['middle']}%, {s['low']}/{s['runs']} below {LOW_LINE}%")
    print(f"Saved {PAGE.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
