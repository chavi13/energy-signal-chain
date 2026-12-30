# Energy Signal Chain

A learning project that follows tightness through the energy chain:
LNG arbitrage → European gas balance and storage → gas-to-oil switching → refined product cracks.
The hub, built first, is the European gas balance and a forecast of winter storage risk.

## Status

- **M0 Foundations:** done (Python, DuckDB, repo).
- **M1 EU gas balance:** storage (AGSI+) plus daily supply and demand (ENTSOG).
  Norway is its own supply line. Demand is worked out as supply minus storage change. Weather (Open-Meteo, CC BY 4.0) explains demand. Each month is checked against Eurostat.
- **M2 Winter risk engine:** 120 replays (weather and gas arriving), two cases for the Russian gas ban, tested on five past winters, preview page built. The preview page on claude.ai is open to anyone with the link; the separate website is not published.

## Rebuild everything

From the project folder, with the virtual environment active:

```bash
source .venv/bin/activate
pip install -r requirements.txt
python scripts/download_entsog.py
python scripts/download_weather.py
python scripts/download_eurostat.py
python scripts/build_m1.py
python scripts/download_weather_history.py
python scripts/download_weather_forecast.py
python scripts/simulate_winter.py
python scripts/build_preview.py
```

This reads the newest `data/raw/StorageData_GIE_*.csv`, rebuilds `data/energy.duckdb`
(not stored in git, since it can always be rebuilt), runs data checks and prints a summary.

Look inside a table:

```bash
python scripts/show.py "SELECT * FROM eu_storage_monthly ORDER BY month DESC LIMIT 6"
```

## What's where

| Path | What it does |
|---|---|
| `scripts/load_storage.py` | Reads the AGSI+ CSV into the table `eu_storage` |
| `sql/01_storage_balance.sql` | Daily balance: net flow vs reported stock change, and the gap |
| `sql/02_storage_vs_history.sql` | Each day compared with the same day in the previous 5 years |
| `sql/03_monthly_balance.sql` | The daily balance rolled up to months |
| `scripts/download_entsog.py` | Downloads gas flows from ENTSOG into `data/raw/entsog/` |
| `scripts/load_entsog.py` | Loads them into the table `entsog_flows` |
| `sql/04_supply_demand.sql` | Daily supply, storage change and demand |
| `sql/05_yearly_balance.sql` | The same by year |
| `scripts/download_weather.py` | Downloads daily temperatures from Open-Meteo into `data/raw/weather/` |
| `scripts/load_weather.py` | Loads them into the table `temperatures` |
| `sql/06_weather_demand.sql` | One European cold number (HDD) per gas day, next to gas used |
| `scripts/fit_weather.py` | Fits the rule linking cold weather to gas use and tests it |
| `scripts/download_eurostat.py` | Downloads Eurostat's monthly EU gas consumption |
| `scripts/load_eurostat.py` | Loads it into the table `eurostat_used` |
| `sql/07_eurostat_check.sql` | Compares our monthly "used" with Eurostat and flags unusual gaps |
| `scripts/build_m1.py` | Runs all of the above in order, then the checks |
| `scripts/download_weather_history.py` | Downloads 30 past winters of temperatures |
| `scripts/download_weather_forecast.py` | Downloads the last few days and the 10-day forecast |
| `scripts/simulate_winter.py` | Winter estimate: 120 replays to 31 March |
| `scripts/build_preview.py` | Builds `web/preview.html`, a summary table, then a five-step story: gas left on 31 March, where gas ships go, gas price after low winters, when oil is cheaper, what expensive gas does to refineries |
| `scripts/signals.py` | The rule for each of the five steps: Alert, Watch or Calm, shown in the table at the top of the page |
| `scripts/download_monthly.py` | Fetches each new month of gas and oil prices, exchange rate, ship prices and US exports. A source that fails keeps the saved months |
| `scripts/story.py` | Steps 2 to 4: price history (`story/winters.csv`), the oil-or-gas price in euros per MWh, and the refinery gas bill in US dollars per barrel |
| `record/verdicts.csv` | Each verdict as it was made, to be scored later |
| `record/published_readings.csv` | Storage readings seen in the news, to check our calculated level. Typed in by hand |
| `scripts/backtest.py` | Tests the method on five past winters |
| `web/why.txt` | Your explanation. Not shown on the private page for now; going public still asks for it |
| `.github/workflows/daily.yml` | Fetches new monthly figures, rebuilds the page once a day and after page changes, and saves it with the track record on the `daily-data` branch. A scheduled Claude task copies it to the claude.ai page. The refinery figures and news quotes are typed by hand |
| `scripts/add_note.py` | Adds the weekly AI note (`story/notes.json`), with every number filled in from the page |
| `.github/workflows/publish.yml` | Publishes the page, only when you run it |
| `scripts/show.py` | Prints the result of any query |
| `LEARNING_GUIDE.md` | Line-by-line walkthrough, exercises and quiz for M1 |

## Data source

EU gas storage data: **Gas Infrastructure Europe (GIE), AGSI+ transparency platform**,
<https://agsi.gie.eu>. GIE requires a clear indication of GIE as the data source when
its data is used or republished. The raw file in `data/raw/` is an unmodified AGSI+ download.

Gas flow data: **ENTSOG Transparency Platform**, <https://transparency.entsog.eu>.

Monthly consumption check: **Eurostat**, dataset `nrg_cb_gasm`.
