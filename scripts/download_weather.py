"""
Download daily temperatures from Open-Meteo (free, no key).

    python scripts/download_weather.py

One city stands in for each big gas-using country. Saves one small file:
data/raw/weather/temperatures.csv
Data: Open-Meteo.com (CC BY 4.0).
"""

import datetime as dt
import shutil

import pandas as pd
import requests

from load_storage import RAW_DIR

WEATHER_FILE = RAW_DIR / "weather" / "temperatures.csv"
# A copy kept in the project, for when the weather service refuses and there is
# nothing newer on this computer.
SAVED_DIR = RAW_DIR / "weather" / "saved"


def fetch(url: str, params: dict) -> list:
    """Ask Open-Meteo. Raises RuntimeError if it refuses or cannot be reached."""
    try:
        reply = requests.get(url, params=params, timeout=180)
        if reply.status_code != 200:
            raise RuntimeError(f"Open-Meteo said: {reply.text[:200]}")
        return reply.json()
    except (requests.RequestException, ValueError) as error:
        raise RuntimeError(f"Open-Meteo could not be read ({type(error).__name__})") from error


def use_saved(target, why) -> None:
    """Keep the last weather we saved, and say how old it is. Stop if there is none."""
    saved = SAVED_DIR / target.name
    if not target.exists():
        if not saved.exists():
            raise SystemExit(f"{why} There is no saved weather to use instead.")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(saved, target)
    old = pd.read_csv(target).dropna(subset=["temp_c"])
    print(f"WEATHER NOT UPDATED. {why}\n"
          f"Using the saved {target.name}, with temperatures up to {old['date'].max()}.")

# country: (latitude, longitude, weight)
# Weight = rough yearly gas use in billion cubic metres. These are my own
# rounded estimates, used only so that a cold day in Germany counts for more
# than a cold day in Austria. Change them and rebuild to see the effect.
CITIES = {
    "DE": (50.90, 10.00, 83),  # central Germany
    "IT": (45.46, 9.19, 62),   # Milan
    "FR": (48.86, 2.35, 33),   # Paris
    "NL": (52.09, 5.12, 31),   # Utrecht
    "ES": (40.42, -3.70, 29),  # Madrid
    "PL": (52.23, 21.01, 19),  # Warsaw
    "BE": (50.85, 4.35, 15),   # Brussels
    "RO": (44.43, 26.10, 10),  # Bucharest
    "HU": (47.50, 19.04, 8),   # Budapest
    "AT": (48.21, 16.37, 7),   # Vienna
    "CZ": (50.08, 14.44, 7),   # Prague
}


def main() -> None:
    try:
        places = fetch(
            "https://archive-api.open-meteo.com/v1/archive",
            {
                "latitude": ",".join(str(c[0]) for c in CITIES.values()),
                "longitude": ",".join(str(c[1]) for c in CITIES.values()),
                "start_date": "2021-01-01",
                "end_date": dt.date.today() - dt.timedelta(days=2),
                "daily": "temperature_2m_mean",
                "timezone": "Europe/Berlin",
            })
    except RuntimeError as why:
        use_saved(WEATHER_FILE, why)
        return
    rows = []
    for (country, city), place in zip(CITIES.items(), places):
        daily = place["daily"]
        for date, temp in zip(daily["time"], daily["temperature_2m_mean"]):
            rows.append((date, country, temp, city[2]))
    WEATHER_FILE.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows, columns=["date", "country", "temp_c", "weight"]).to_csv(WEATHER_FILE, index=False)
    print(f"Saved {len(rows)} rows. Now run: python scripts/build_m1.py")


if __name__ == "__main__":
    main()
