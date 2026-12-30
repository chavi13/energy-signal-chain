"""
Download the last few days and the next 10 days of temperatures from Open-Meteo.

    python scripts/download_weather_forecast.py

The archive (download_weather.py) runs a couple of days behind, so this
fills that gap and adds the forecast. Same 11 cities. Saves
data/raw/weather/forecast.csv, with each row marked 'recent' (already
happened) or 'forecast' (still to come). Run it again each day.
Data: Open-Meteo.com (CC BY 4.0).
"""

import datetime as dt

import pandas as pd
import requests

from download_weather import CITIES
from load_storage import RAW_DIR

FORECAST_FILE = RAW_DIR / "weather" / "forecast.csv"
DAYS_BACK = 10
DAYS_AHEAD = 11  # today and the 10 days after it


def main() -> None:
    reply = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": ",".join(str(c[0]) for c in CITIES.values()),
            "longitude": ",".join(str(c[1]) for c in CITIES.values()),
            "past_days": DAYS_BACK,
            "forecast_days": DAYS_AHEAD,
            "daily": "temperature_2m_mean",
            "timezone": "Europe/Berlin",
        },
        timeout=180,
    )
    if reply.status_code != 200:
        raise SystemExit(f"Open-Meteo said: {reply.text[:200]}")
    today = dt.date.today().isoformat()
    rows = []
    for (country, city), place in zip(CITIES.items(), reply.json()):
        daily = place["daily"]
        for date, temp in zip(daily["time"], daily["temperature_2m_mean"]):
            kind = "recent" if date < today else "forecast"
            rows.append((date, country, temp, city[2], kind))
    FORECAST_FILE.parent.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame(rows, columns=["date", "country", "temp_c", "weight", "kind"])
    table.to_csv(FORECAST_FILE, index=False)
    print(f"Saved temperatures up to {table['date'].max()}.")


if __name__ == "__main__":
    main()
