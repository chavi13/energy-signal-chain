"""
Draw the two-part chart for step 2 of the web page (do ships go where they earn
more?) and put it into web/template.html.

    python scripts/draw_ships_chart.py

Reads data/ships_monthly.csv: for each month, how much more a US shipload earned
in Asia than in Europe (negative means Europe), and the share of US ship exports
that went to each.
"""

import csv
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "ships_monthly.csv"
TEMPLATE = ROOT / "web" / "template.html"
START, END = "<!-- ships chart -->", "<!-- end ships chart -->"
COLOURS = {"Asia": "var(--s2)", "Europe": "var(--s1)", "close": "var(--muted)"}
LEFT, RIGHT = 52, 645


def text(x, y, words, anchor="start"):
    return f'<text x="{x:.0f}" y="{y:.0f}" text-anchor="{anchor}" font-size="12" fill="var(--muted)">{words}</text>'


def line(y):
    return f'<line x1="{LEFT}" x2="{RIGHT}" y1="{y:.1f}" y2="{y:.1f}" stroke="var(--line)"/>'


def chart(rows):
    step = (RIGHT - LEFT) / len(rows)

    def x(i):
        return LEFT + i * step

    def gap_y(v):       # top part: -8 to +12 million dollars
        return 30 + (12 - v) * 150 / 20

    def share_y(v):     # bottom part: 0 to 100 percent
        return 380 - v * 150 / 100

    parts = [text(LEFT, 14, "Who paid more, $ million a ship (up = Asia)")]
    for v in (-5, 0, 5, 10):
        parts += [line(gap_y(v)), text(LEFT - 6, gap_y(v) + 4, v, "end")]
    for i, r in enumerate(rows):
        v = float(r["asia_minus_europe_musd_per_ship"])
        top, bottom = gap_y(max(v, 0)), gap_y(min(v, 0))
        parts.append(f'<rect x="{x(i) + 1:.1f}" y="{top:.1f}" width="{step - 2:.1f}" '
                     f'height="{max(bottom - top, 1):.1f}" fill="{COLOURS[r["clear_winner"]]}"/>')
    parts.append(text(LEFT, 214, "Where US gas went by ship, %"))
    for v in (0, 50, 100):
        parts += [line(share_y(v)), text(LEFT - 6, share_y(v) + 4, v, "end")]
    for column, colour in (("share_to_europe_pct", COLOURS["Europe"]), ("share_to_asia_pct", COLOURS["Asia"])):
        points = " ".join(f"{x(i) + step / 2:.1f},{share_y(float(r[column])):.1f}"
                          for i, r in enumerate(rows) if r[column])
        parts.append(f'<polyline points="{points}" fill="none" stroke="{colour}" stroke-width="2.5"/>')
    parts += [text(x(i), 398, r["month"][:4]) for i, r in enumerate(rows) if r["month"].endswith("-01")]
    return ('<svg viewBox="0 0 660 404" role="img" aria-label="Month by month from April 2023: whether Europe or '
            'Asia paid more for a shipload of US gas, and where US gas went">' + "".join(parts) + "</svg>")


def fill(html, name, words):
    before, rest = html.split(f"<!--{name}-->")
    return f"{before}<!--{name}-->{words}<!--/{name}-->{rest.split(f'<!--/{name}-->')[1]}"


def main():
    with DATA.open() as f:
        rows = list(csv.DictReader(f))
    before, rest = TEMPLATE.read_text().split(START)
    after = rest.split(END)[1]
    html = f"{before}{START}\n  {chart(rows)}\n  {END}{after}"
    clear = sum(r["clear_winner"] != "close" for r in rows)
    html = fill(html, "clear", f"{clear} of the {len(rows)}")
    last = max(r["month"] for r in rows if r["share_to_europe_pct"])
    html = fill(html, "shipsto", f"{date.fromisoformat(last + '-01'):%B %Y}")
    TEMPLATE.write_text(html)
    print(f"Drew {len(rows)} months into {TEMPLATE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
