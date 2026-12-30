"""
One rule for each of the five links, giving Alert, Watch or Calm.

Only the 11% emergency line comes from an outside source (ENTSOG). Every other
cut-off is our own choice.
"""

import csv
import datetime as dt
import statistics

from story import (GAS_MMBTU_PER_BARREL, LEFT_2026_USD_PER_BARREL, OIL_HISTORY, REPO_ROOT,
                   oil_history, oil_switch)

SHIPS = REPO_ROOT / "data" / "ships_monthly.csv"

STORAGE_ALERT, STORAGE_WATCH = 11, 35   # % full on 31 March
PRICE_ALERT, PRICE_WATCH = 25, 10       # % above the average of the 12 months before
REFINERY_ALERT, REFINERY_WATCH = 50, 25  # gas, as % of the money made on a barrel


def month_name(month: str) -> str:
    return dt.date.fromisoformat(month + "-01").strftime("%B %Y")


def gas_left(pct: float, lost: float, made_on: str) -> dict:
    signal = "Alert" if pct < STORAGE_ALERT else "Watch" if pct < STORAGE_WATCH else "Calm"
    start = "Low: about" if signal != "Calm" else "About"
    made = dt.date.fromisoformat(made_on).strftime("%-d %B %Y")
    return {"step": "Gas left", "signal": signal,
            "text": f"{start} {pct:.0f}% full by 31 March",
            "detail": f"Estimate made {made}. {lost:.0f}% if banned Russian ship gas is not replaced."}


def ships() -> dict:
    with SHIPS.open() as f:
        last = list(csv.DictReader(f))[-1]
    winner = last["clear_winner"]
    signal = "Alert" if winner == "Asia" else "Calm"
    text = ("Europe and Asia pay about the same" if winner == "close"
            else f"{winner} clearly pays more")
    return {"step": "Ships", "signal": signal, "text": text,
            "detail": f"Prices for {month_name(last['month'])}."}


def gas_price() -> dict:
    history = oil_history()
    now, before = history[-1], [r["gas"] for r in history[-13:-1]]
    above = 100 * (now["gas"] / statistics.mean(before) - 1)
    signal = "Alert" if above > PRICE_ALERT else "Watch" if above > PRICE_WATCH else "Calm"
    side = "above" if above >= 0 else "below"
    # Show the same rounded price as the oil row when both are for the same month.
    o = oil_switch()
    shown = o["gas"] if o["month"] == month_name(now["month"]) else round(now["gas"])
    return {"step": "Gas price", "signal": signal,
            # The outlook comes from traders' prices on 10 December, not from the rule.
            "text": "Probably cheaper next summer, but it could jump",
            "detail": f"{month_name(now['month'])}: €{shown} per MWh, "
                      f"{abs(above):.0f}% {side} the 12 months before."}


def oil() -> dict:
    o = oil_switch()
    fuel, heating = o["gas"] > o["fuel_oil"], o["gas"] > o["heating_oil"]
    signal = "Alert" if fuel and heating else "Watch" if fuel or heating else "Calm"
    text = ("Both oils are cheaper than gas" if fuel and heating
            else "Heavy fuel oil is cheaper than gas, heating oil isn't" if fuel
            else "Heating oil is cheaper than gas, heavy fuel oil isn't" if heating
            else "Gas is cheaper than both oils")
    return {"step": "Oil", "signal": signal, "text": text,
            "detail": f"{o['month']}: gas €{o['gas']}. Heavy fuel oil is cheaper above "
                      f"€{o['fuel_oil']}, heating oil above €{o['heating_oil']}."}


def refineries() -> dict:
    """The latest quarter of 2026 we have a company figure for."""
    quarter = len(LEFT_2026_USD_PER_BARREL)
    with OIL_HISTORY.open() as f:
        prices = {r["month"]: float(r["gas_usd_mmbtu"]) for r in csv.DictReader(f)}
    months = [f"2026-{3 * quarter - k:02d}" for k in (2, 1, 0)]
    gas = GAS_MMBTU_PER_BARREL * statistics.mean(prices[m] for m in months)
    share = 100 * gas / (gas + LEFT_2026_USD_PER_BARREL[-1])
    signal = ("Alert" if share > REFINERY_ALERT else
              "Watch" if share >= REFINERY_WATCH else "Calm")
    text = {"Calm": "Earning well, so they hardly feel the gas bill",
            "Watch": "Feeling the gas bill",
            "Alert": "The gas bill takes most of what they make"}[signal]
    names = {1: "January to March", 2: "April to June", 3: "July to September"}
    return {"step": "Refineries", "signal": signal, "text": text,
            "detail": f"{names[quarter]} 2026: gas took about {share:.0f}% of the money "
                      "made on each barrel."}


def signals(storage_pct: float, storage_lost_pct: float, made_on: str) -> list:
    return [gas_left(storage_pct, storage_lost_pct, made_on), ships(), gas_price(), oil(),
            refineries()]
