"""
Download 30 past winters of temperatures (1 Dec to 31 Mar) from Open-Meteo.

    python scripts/download_weather_history.py

Same 11 cities as download_weather.py. One small file per winter in
data/raw/weather/history/. A winter already saved is skipped, so if the
free service says "slow down", just run the script again.
Data: Open-Meteo.com (CC BY 4.0).
"""

import time

import pandas as pd
import requests

from download_weather import CITIES
from load_storage import RAW_DIR

HISTORY_DIR = RAW_DIR / "weather" / "history"
FIRST_WINTER = 1996  # the winter that starts in December 1996
LAST_WINTER = 2025   # the winter that ended in March 2026


def one_winter(year: int) -> pd.DataFrame:
    """Temperatures for 1 Dec <year> to 31 Mar <year + 1>."""
    for attempt in range(1, 6):
        reply = requests.get(
            "https://archive-api.open-meteo.com/v1/archive",
            params={
                "latitude": ",".join(str(c[0]) for c in CITIES.values()),
                "longitude": ",".join(str(c[1]) for c in CITIES.values()),
                "start_date": f"{year}-12-01",
                "end_date": f"{year + 1}-03-31",
                "daily": "temperature_2m_mean",
                "timezone": "Europe/Berlin",
            },
            timeout=180,
        )
        if reply.status_code == 200:
            break
        print(f"    Open-Meteo said: {reply.text[:120]}  (waiting)")
        time.sleep(65)
    else:
        raise SystemExit("Open-Meteo is still refusing. Run this again later.")
    rows = []
    for (country, city), place in zip(CITIES.items(), reply.json()):
        daily = place["daily"]
        for date, temp in zip(daily["time"], daily["temperature_2m_mean"]):
            rows.append((year, date, country, temp, city[2]))
    return pd.DataFrame(rows, columns=["winter", "date", "country", "temp_c", "weight"])


def main() -> None:
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    for year in range(FIRST_WINTER, LAST_WINTER + 1):
        path = HISTORY_DIR / f"winter_{year}.csv"
        if path.exists():
            continue
        print(f"  winter {year}/{(year + 1) % 100:02d}")
        one_winter(year).to_csv(path, index=False)
        time.sleep(3)  # be polite to a free service
    print("Done.")


if __name__ == "__main__":
    main()
