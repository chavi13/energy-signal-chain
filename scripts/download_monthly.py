"""
Fetch the monthly figures behind the page: gas and oil prices, the exchange
rate, and what Europe and Asia paid for a shipload of US gas.

    python scripts/download_monthly.py

It updates story/oil_history.csv and data/ships_monthly.csv. A source that
fails, or whose file no longer matches the months already saved, is skipped:
the saved figures stay, under their own month, and the daily build carries on.
What happened is written to data/raw/monthly_status.json.
"""

import csv
import datetime as dt
import io
import json
import re
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
OIL = ROOT / "story" / "oil_history.csv"
SHIPS = ROOT / "data" / "ships_monthly.csv"
STATUS = ROOT / "data" / "raw" / "monthly_status.json"

WORLD_BANK_PAGE = "https://www.worldbank.org/en/research/commodity-markets"
OIL_BULLETIN = ("https://energy.ec.europa.eu/document/download/906e60ca-8b6a-44e7-8589-652854d2fd3f_en"
                "?filename=Weekly_Oil_Bulletin_Prices_History_maticni_4web.xlsx")
EUROSTAT_RATE = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/ert_bil_eur_m"
                 "?format=JSON&currency=USD&statinfo=AVG&unit=NAC&sinceTimePeriod=2005-01")
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
ACER = "https://aegis.acer.europa.eu/terminal/price_assessments/historical_data"
EIA = "https://www.eia.gov/dnav/ng/xls/NG_MOVE_EXPC_S1_M.xls"


def get(url):
    response = requests.get(url, timeout=120)
    response.raise_for_status()
    return response.content


def number(value):
    """A spreadsheet cell as a number, or None."""
    try:
        result = float(str(value).replace(",", ""))
    except ValueError:
        return None
    return result if result == result else None


def check(name, fresh, saved, allowed, share=0.95):
    """Stop if the download disagrees with the months we already have."""
    both = [m for m in saved if m in fresh]
    if len(both) < 0.9 * len(saved):
        raise ValueError(f"{name}: only {len(both)} of {len(saved)} saved months found")
    agree = sum(abs(fresh[m] - saved[m]) <= allowed(saved[m]) for m in both)
    if agree < share * len(both):
        raise ValueError(f"{name}: only {agree} of {len(both)} months match the saved ones")


# ---------- gas price, oil prices, exchange rate ----------

def world_bank_gas():
    page = get(WORLD_BANK_PAGE).decode("utf-8", "replace")
    link = re.search(r"""https?://[^"']*Historical-Data-Monthly[^"']*""", page).group(0)
    sheet = pd.read_excel(io.BytesIO(get(link)), sheet_name="Monthly Prices",
                          header=None, engine="calamine")
    column = next(c for c in sheet.columns
                  if sheet[c].head(12).astype(str).str.strip().str.startswith("Natural gas, Europe").any())
    result = {}
    for month, value in zip(sheet[0].astype(str), sheet[column]):
        found = re.fullmatch(r"(\d{4})M(\d{2})", month.strip())
        if found and number(value) is not None:
            result[f"{found[1]}-{found[2]}"] = number(value)
    return result


def exchange_rate():
    data = json.loads(get(EUROSTAT_RATE))
    return {month: data["value"][str(i)]
            for month, i in data["dimension"]["time"]["category"]["index"].items()
            if str(i) in data["value"]}


def oil_bulletin():
    """Monthly means of the weekly EU averages without taxes, for finished months."""
    sheet = pd.read_excel(io.BytesIO(get(OIL_BULLETIN)), sheet_name="Prices wo taxes",
                          header=None, engine="calamine")

    def column(name):
        return next(c for c in sheet.columns
                    if sheet[c].head(10).astype(str).str.strip().eq(name).any())

    heating = column("EU_price_wo_tax_heating_oil")
    fuel = column("EU_price_wo_tax_fuel_oil_1")
    weeks = {}
    for when, h, f in zip(sheet[0], sheet[heating], sheet[fuel]):
        if isinstance(when, (dt.date, pd.Timestamp)) and number(h) and number(f):
            weeks.setdefault(f"{when.year}-{when.month:02d}", []).append((number(h), number(f)))
    newest = max(weeks)  # this month may not be finished
    return {month: (sum(h for h, _ in w) / len(w), sum(f for _, f in w) / len(w), len(w))
            for month, w in weeks.items() if month < newest}


def update_oil():
    with OIL.open() as f:
        saved = {r["month"]: r for r in csv.DictReader(f)}
    old = lambda column: {m: float(r[column]) for m, r in saved.items()}

    gas = world_bank_gas()
    check("World Bank gas price", gas, old("gas_usd_mmbtu"), lambda v: 0.03 * v)
    rate = exchange_rate()
    check("Eurostat exchange rate", rate, old("usd_per_eur"), lambda v: 0.005 * v)
    oil = oil_bulletin()
    check("Oil Bulletin heating oil", {m: v[0] for m, v in oil.items()},
          old("heating_oil_eur_1000l"), lambda v: 0.02 * v)
    check("Oil Bulletin fuel oil", {m: v[1] for m, v in oil.items()},
          old("fuel_oil_eur_t"), lambda v: 0.02 * v)

    for month in sorted(set(gas) & set(rate) & set(oil)):
        if month < min(saved):
            continue
        heating, fuel, weeks = oil[month]
        saved[month] = {"month": month, "gas_usd_mmbtu": round(gas[month], 2),
                        "usd_per_eur": round(rate[month], 4),
                        "heating_oil_eur_1000l": round(heating, 2),
                        "fuel_oil_eur_t": round(fuel, 2), "weeks": weeks}
    write(OIL, [saved[m] for m in sorted(saved)])
    return max(saved)


# ---------- ships ----------
# The method is the one behind step 2: one average US cargo, sold in Europe or
# in Asia, less the gas burnt on the way and the hire of the ship.

LOADED = 2625.6 / 787 * 1.037e6           # MMBtu, average 2026 cargo to Europe (US DOE)
BURN = 174_000 * 0.985 * 0.00085 * 23     # MMBtu boiled off per sailing day (Spark)
EUROPE_DAYS = (25, 30)                    # sailing days, days of hire
CAPE, PANAMA = (68, 73), (40, 45)         # to Asia (EIA sailing days)
HIRE = (12_500, 51_000, 150_000)          # dollars a day: low, middle, high
# March 2026: the monthly average says Asia, but it depended on the day and the
# route (step 2 explains), so it is shown as too close to say.
BY_HAND = {"2026-03": "close"}

EUROPE_COUNTRIES = ("Belgium Croatia Finland France Germany Greece Italy Lithuania Malta "
                    "Netherlands Poland Portugal Spain Turkiye United_Kingdom").split()
ASIA_COUNTRIES = ("Bangladesh China India Indonesia Japan Malaysia Pakistan Philippines "
                  "Singapore South_Korea Taiwan Thailand Vietnam").split()


def money(price, route, hire):
    return ((LOADED - BURN * route[0]) * price - hire * route[1]) / 1e6


def compare(europe, asia):
    """(Asia minus Europe, $ million, middle hire and long route; who clearly wins)"""
    gap = lambda hire, route: money(asia, route, hire) - money(europe, EUROPE_DAYS, hire)
    wins = [gap(h, r) > 0 for h in HIRE for r in (CAPE, PANAMA)]
    winner = "Asia" if all(wins) else "close" if any(wins) else "Europe"
    return gap(51_000, CAPE), winner


def fred(series):
    table = pd.read_csv(io.BytesIO(get(FRED + series)))
    return {str(d)[:7]: number(v) for d, v in zip(table.iloc[:, 0], table[series]) if number(v)}


def acer_ratio():
    """Price of gas by ship in north-west Europe, as a share of the pipeline price."""
    table = pd.read_csv(io.BytesIO(get(ACER)), encoding="latin-1", parse_dates=["DATE"])
    nwe, eu, gap = "NORTH-WEST EUROPE PRICE (EUR/MWh)", "EU PRICE (EUR/MWh)", "LNG BENCHMARK (EUR/MWh)"
    table = table.dropna(subset=[nwe, eu, gap])
    table["ratio"] = table[nwe] / (table[eu] - table[gap])
    months = table.groupby(table["DATE"].dt.strftime("%Y-%m"))["ratio"].agg(["mean", "count"])
    return months.loc[months["count"] >= 10, "mean"].to_dict()


def us_exports():
    """{month: (percent of US ship exports to Europe, percent to Asia)}"""
    sheet = pd.read_excel(io.BytesIO(get(EIA)), sheet_name="Data 1", header=None, engine="calamine")
    names = [str(x) for x in sheet.iloc[2]]
    data = sheet.iloc[3:]
    months = pd.to_datetime(data[0]).dt.strftime("%Y-%m")

    def total(countries):
        columns = []
        for country in countries:
            found = [i for i, n in enumerate(names)
                     if "by Vessel" in n and re.search(r" to\s+%s \(" % country.replace("_", " "), n)]
            if len(found) != 1:
                raise ValueError(f"EIA: no single column for {country}")
            columns.append(found[0])
        return data[columns].apply(pd.to_numeric, errors="coerce").fillna(0).sum(axis=1)

    every = [i for i, n in enumerate(names) if "Liquefied U.S. Natural Gas Exports by Vessel (" in n]
    everything = pd.to_numeric(data[every[0]], errors="coerce")
    europe, asia = total(EUROPE_COUNTRIES), total(ASIA_COUNTRIES)
    return {m: (100 * e / t, 100 * a / t)
            for m, e, a, t in zip(months, europe, asia, everything) if t > 0}


def update_ships(today=None):
    this_month = (today or dt.date.today()).strftime("%Y-%m")
    with SHIPS.open() as f:
        saved = {r["month"]: r for r in csv.DictReader(f)}
    ttf, asia, ratio = fred("PNGASEUUSDM"), fred("PNGASJPUSDM"), acer_ratio()
    months = [m for m in sorted(set(ttf) & set(asia) & set(ratio)) if min(saved) <= m < this_month]
    results = {m: compare(ttf[m] * ratio[m], asia[m]) for m in months}
    check("ship prices", {m: r[0] for m, r in results.items()},
          {m: float(r["asia_minus_europe_musd_per_ship"]) for m, r in saved.items()},
          lambda v: 0.5, share=0.9)
    try:
        shares = us_exports()
        check("US exports", {m: s[0] for m, s in shares.items()},
              {m: float(r["share_to_europe_pct"]) for m, r in saved.items() if r["share_to_europe_pct"]},
              lambda v: 3, share=0.9)
    except Exception as error:  # the prices can still move on without the shares
        shares = {}
        warn("US exports", error)
    for month, (gap, winner) in results.items():
        row = saved.get(month, {"month": month, "share_to_europe_pct": "", "share_to_asia_pct": ""})
        row["asia_minus_europe_musd_per_ship"] = round(gap, 1) + 0.0
        row["clear_winner"] = BY_HAND.get(month, winner)
        if month in shares:
            row["share_to_europe_pct"], row["share_to_asia_pct"] = (round(s, 1) for s in shares[month])
        saved[month] = row
    write(SHIPS, [saved[m] for m in sorted(saved)])
    return max(saved)


# ---------- running ----------

FAILED = {}


def warn(name, error):
    FAILED[name] = f"{type(error).__name__}: {error}"[:300]
    print(f"::warning::{name} not updated, saved figures kept. {FAILED[name]}")


def write(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    latest = {}
    for name, update in (("gas and oil prices", update_oil), ("ships", update_ships)):
        try:
            latest[name] = update()
            print(f"{name}: up to {latest[name]}")
        except Exception as error:
            warn(name, error)
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps({"latest_month": latest, "not_updated": FAILED}))


if __name__ == "__main__":
    main()
