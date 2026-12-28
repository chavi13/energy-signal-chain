"""
Draw this year's EU gas storage against the previous five years.

Run from the project folder, with the venv active:
    python scripts/plot_storage.py

Reads the table eu_storage_vs_history (built by build_m1.py) and saves
the picture to charts/eu_storage_season.png.
"""

from pathlib import Path

import duckdb
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

# Where things live, worked out from this file's own location.
REPO_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = REPO_ROOT / "data" / "energy.duckdb"
CHART_PATH = REPO_ROOT / "charts" / "eu_storage_season.png"

# ---- 1. Get the numbers -----------------------------------------------
# All days of the latest year in the data. read_only means we cannot
# change the database by accident.
with duckdb.connect(str(DB_PATH), read_only=True) as con:
    rows = con.sql(
        """
        SELECT date, full_pct, min_5y_pct, avg_5y_pct, max_5y_pct
        FROM eu_storage_vs_history
        WHERE year(date) = (SELECT year(max(date)) FROM eu_storage_vs_history)
        ORDER BY date
        """
    ).fetchall()

# Turn the table rows into one list per column.
dates, this_year, low, average, high = zip(*rows)

year = dates[-1].year
latest_date = f"{dates[-1].day} {dates[-1]:%B %Y}"
gap = this_year[-1] - average[-1]  # percentage points vs the 5-year average
direction = "above" if gap >= 0 else "below"

# ---- 2. Draw ----------------------------------------------------------
fig, ax = plt.subplots(figsize=(11, 6))

# Grey band: between the lowest and highest of the past five years.
ax.fill_between(dates, low, high, color="#e4e3df", label=f"Range {year - 5} to {year - 1} (lowest to highest)")
# Dashed line: their average.
ax.plot(dates, average, color="#6f6e69", linewidth=1.5, linestyle="--", label="5-year average")
# Blue line: this year.
ax.plot(dates, this_year, color="#2a78d6", linewidth=2.5, label=str(year))

# Write today's numbers next to the ends of the lines.
for value, text, colour in [
    (this_year[-1], f"{year}: {this_year[-1]:.0f}%", "#0b0b0b"),
    (average[-1], f"Average: {average[-1]:.0f}%", "#52514e"),
    (low[-1], f"Lowest: {low[-1]:.0f}%", "#52514e"),
]:
    ax.annotate(text, (dates[-1], value), xytext=(8, 0), textcoords="offset points",
                va="center", fontsize=10, color=colour)
ax.plot(dates[-1], this_year[-1], "o", color="#2a78d6", markersize=8)

# ---- 3. Labels and tidying --------------------------------------------
# Headline, with a smaller line under it saying what is measured.
ax.set_title(f"EU gas storage is {abs(gap):.0f} points {direction} its 5-year average",
             loc="left", fontsize=15, fontweight="bold", pad=30)
ax.text(0, 1.025, f"How full storage is (% of capacity), up to {latest_date}",
        transform=ax.transAxes, fontsize=11, color="#52514e")
ax.set_ylim(0, 100)
ax.yaxis.set_major_formatter(lambda value, _: f"{value:.0f}%")
ax.xaxis.set_major_locator(mdates.MonthLocator())
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
ax.grid(axis="y", color="#ecebe7", linewidth=0.8)
ax.set_axisbelow(True)
ax.spines[["top", "right"]].set_visible(False)
ax.legend(loc="lower right", frameon=False)
fig.text(0.02, 0.015, "Source: Gas Infrastructure Europe (GIE), AGSI+", fontsize=9, color="#52514e")
fig.tight_layout(rect=(0, 0.03, 1, 1))

# ---- 4. Save ----------------------------------------------------------
CHART_PATH.parent.mkdir(exist_ok=True)
fig.savefig(CHART_PATH, dpi=160)
print(f"{latest_date}: {this_year[-1]:.1f}% full, average {average[-1]:.1f}%, lowest {low[-1]:.1f}%")
print(f"Saved {CHART_PATH.relative_to(REPO_ROOT)}")
