"""
Steps 2 and 3 of the page's story.

  Step 2  what the gas price did after winters with little gas left
  Step 3  the gas price above which oil is the cheaper fuel

All prices are shown in euros per MWh, the usual unit for wholesale gas.
"""

import csv

from load_storage import REPO_ROOT

# One row per winter. Gas left on 31 March: Eurostat. Gas price: World Bank Pink
# Sheet, "Natural gas, Europe", US dollars per MMBtu (CC BY 4.0). Exchange rate:
# Eurostat monthly averages (ert_bil_eur_m).
WINTERS = REPO_ROOT / "story" / "winters.csv"
MWH_PER_MMBTU = 0.293071

# Gas and oil must be from the same month: November 2026.
MONTH = "November 2026"
GAS_USD_PER_MMBTU = 28.37            # World Bank Pink Sheet
USD_PER_EUR = 1.1064                 # Eurostat
# EU average without taxes, from the EU Weekly Oil Bulletin.
HEATING_OIL_EUR_PER_1000L = 1161.53   # average of 5 Mondays, 2 to 30 November
FUEL_OIL_EUR_PER_TONNE = 699.84       # same five weeks; 1% sulphur or less

# Energy inside each fuel (net), IPCC 2006: heating oil 43.0 GJ/t at about 0.835 kg
# per litre; heavy fuel oil 40.4 GJ/t. Tonnes of CO2 per MWh: also IPCC 2006.
HEATING_OIL_MWH_PER_1000L = 9.96
FUEL_OIL_MWH_PER_TONNE = 11.22
GAS_CO2, HEATING_OIL_CO2, FUEL_OIL_CO2 = 0.202, 0.267, 0.279
NET_PER_GROSS = 0.902                # gas is sold on a slightly different energy basis
CARBON_EUR_PER_TONNE = 80
GAS_DELIVERY_EUR = 5                 # a guess, not sourced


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


def oil_switch() -> dict:
    return {
        "month": MONTH,
        "gas": round(euros_per_mwh(GAS_USD_PER_MMBTU, USD_PER_EUR)),
        "fuel_oil": round(breakeven(FUEL_OIL_EUR_PER_TONNE / FUEL_OIL_MWH_PER_TONNE, FUEL_OIL_CO2)),
        "heating_oil": round(breakeven(
            HEATING_OIL_EUR_PER_1000L / HEATING_OIL_MWH_PER_1000L, HEATING_OIL_CO2)),
    }
