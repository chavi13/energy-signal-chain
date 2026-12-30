"""
Add a weekly note to the page, with every number taken from the page's own data.

    python scripts/add_note.py facts page.html
    python scripts/add_note.py add page.html draft.html 2027-01-04

"facts" lists the figures a note may use, from a built page. A draft names them
in curly brackets, for example "about {storage_main}% full", and "add" fills
them in. A number typed into a draft by hand is refused, so a note cannot drift
from the page. Dates such as "31 March 2027" are allowed.
"""

import csv
import datetime as dt
import json
import re
import sys

from load_storage import REPO_ROOT

NOTES = REPO_ROOT / "story" / "notes.json"
SHIPS = REPO_ROOT / "data" / "ships_monthly.csv"
MONTHS = ("January February March April May June July August September October "
          "November December").split()


def day(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def month(text: str) -> str:
    return f"{MONTHS[int(text[5:7]) - 1]} {text[:4]}"


def page_data(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        line = next(line for line in f if line.startswith("const D = "))
    return json.loads(line[len("const D = "):].rstrip().rstrip(";"))


def facts(data: dict) -> dict:
    """Name -> the text a note may show."""
    main, lost = data["today"]["replaced"], data["today"]["lost"]
    out = {
        "made_on": day(data["made_on"]),
        "storage_main": f"{main['middle']:.0f}",
        "storage_lost": f"{lost['middle']:.0f}",
        "replays_below": str(main["low"]),
        "replays": str(main["runs"]),
        "low_line": str(data["low_line"]),
        "storage_reading_date": day(data["storage_data_to"]),
        "flows_to": day(data["flows_to"]),
        "storage_now": f"{data['level_now']:.0f}",
        "storage_now_date": day(data["measured_to"]),
        "gas_month": data["oil"]["month"],
        "gas_eur": str(data["oil"]["gas"]),
        "fuel_oil_line_eur": str(data["oil"]["fuel_oil"]),
        "heating_oil_line_eur": str(data["oil"]["heating_oil"]),
    }
    if data["published"]:
        last = data["published"][-1]
        out["published_pct"] = str(last["published"])
        out["published_date"] = day(last["date"])
        out["published_source"] = last["source"]
    for s in data["signals"]:
        key = s["step"].lower().replace(" ", "_")
        out[f"{key}_signal"] = s["signal"]
        out[f"{key}_text"] = s["text"]
        out[f"{key}_detail"] = s["detail"]
    with SHIPS.open() as f:
        shares = [r for r in csv.DictReader(f) if r["share_to_europe_pct"]]
    out["ship_share_month"] = month(shares[-1]["month"])
    out["ship_share_europe"] = f"{float(shares[-1]['share_to_europe_pct']):.0f}"
    out["ship_share_asia"] = f"{float(shares[-1]['share_to_asia_pct']):.0f}"
    return out


def fill(draft: str, known: dict) -> str:
    """Put the figures into a draft. Refuses unknown names and hand-typed numbers."""
    typed = re.sub(r"<[^>]*>|\{\w+\}", " ", draft)
    typed = re.sub(rf"\b\d{{1,2}} ({'|'.join(MONTHS)})( 20\d\d)?\b|\b20\d\d\b", " ", typed)
    numbers = re.findall(r"\d+(?:\.\d+)?", typed)
    if numbers:
        raise SystemExit(f"Typed numbers are not allowed, use a name from 'facts': {numbers}")
    missing = sorted(set(re.findall(r"\{(\w+)\}", draft)) - set(known))
    if missing:
        raise SystemExit(f"Unknown names: {missing}")
    return re.sub(r"\{(\w+)\}", lambda m: known[m.group(1)], draft)


def main() -> None:
    command, page = sys.argv[1], sys.argv[2]
    known = facts(page_data(page))
    if command == "facts":
        print("\n".join(f"{name} = {value}" for name, value in known.items()))
        return
    draft_path, date = sys.argv[3], dt.date.fromisoformat(sys.argv[4]).isoformat()
    with open(draft_path, encoding="utf-8") as f:
        html = fill(f.read().strip(), known)
    notes = json.loads(NOTES.read_text(encoding="utf-8"))
    if any(n["date"] == date for n in notes):
        raise SystemExit(f"There is already a note dated {date}.")
    notes = sorted(notes + [{"date": date, "html": html}], key=lambda n: n["date"], reverse=True)
    NOTES.write_text(json.dumps(notes, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Added the note dated {date}:\n{html}")


if __name__ == "__main__":
    main()
