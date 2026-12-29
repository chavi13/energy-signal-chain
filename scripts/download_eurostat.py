"""
Download Eurostat's monthly EU gas consumption (free, no key).

    python scripts/download_eurostat.py

This is an outside opinion on our "used" number. It comes from national
statistics offices, not from pipelines, and runs about two months behind.
Saves: data/raw/eurostat/gas_used_monthly.csv
"""

import pandas as pd
import requests

from load_storage import RAW_DIR

EUROSTAT_FILE = RAW_DIR / "eurostat" / "gas_used_monthly.csv"


def main() -> None:
    reply = requests.get(
        "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/nrg_cb_gasm",
        params={
            "geo": "EU27_2020",        # the 27 EU countries
            "siec": "G3000",           # natural gas
            "nrg_bal": "IC_CAL_MG",    # inland consumption (calculated)
            "unit": "TJ_GCV",          # terajoules
            "sinceTimePeriod": "2021-01",
        },
        timeout=180,
    )
    reply.raise_for_status()
    body = reply.json()
    # We filtered everything except time, so each value's number is the month's position.
    months = body["dimension"]["time"]["category"]["index"]
    rows = [
        (month, body["value"][str(position)] / 3600)  # 3,600 TJ = 1 TWh
        for month, position in months.items()
        if str(position) in body["value"]
    ]
    EUROSTAT_FILE.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=["month", "used_twh"]).to_csv(EUROSTAT_FILE, index=False)
    print(f"Saved {len(rows)} months, up to {rows[-1][0]}. Now run: python scripts/build_m1.py")


if __name__ == "__main__":
    main()
