"""
Steps 2, 3 and 4 of the page's story.

  Step 2  what the gas price did after winters with little gas left
  Step 3  the gas price above which oil is the cheaper fuel
  Step 4  how much expensive gas takes from a European refinery

Steps 2 and 3 show prices in euros per MWh, the usual unit for wholesale gas.
Step 4 shows US dollars per barrel of oil.
"""

import csv
import datetime as dt

from load_storage import REPO_ROOT

# One row per winter. Gas left on 31 March: Eurostat. Gas price: World Bank Pink
# Sheet, "Natural gas, Europe", US dollars per MMBtu (CC BY 4.0). Exchange rate:
# Eurostat monthly averages (ert_bil_eur_m).
WINTERS = REPO_ROOT / "story" / "winters.csv"
MWH_PER_MMBTU = 0.293071

# Gas and oil must be from the same month: the newest one in story/oil_history.csv
# (World Bank Pink Sheet gas price, Eurostat exchange rate, and the EU Weekly Oil
# Bulletin's EU average without taxes). scripts/download_monthly.py adds months.
OIL_HISTORY = REPO_ROOT / "story" / "oil_history.csv"
with OIL_HISTORY.open() as f:
    _NEWEST = list(csv.DictReader(f))[-1]
MONTH = f"{dt.date.fromisoformat(_NEWEST['month'] + '-01'):%B %Y}"
GAS_USD_PER_MMBTU = float(_NEWEST["gas_usd_mmbtu"])
USD_PER_EUR = float(_NEWEST["usd_per_eur"])
HEATING_OIL_EUR_PER_1000L = float(_NEWEST["heating_oil_eur_1000l"])
FUEL_OIL_EUR_PER_TONNE = float(_NEWEST["fuel_oil_eur_t"])

# Energy inside each fuel (net), IPCC 2006: heating oil 43.0 GJ/t at about 0.835 kg
# per litre; heavy fuel oil 40.4 GJ/t. Tonnes of CO2 per MWh: also IPCC 2006.
HEATING_OIL_MWH_PER_1000L = 9.96
FUEL_OIL_MWH_PER_TONNE = 11.22
GAS_CO2, HEATING_OIL_CO2, FUEL_OIL_CO2 = 0.202, 0.267, 0.279
NET_PER_GROSS = 0.902                # gas is sold on a slightly different energy basis
CARBON_EUR_PER_TONNE = 80
GAS_DELIVERY_EUR = 5                 # a guess, not sourced


# Step 4: what was left of TotalEnergies' published European refining margin (already
# after gas), US dollars. https://totalenergies.com/investors/main-indicators
# 2021 and 2022 are quarters in $ per tonne (an older measure); 2026 is quarters in
# $ per barrel.
LEFT_USD_PER_TONNE = {"2021": (5.3, 10.2, 8.8, 16.7), "2022": (46.3, 145.7, 99.2, 73.6)}
LEFT_2026_USD_PER_BARREL = (11.4, 13.5, 33.2)        # January to September
BARRELS_PER_TONNE = 7.5
# World Bank Pink Sheet, European gas, US dollars per MMBtu (2026: January to September).
GAS_USD_BY_YEAR = {"2021": 16.12, "2022": 40.34, "2026": (13.63 + 15.58 + 21.53) / 3}
GAS_MMBTU_PER_BARREL = 0.15          # our estimate, read from TotalEnergies' formula


def refinery() -> list:
    """Per barrel: what was left after gas, and the estimated gas bill."""
    left = {year: sum(q) / len(q) / BARRELS_PER_TONNE for year, q in LEFT_USD_PER_TONNE.items()}
    left["2026"] = sum(LEFT_2026_USD_PER_BARREL) / len(LEFT_2026_USD_PER_BARREL)
    return [{"year": year, "left": round(value, 1),
             "gas": round(GAS_MMBTU_PER_BARREL * GAS_USD_BY_YEAR[year], 1)}
            for year, value in left.items()]


def euros_per_mwh(usd_per_mmbtu: float, usd_per_eur: float) -> float:
    return usd_per_mmbtu / MWH_PER_MMBTU / usd_per_eur


def winters() -> list:
    """Least gas left first: the price in the winter, and in the summer after."""
    with WINTERS.open() as f:
        rows = list(csv.DictReader(f))
    out = [{
        "winter": r["winter"],
        "left_twh": int(r["left_twh"]),
        "during": round(euros_per_mwh(float(r["winter_usd_mmbtu"]), float(r["winter_usd_per_eur"]))),
        "after": round(euros_per_mwh(float(r["summer_usd_mmbtu"]), float(r["summer_usd_per_eur"]))),
    } for r in rows]
    return sorted(out, key=lambda r: r["left_twh"])


def breakeven(oil_eur_per_mwh: float, oil_co2: float) -> float:
    """Gas price (euros per MWh) above which this oil is cheaper to burn."""
    carbon = (oil_co2 - GAS_CO2) * CARBON_EUR_PER_TONNE
    return (oil_eur_per_mwh + carbon) * NET_PER_GROSS - GAS_DELIVERY_EUR


# Step 3, the long view: every month in story/oil_history.csv, from 2005.

def oil_history() -> list:
    """Gas price and the two "oil is cheaper above this" prices, month by month.

    Every month uses the same CO2 charge and delivery guess as the newest one.
    """
    with OIL_HISTORY.open() as f:
        return [{
            "month": r["month"],
            "gas": round(euros_per_mwh(float(r["gas_usd_mmbtu"]), float(r["usd_per_eur"])), 1),
            "fuel_oil": round(breakeven(
                float(r["fuel_oil_eur_t"]) / FUEL_OIL_MWH_PER_TONNE, FUEL_OIL_CO2), 1),
            "heating_oil": round(breakeven(
                float(r["heating_oil_eur_1000l"]) / HEATING_OIL_MWH_PER_1000L, HEATING_OIL_CO2), 1),
        } for r in csv.DictReader(f)]


# Eurostat energy balance (nrg_bal_c), EU27, petajoules, 2021, 2022, 2023.
# Industry is final energy use (FC_IND_E): oil is gas oil, fuel oil, LPG and
# petroleum coke. Refineries are their own energy use (NRG_PR_E): oil is fuel oil,
# LPG and gas oil. Refinery gas, their own by-product, is left out.
SWITCH_PJ = {
    "Industry": {"gas": (3454, 2980, 2810), "oil": (760, 803, 761)},
    "Refineries": {"gas": (343, 194, 247), "oil": (83, 140, 123)},
}
PJ_PER_BCM = 35  # about the energy in one billion cubic metres of gas


def switch_2022() -> list:
    """The same numbers in billion cubic metres of gas, or the same energy from oil."""
    return [{"who": who, **{fuel: [round(v / PJ_PER_BCM, 1) for v in values]
                            for fuel, values in fuels.items()}}
            for who, fuels in SWITCH_PJ.items()]


def oil_switch() -> dict:
    return {
        "month": MONTH,
        "gas": round(euros_per_mwh(GAS_USD_PER_MMBTU, USD_PER_EUR)),
        "fuel_oil": round(breakeven(FUEL_OIL_EUR_PER_TONNE / FUEL_OIL_MWH_PER_TONNE, FUEL_OIL_CO2)),
        "heating_oil": round(breakeven(
            HEATING_OIL_EUR_PER_1000L / HEATING_OIL_MWH_PER_1000L, HEATING_OIL_CO2)),
    }
