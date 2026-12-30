"""
Build the preview web page: a verdict, a "what if" slider and a track record.

    python scripts/build_preview.py

Runs the winter estimate once for every slider setting, saves today's
verdict in record/verdicts.csv, and writes web/preview.html from
web/template.html. Needs the same files as simulate_winter.py.
"""

import csv
import datetime as dt
import json

import duckdb

from load_storage import DB_PATH, REPO_ROOT
from simulate_winter import finishes, known_days, simulate

LOW_LINE = 10          # "low" means below this % on 31 March. PROVISIONAL: c to choose.
SLIDER = range(-15, 11)  # % change in gas arriving
TEMPLATE = REPO_ROOT / "web" / "template.html"
PAGE = REPO_ROOT / "web" / "preview.html"
RECORD = REPO_ROOT / "record" / "verdicts.csv"


def verdict(below: int, total: int) -> str:
    """One plain sentence, chosen by how many past winters end below the low line."""
    if below == 0:
        word = "Comfortable so far"
    elif below <= total / 6:
        word = "Tight, but usually above the low line"
    elif below <= total / 2:
        word = "At real risk"
    else:
        word = "Likely to run low"
    return (f"{word}: {below} of {total} past winters would leave Europe's gas stores "
            f"below {LOW_LINE}% full on 31 March.")


def one_setting(paths) -> dict:
    """The numbers the page needs for one slider position."""
    ends = finishes(paths)["full_pct"]
    daily = paths.groupby("date")["full_pct"]
    return {
        "middle": round(ends.median(), 1),
        "worst": round(ends.min(), 1),
        "best": round(ends.max(), 1),
        "low": int((ends < LOW_LINE).sum()),
        "below20": int((ends < 20).sum()),
        "winters": len(ends),
        # For the chart: the lowest, middle and highest run on each day.
        "path": [[round(a, 1), round(b, 1), round(c, 1)]
                 for a, b, c in zip(daily.min(), daily.median(), daily.max())],
    }


def save_verdict(entry: dict) -> list:
    """Add today's verdict to the record (one per day) and return the whole record."""
    rows = []
    if RECORD.exists():
        with RECORD.open() as f:
            rows = list(csv.DictReader(f))
    rows = [r for r in rows if r["made_on"] != entry["made_on"]] + [entry]
    RECORD.parent.mkdir(exist_ok=True)
    with RECORD.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(entry))
        writer.writeheader()
        writer.writerows(rows)
    return rows


def main() -> None:
    known = known_days()
    # The "what if" only changes days that have not happened yet.
    change_from = min(day for day, (_, kind) in known.items() if kind == "forecast")
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        start = con.sql("SELECT max(date) FROM eu_storage").fetchall()[0][0]
        runs = {str(step): simulate(con, known, step / 100, change_from) for step in SLIDER}
    settings = {step: one_setting(paths) for step, paths in runs.items()}
    dates = sorted({str(d)[:10] for d in runs["0"]["date"]})

    today = settings["0"]
    entry = {
        "made_on": dt.date.today().isoformat(),
        "storage_data_to": start.isoformat(),
        "low_line_pct": LOW_LINE,
        "verdict": verdict(today["low"], today["winters"]),
        "middle_pct": today["middle"],
        "worst_pct": today["worst"],
        "best_pct": today["best"],
        "winters_below_line": today["low"],
    }
    data = {"low_line": LOW_LINE, "dates": dates, "settings": settings,
            "record": save_verdict(entry), "today": entry}
    page = TEMPLATE.read_text().replace("__DATA__", json.dumps(data, separators=(",", ":")))
    PAGE.write_text(page)
    print(entry["verdict"])
    for step in ("-10", "-5", "0", "5"):
        s = settings[step]
        print(f"  gas arriving {int(step):+d}%: middle {s['middle']}%, {s['low']} below {LOW_LINE}%, "
              f"{s['below20']} below 20%")
    print(f"Saved {PAGE.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
