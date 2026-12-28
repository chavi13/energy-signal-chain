# Energy Signal Chain

A learning project that follows tightness through the energy chain:
LNG arbitrage → European gas balance and storage → gas-to-oil switching → refined product cracks.
The hub, built first, is the European gas balance and a forecast of winter storage risk.

## Status

- **M0 Foundations:** done (Python, DuckDB, repo).
- **M1 EU gas balance:** storage (AGSI+) plus daily supply and demand (ENTSOG).
  Demand is worked out as supply minus storage change. Still to come: how weather drives demand (Open-Meteo).

## Rebuild everything

From the project folder, with the virtual environment active:

```bash
source .venv/bin/activate
pip install -r requirements.txt
python scripts/download_entsog.py
python scripts/build_m1.py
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
| `scripts/build_m1.py` | Runs all of the above in order, then the checks |
| `scripts/show.py` | Prints the result of any query |
| `LEARNING_GUIDE.md` | Line-by-line walkthrough, exercises and quiz for M1 |

## Data source

EU gas storage data: **Gas Infrastructure Europe (GIE), AGSI+ transparency platform**,
<https://agsi.gie.eu>. GIE requires a clear indication of GIE as the data source when
its data is used or republished. The raw file in `data/raw/` is an unmodified AGSI+ download.

Gas flow data: **ENTSOG Transparency Platform**, <https://transparency.entsog.eu>.
