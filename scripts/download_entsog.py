"""
Download EU gas flows from the ENTSOG Transparency Platform (free, no key).

Run from the project folder, with the venv active:
    python scripts/download_entsog.py

It saves one small compressed CSV per quarter in data/raw/entsog/.
The first run takes a few minutes. Later runs only re-download the recent
quarters, because operators still correct recent numbers.

Two requests per quarter:
  1. POINTS: flows at single border points and LNG terminals
     (gas arriving in, or leaving, the EU).
  2. TOTALS: ENTSOG's own country totals for production, demand and storage.

Which lines are counted or thrown away as duplicates is decided later,
in sql/04_supply_demand.sql, so the files here stay as ENTSOG sent them.
"""

import datetime as dt
import sys
import time

import pandas as pd
import requests

from load_storage import RAW_DIR

API = "https://transparency.entsog.eu/api/v1/"
ENTSOG_DIR = RAW_DIR / "entsog"
FIRST_YEAR = 2021  # same start as the storage data

EU = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split())

# Points that carried gas in 2021-2023 but are no longer in ENTSOG's current
# point list, so the automatic selection below would miss them.
RETIRED_POINTS = [
    "pl-tso-0001itp-00104entry",  # Kondratki, gas from Belarus (Yamal pipeline)
    "pl-tso-0002itp-00092entry",  # Wysokoje, gas from Belarus
    "pl-tso-0002itp-00094entry",  # Tieterowka, gas from Belarus
    "de-tso-0009lng-00066entry",  # Wilhelmshaven LNG, old point code
]


def get(endpoint: str, **params) -> list:
    """Ask ENTSOG for data and return the rows. Retries if the server is busy."""
    for attempt in range(1, 6):
        try:
            reply = requests.get(API + endpoint, params=params, timeout=180)
            if reply.status_code == 404:  # ENTSOG's way of saying "no rows"
                return []
            reply.raise_for_status()
            body = reply.json()
            return next((value for key, value in body.items() if key != "meta"), [])
        except (requests.RequestException, ValueError) as error:
            print(f"    attempt {attempt} failed ({type(error).__name__}), waiting...")
            time.sleep(15 * attempt)
    sys.exit("ENTSOG is not answering. Wait a few minutes and run the script again.")


def pick_points() -> dict:
    """Return {point id: 'lng' or 'pipeline'} for the points we want."""
    chosen = {}
    for p in get("operatorpointdirections", limit=-1):
        kind = p["pointType"] or ""
        if not p["hasData"] or p["tSOCountry"] not in EU:
            continue
        point_id = (p["operatorKey"] + p["pointKey"] + p["directionKey"]).lower()
        if kind == "LNG Entry point":
            chosen[point_id] = "lng"
        elif kind.startswith("Cross-Border Transmission") and (
            p["adjacentCountry"] not in EU or "Non-EU (import)" in kind
        ):
            # A border between an EU operator and a non-EU country.
            chosen[point_id] = "pipeline"
    for point_id in RETIRED_POINTS:
        chosen[point_id] = "lng" if "lng-" in point_id else "pipeline"
    return chosen


def quarter_rows(start: dt.date, end: dt.date, points: dict) -> pd.DataFrame:
    """Download one quarter and return it as one tidy table (GWh per day)."""
    common = {
        "from": start,
        "to": end,
        "periodType": "day",
        "timezone": "CET",
        "indicator": "Physical Flow",
        "limit": -1,  # -1 means "everything"
    }
    rows = []

    for r in get("operationaldata", pointDirection=",".join(points), **common):
        point_id = (r["operatorKey"] + r["pointKey"] + r["directionKey"]).lower()
        rows.append((r["periodFrom"][:10], points[point_id], r["directionKey"],
                     r["operatorKey"], r["pointKey"], r["pointLabel"], r["value"]))

    totals = {
        "Production": "production",
        "Distribution": "distribution",
        "Final Consumers": "final_consumers",
        "Storage": "storage",
    }
    for r in get("aggregateddata", adjacentSystemsKey=",".join(totals), **common):
        if r["countryKey"] in EU:
            rows.append((r["periodFrom"][:10], totals[r["adjacentSystemsKey"]], r["directionKey"],
                         r["operatorKey"], r["countryKey"], r["countryLabel"], r["value"]))

    table = pd.DataFrame(rows, columns=["date", "source", "direction", "operator", "point", "label", "gwh"])
    # ENTSOG sends kWh per day. 1 GWh = 1,000,000 kWh.
    table["gwh"] = pd.to_numeric(table["gwh"], errors="coerce") / 1_000_000
    return table


def main() -> None:
    ENTSOG_DIR.mkdir(parents=True, exist_ok=True)
    print("Getting the list of points...")
    points = pick_points()
    print(f"  {len(points)} border points and LNG terminals")

    yesterday = dt.date.today() - dt.timedelta(days=1)
    for year in range(FIRST_YEAR, yesterday.year + 1):
        for number, month in enumerate((1, 4, 7, 10), start=1):
            start = dt.date(year, month, 1)
            next_start = dt.date(year + (month == 10), (month + 2) % 12 + 1, 1)
            end = min(next_start - dt.timedelta(days=1), yesterday)
            if start > yesterday:
                break
            path = ENTSOG_DIR / f"entsog_{year}_Q{number}.csv.gz"
            # Quarters that ended over 90 days ago are settled: keep the file.
            if path.exists() and (yesterday - end).days > 90:
                continue
            print(f"  downloading {year} Q{number}")
            quarter_rows(start, end, points).to_csv(path, index=False)
    print("Done. Now run: python scripts/build_m1.py")


if __name__ == "__main__":
    main()
