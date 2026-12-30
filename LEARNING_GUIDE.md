# M1 learning guide: the EU gas balance, storage side

This guide walks through everything in M1. Read it next to the code.
The goal is that you can explain every file and every query back in your own words.

**Contents**

1. [What M1 builds and why](#1-what-m1-builds-and-why)
2. [How to run and review it](#2-how-to-run-and-review-it)
3. [File map](#3-file-map)
4. [The loader, line by line](#4-the-loader-line-by-line)
5. [The three SQL queries, with real rows](#5-the-three-sql-queries-with-real-rows)
6. [The build script and its checks](#6-the-build-script-and-its-checks)
7. [What the data says, and the gap explained](#7-what-the-data-says-and-the-gap-explained)
8. [Supply and demand](#8-supply-and-demand-the-other-half-of-the-balance)
9. [Change-it-yourself exercises](#9-change-it-yourself-exercises)
10. [Quiz](#10-quiz)

---

## 1. What M1 builds and why

The European gas balance is one equation:

> **supply − demand = storage change**

Gas that arrives and isn't burned goes into storage. Gas that is burned and didn't arrive
comes out of storage. So storage is where every imbalance in Europe ends up, and that is why
storage levels move TTF.

M1's job is to rebuild that equation day by day. This PR builds the side we can measure
with the data we have today, **storage change**, and checks it two independent ways.
It also answers the first question any trader asks about storage: *is it high or low for the
time of year?*

Data: AGSI+ (from Gas Infrastructure Europe), EU total, one row per gas day,
1 Jan 2021 to 11 Dec 2026.

## 2. How to run and review it

In the VS Code terminal, from `~/code/energy-signal-chain` (everything is on the `main` branch):

```bash
source .venv/bin/activate
python scripts/download_entsog.py
python scripts/build_m1.py
```

- `source .venv/bin/activate` turns on the project's Python, with DuckDB installed.
- `python scripts/download_entsog.py` fetches the gas flow files (only the recent ones after the first time).
- `python scripts/build_m1.py` rebuilds the database from the downloaded files.

You should see the storage rows and gas flow rows loaded, five SQL files run, eight checks
marked `PASS`, then a few small tables. If anything says `FAIL` or shows an error, copy the
last ~10 lines to me.

## 3. File map

The flow is: **CSV → load → SQL transforms → checks → tables you can query.**

| File | Job | Reads | Writes |
|---|---|---|---|
| `data/raw/StorageData_GIE_...csv` | The raw AGSI+ download. Never edited by hand. | | |
| `scripts/load_storage.py` | Turns the CSV into a clean table | the CSV | `eu_storage` |
| `sql/01_storage_balance.sql` | Daily balance and the data-quality gap | `eu_storage` | `eu_storage_balance` |
| `sql/02_storage_vs_history.sql` | Today vs the same day in past 5 years | `eu_storage` | `eu_storage_vs_history` |
| `sql/03_monthly_balance.sql` | Daily balance rolled up to months | `eu_storage_balance` | `eu_storage_monthly` |
| `scripts/build_m1.py` | Runs everything above in order, then checks | all | all |
| `scripts/show.py` | Prints any query's result, read-only | any table | nothing |

**Why SQL lives in its own `.sql` files:** Evidence.dev, which builds the website later,
runs SQL files. Keeping the logic in SQL now means the same queries feed the site with no rewrite.

**Why the files are numbered:** `03` reads the table that `01` makes, so `01` has to run
first. `build_m1.py` runs them in name order, and the numbers set that order.

`practice/hello_duckdb.py`, `practice/peek_storage.py` and `practice/explore_storage.py` are your
early practice files. The build doesn't use them.

## 4. The loader, line by line

Open `scripts/load_storage.py`. It has four functions. A function is a named block of code
you can run by calling its name.

**`REPO_ROOT = Path(__file__).resolve().parent.parent`**
`__file__` is this script's own location. `.parent` goes up one folder (to `scripts/`),
the second `.parent` goes up again (to the project folder). Building paths from here means
the script finds `data/` even if you run it from another folder.

**`latest_storage_csv()`**
Lists every file in `data/raw/` whose name matches `StorageData_GIE_*.csv` (the `*` means
"anything here"), sorts them, and takes the last. Because AGSI+ puts the end date in the file
name, the last one alphabetically is the newest. When you download a fresh file, you just save
it next to the old one and rerun. No code change.

**`read_storage_csv(con, csv_path)`**
One SQL query that does three things:

```sql
SELECT "Gas in storage (TWh)"::DOUBLE AS storage_twh, ...
FROM read_csv('...csv', delim = ';', header = true)
```

- `read_csv(..., delim = ';')`: AGSI+ separates columns with semicolons, not commas.
- `"Gas in storage (TWh)"`: double quotes are needed because the CSV header has spaces and brackets.
- `::DOUBLE` / `::DATE`: "treat this as a number / a date". Without it, sorting dates or
  doing maths could go wrong.
- `AS storage_twh`: gives the column a short name we use everywhere after.

We keep 8 of the 13 CSV columns. `Status` is kept because AGSI+ marks each day as `C`
(confirmed) or `E` (estimated), and estimated days can be revised later.

**`read_storage_api(con)`**
An empty slot for when the GIE API key arrives. It must return the same 8 columns in the same
units. Then `build_m1.py` changes from `source="csv"` to `source="api"` and nothing else moves.

**`load_storage(con, source)`**
Picks the reader, then:

```python
con.sql("DROP TABLE IF EXISTS eu_storage")
rows.order("date").to_table("eu_storage")
```

Delete the old table, then save the new rows sorted by date. Deleting first means running
the build twice gives the same table, not double the rows. (This property has a name:
*idempotent*. Daily automated jobs need it.)

**`if __name__ == "__main__":`**
This block runs only when you run the file directly (`python scripts/load_storage.py`).
When `build_m1.py` imports the file, it is skipped, so it doesn't load twice.

## 5. The three SQL queries, with real rows

### 5.1 `01_storage_balance.sql`: the daily balance

**In plain words:** for each day, work out storage change two ways and see how far apart they are.

- **Way 1, net flow** = injection − withdrawal. What operators metered going in and out.
- **Way 2, reported change** = today's stock − yesterday's stock.

If the data is consistent, the two match. The difference is the **gap**.

The key new SQL tool is **`LAG`**:

```sql
LAG(storage_twh) OVER (ORDER BY date) AS prev_storage_twh
```

`OVER (ORDER BY date)` lines the rows up by date. `LAG(x)` then reads `x` from the row
just before. So each day gets yesterday's stock next to it. The first day (1 Jan 2021) has no
row before it, so it gets `NULL` (empty).

`WITH with_previous_day AS (...)` is a named step: it builds a temporary result we can then
select from, so the query reads top to bottom in two stages.

**Worked example, real rows:**

| date | opening stock (TWh) | closing stock (TWh) | injection (GWh/d) | withdrawal (GWh/d) |
|---|---|---|---|---|
| 2026-12-10 | 666.3829 | 661.6738 | 646.05 | 5,113.7 |
| 2026-12-11 | 661.6738 | 657.2360 | 397.91 | 4,904.3 |

For 11 Dec 2026:

- net flow = 397.91 − 4,904.3 = **−4,506.4 GWh**
- reported change = (657.236 − 661.6738) × 1,000 = **−4,437.8 GWh** (× 1,000 turns TWh into GWh)
- gap = −4,437.8 − (−4,506.4) = **+68.6 GWh**, about 1.5% of the day's flow

The stock fell a little less than the metered flows say. Small gaps like this are normal.

**Which day does the stock belong to?** The CSV column is called "Gas Day Start", which
suggests the stock is measured at the *start* of the day. I tested both readings across all
2,170 days. Matching day D's flows to (stock on D − stock on D−1) gives an average gap of
0.13 TWh. Matching them to (stock on D+1 − stock on D) gives 0.65 TWh, five times worse.
So in this file the stock is reported *after* that day's flows, and the query uses that.
Always test an assumption like this against the data instead of trusting the column name.

The query also adds:

- `gas_year`: the industry year runs 1 Oct to 30 Sep, so 11 Dec 2026 is in **2026/27**.
- `season`: `winter` (Oct to Mar, withdrawal season) or `summer` (Apr to Sep, injection season).
- `capacity_change_twh`: how much declared storage capacity moved since yesterday. Used in section 7.

### 5.2 `02_storage_vs_history.sql`: high or low for the time of year?

**In plain words:** for every day, find the same calendar day in each of the 5 previous
years and take the lowest, average and highest fill level. That band is the "5-year range"
every storage chart shows.

The new SQL tool is a **self-join**: the table `eu_storage` is joined to itself. One copy is
called `cur` (the day we're looking at), the other `past` (older days). The join condition
picks the matching past rows:

```sql
ON  month(past.date) = month(cur.date)
AND day(past.date)   = day(cur.date)
AND year(past.date) BETWEEN year(cur.date) - 5 AND year(cur.date) - 1
```

Same month, same day, and a year from 5 years back up to last year. Then
`GROUP BY cur.date` squeezes those (up to 5) past rows into one row with `min`, `avg`, `max`.

`LEFT JOIN` (not plain `JOIN`) keeps a current day even when no past rows exist. Without it,
all of 2021 would vanish, because the data starts in 2021.

**Worked example, real rows, 11 December:**

| year | full % on 11 Dec |
|---|---|
| 2021 | 61.55 |
| 2022 | 88.06 |
| 2023 | 90.29 |
| 2024 | 80.16 |
| 2025 | 70.84 |
| **2026** | **58.04** |

For 11 Dec 2026, the past rows are 2021 to 2025: min **61.55**, max **90.29**,
average **78.18**. So 2026 sits **20.1 points below average and below the bottom of the
5-year range**. That is the tightness signal M2 will put odds on.

`years_in_range` is there to be honest: for 11 Dec 2025 only 4 past years exist (2021 to 2024),
so its "5-year" range is really a 4-year one.

### 5.3 `03_monthly_balance.sql`: the balance by month

**In plain words:** add up each month's daily flows, and note the stock at the start and end
of the month.

- `date_trunc('month', date)` turns every date into the 1st of its month, so all November
  days get the same label and `GROUP BY` puts them together.
- `sum(injection_gwh) / 1000`: daily GWh added over the month gives GWh, ÷ 1,000 gives TWh.
- `arg_min(opening_storage_twh, date)`: "the opening stock on the earliest date of the month".
  `arg_max(storage_twh, date)`: "the stock on the latest date".

**Worked example, November 2026 (30 days):**

| injection | withdrawal | net flow | opening stock | closing stock | total gap |
|---|---|---|---|---|---|
| 11.7 TWh | 127.9 TWh | −116.2 TWh | 845.3 TWh | 730.6 TWh | +1.5 TWh |

The bookkeeping closes exactly: 845.3 − 116.2 + 1.5 = 730.6. Fill fell from 74.6% at the end
of October to 64.5% at the end of November.

## 6. The build script and its checks

`scripts/build_m1.py` is the one command. Its `main()` function reads top to bottom:
load, run SQL files, check, print a summary.

**The checks** are a list of questions whose right answer is "0 bad rows":

| Check | The SQL idea |
|---|---|
| every date appears once | rows − distinct dates should be 0 |
| no gaps in the calendar | days from first to last date − rows should be 0 |
| fill between 0% and 100% | count rows outside that |
| no empty stock or flows | count rows with `NULL` |
| stock never above capacity | count rows where stock > capacity |

If any check fails, the script stops and returns exit code 1. Later, GitHub Actions will read
that code and mark the daily refresh as failed, so bad data never reaches the website silently.

**The summary** prints the latest day against its 5-year range, and how well flows explain
stock changes (median gap, median flow and their correlation). A quick look tells you if a new
download looks sane.

## 7. What the data says, and the gap explained

**The gap is small.** Across 2,170 days, the median gap is 29 GWh/d against a median daily
flow of about 3,000 GWh/d, and the correlation between net flow and reported change is 0.995.
AGSI+ is internally consistent.

**Where the big gaps are, and why.** The largest gaps cluster on **31 March and 1 April**
every year: for example 31 Mar 2024 (−6,447 GWh) and 1 Apr 2024 (+2,843 GWh). 1 April is the
start of the storage year, when operators re-declare capacity and sites can enter or leave the
dataset. On those days declared capacity also jumps (−9.2 TWh on 1 Apr 2024), which moves the
stock total without any gas moving. Other big gaps come in pairs that cancel out, such as
8 Jul 2025 (+3,748) and 9 Jul 2025 (−4,170): a reporting slip on one day fixed the next.
The rest is rounding, estimated days (`status = 'E'`) not yet confirmed, and operators
reporting flows and stock from different meters.

These are the likely causes, not proven ones: the EU total can't show which site caused a gap.
You could confirm them with country- or site-level AGSI+ data once the API key arrives.

**Why storage is low this winter.** Net withdrawals from 1 Oct to 11 Dec:

| gas year | net flow 1 Oct to 11 Dec (TWh) | full % on 1 Oct |
|---|---|---|
| 2021/22 | −151.8 | 74.9 |
| 2022/23 | +0.8 | 89.1 |
| 2023/24 | −57.0 | 95.9 |
| 2024/25 | −161.3 | 94.3 |
| 2025/26 | −132.0 | 82.6 |
| 2026/27 | −156.8 | 72.0 |

This winter's draw is heavy but similar to 2021/22 and 2024/25. The bigger difference is the
starting point: 72% on 1 October, the lowest of the six years. Storage is low mainly because
the summer refill fell short, not because this winter is burning unusually fast. That is the
kind of point the weekly note will make.

## 8. Supply and demand (the other half of the balance)

**The idea:** supply − demand = storage change. Sections 4 to 7 covered storage.
This part adds where gas came from and how much was used.

**New files**

| File | What it is for | Main parts |
|---|---|---|
| `scripts/download_entsog.py` | Fetches daily gas flows from ENTSOG's API (a web address a program can ask for data). No key needed. | `pick_points` chooses the border points and LNG terminals. `quarter_rows` downloads 3 months. `main` saves one file per quarter and skips old ones it already has. |
| `scripts/load_entsog.py` | Puts those files into the database as `entsog_flows`. | One function, `load_entsog`. |
| `sql/04_supply_demand.sql` | Turns the raw flows into one row per day: `eu_gas_balance`. | A list of duplicate lines to ignore, then the sums. |
| `sql/05_yearly_balance.sql` | Adds the days up into years: `eu_gas_yearly`. | One `GROUP BY year`. |

**Real numbers (TWh; 1 TWh = 1,000 GWh)**

| 2025 | TWh |
|---|---|
| LNG (gas shipped in as liquid) | 1,482 |
| + Norway pipelines | 962 |
| + other pipelines, imports minus exports | 651 |
| + gas produced in the EU | 306 |
| = supply | 3,402 |
| − storage change (more came out than went in: −93) | +93 |
| = implied demand (worked out) | 3,495 |
| demand ENTSOG actually measured | 2,746 (79% of it) |

**How good is it?**

Implied demand compared with published EU gas use (billion cubic metres turned into
TWh at about 10.6 TWh each, so treat the last column as approximate):

| Year | Ours, TWh | Published, about | Difference |
|---|---|---|---|
| 2021 | 4,309 | 413 bcm = 4,360 | 1% low |
| 2022 | 3,655 | 356 bcm = 3,760 | 3% low |
| 2023 | 3,426 | 331 bcm = 3,490 | 2% low |
| 2024 | 3,449 | 332 bcm = 3,500 | 1% low |
| 2025 | 3,495 | 340 bcm = 3,590 | 3% low |

Published figures: J. Fleck, *The Fall in Europe's Gas Demand since 2022* (working paper,
2026), <https://jofleck.com/files/wps/EU_gas_demand_decline_Fleck_Nov2026.pdf>.

**What is missing or estimated**

- **Demand is worked out, not measured.** ENTSOG's own demand figures cover only about
  70 to 80%: for example, Germany's local-network gas is not there. So supply minus
  *measured* demand does not match storage at all.
- **Because demand is worked out, it cannot test supply.** The independent tests are the
  published figures above and the two storage sources.
- **Storage, ENTSOG against AGSI+:** they move together closely (correlation 0.98), with a
  typical daily difference of 190 GWh. Over a year they differ by up to about 70 TWh.
- **Duplicates were removed by judgement.** Some gas is reported by two operators. The
  lines ignored, and why, are listed at the top of `sql/04_supply_demand.sql`.
- **LNG** here is gas leaving the terminals into the pipes, not ships arriving.
- **Recent days are provisional**, and operators revise them.
- **Weather** is covered in the next section.

### The main weakness: "used" is calculated, not measured

We work out **used = arrived + taken out of storage**. So if the arrival figure is 50 too
high, "used" also comes out 50 too high, and nothing in our data would warn us.
The only warning would come from outside, by comparing with published EU gas use.

**Rule for the website:** label "used" as **calculated**, next to the number or chart, and
never present it as measured.

**Data source:** ENTSOG Transparency Platform, <https://transparency.entsog.eu>.

## 8b. Weather and gas use

Cold days mean more heating, so more gas. **HDD** (heating degree days) measures the cold: if a day averages 15°C or less, HDD = 18 − temperature, otherwise 0.

**New files:** `scripts/download_weather.py` fetches temperatures for 11 cities; `scripts/load_weather.py` puts them in the database; `sql/06_weather_demand.sql` makes one European cold number per day; `scripts/fit_weather.py` finds the rule.

**The rule** (GWh per day): used = 6,150 + 568 × HDD, plus another 313 for every HDD above 15 (colder than 3°C), minus 1,549 on Saturdays and Sundays. So one degree colder adds about 568 GWh a day, and about 880 once it is below 3°C. Example: a weekday at 0°C (HDD 18) gives about 17,300 GWh.

**Why the extra:** the simpler rule guessed about 18,100 GWh for weekdays at -2.5°C, while Europe really used about 20,100. The new rule guesses 19,500. Only a few days have been that cold, so the size of the extra is uncertain.

**How good:** learned on 2023-2025 and tested on 2026, it explains 94% of the day-to-day swings, and a typical week is off by about 6%.

**Limits:** it uses the temperature that actually happened, not a forecast; city weights are rough estimates; "used" is itself calculated; it ignores wind, gas prices and holidays; 2026 is only one test year.

## 8c. An outside check: Eurostat

Our "used" is calculated, so a wrong arrival figure would slip through. **Eurostat** (the EU's
statistics office) publishes monthly gas consumption from national statistics, about two
months behind. That is a second opinion that does not depend on our pipeline data.

**New files:** `scripts/download_eurostat.py` fetches the monthly figures; `scripts/load_eurostat.py`
puts them in the database; `sql/07_eurostat_check.sql` compares each whole month.

**What it shows:** we are usually about **3% lower** than Eurostat. Example, October 2026:
ours 252 TWh, Eurostat 262 TWh, so 3.7% lower.

**The warning rule:** because a 3% gap is normal for us, warning on "more than 3% apart" would
fire in 42 of 70 months. So it fires when the gap is more than 3 points away from its usual
level (the middle of the previous 12 months), or more than 6% from Eurostat in any case.
That is 6 months of 70, including June, July and August 2026.

**Not known yet:** why we are lower. Likely (not proven): some gas never passes the points we
count, such as some local production and biogas. Also not explained: the three 2026 warnings.
Eurostat revises recent months, so they may change.

**For the website:** show the gap next to "used", and the warning when it fires.

## 8d. Norway on its own line

Norway is the EU's biggest pipeline supplier, and a fault at one of its gas plants can remove a
lot of supply at once. So the winter engine needs it separately.

**What changed:** `sql/04_supply_demand.sql` has a short list, `entsog_norway`, of the points where
Norwegian pipes land (France, Belgium, the Netherlands, Germany, Denmark).

- `point IN (SELECT point FROM entsog_norway)` means "keep rows whose point is on the list". That sum is Norway.
- `point NOT IN (...)` means "everything else". That sum is other pipelines.
- The two add up to the old single pipeline number, so supply and demand did not change.

**Check:** our 2025 total is 962 TWh, about 90 billion cubic metres. The European Commission says
86 ([EU-Norway page](https://energy.ec.europa.eu/topics/international-cooperation/key-partner-countries-and-regions/norway_en)).
**Known blur:** the Danish entry also carries some Danish gas, so our Norway line is slightly high.

## 8e. M2 stage 1: weather luck

**Question:** where will storage be on 31 March? Each day uses the best temperature we have: the
real one if the day has happened, the forecast for about the next 10 days, and after that the same
date in a past winter, run once for each of 30 winters. (c's idea: why pretend when we can get the
weather?) The result figures below were made before this change.

**The four stages:** 1 weather luck (this one). 2 add LNG and Norway luck, which gives odds.
3 test on past winters and keep a public scorecard. 4 what-if sliders.

**How one run works**, in `scripts/simulate_winter.py`:

| Code | In plain words |
|---|---|
| `start, storage_now, capacity = ...` | Begin at the newest day in the data: its date, the gas in store, and the tank size. |
| `supply = avg(supply_gwh)` over 60 days | Assume gas keeps arriving as it has lately. |
| `for winter in winters:` | Repeat everything below once per past winter. |
| `while day < end:` | Walk forward one day at a time to 31 March. |
| `used = base + per_degree * weather[...]` | The M1 weather rule: colder day, more gas. |
| `if day.weekday() >= 5:` | Weekends use less. |
| `storage += (supply - used) / 1000` | The balance: what arrives minus what is used changes the store. |
| `min(max(storage, 0), capacity)` | Storage cannot go below empty or above full. |

**Result (from 11 Dec 2026):** harshest winter 0%, middle 14%, kindest 27%.

**Do not quote these as a forecast yet:**

- Supply is frozen. In a real cold snap prices jump, more LNG comes and factories use less. So 0% is not realistic.
- Older winters are colder than today's, which pulls the results down.
- Run the same way from 11 Dec in the last four winters, with the weather known, it ended 2 to 10 points
  **higher** than what really happened. So it also has an error in the other direction. Stage 3 deals with this.

**Try it (predict first).** Under the line `supply = con.sql(...)...` add `supply = supply * 0.95`
(5% less gas arriving). Guess how many points the middle winter falls, then run
`python scripts/simulate_winter.py`. Answer: about 5 points (14% to 9%). Delete the line afterwards.

## 8f. Shipments and Norway, and testing the method

**120 replays.** Each of 30 past winters' weather is paired with how shipments (LNG) and Norway's
gas rose and fell in each of 4 past winters (2022/23 to 2025/26). Days that have happened use the
real figures. Code: `scripts/simulate_winter.py`.

**Testing.** `scripts/backtest.py` stands on 11 December in five past winters, hides what came
after, and compares the replay with what really happened. It also splits the miss into: gas
arriving, the weather rule's gas use, and changes in storage records.

This replaces the "14% middle" result in 8e, which used weather only.

**Later changes, same day (c chose them):**

- **The other supplies vary too.** Pipelines from places other than Norway, plus Europe's own gas, fell after 11 December in all four winters. They now rise and fall like shipments do. The Ukraine border is left out of that, because Russian gas through Ukraine ended in January 2025 and cannot end again.
- **Low means below 11% full**, about the share held back for emergencies (ENTSOG).
- **The words for chance** are the UN climate panel's (IPCC), applied to the share of replays.
- **Russian gas ban.** From 1 January 2027 the EU stops buying Russian gas by ship, about 15% of shipments (ACER). We show two cases, all replaced and none replaced.
- **Weather slider:** colder or milder, only for days after the forecast.

## 9. Change-it-yourself exercises

Do each in your project folder, rerun `python scripts/build_m1.py`, and check with `scripts/show.py`.
Predict the result before you run.

**Exercise 1: change the range from 5 years to 3.**
In `sql/02_storage_vs_history.sql`, find the line that picks which past years to use and
change it so only the last 3 years count. Before you run: using the 11 December table in 5.2,
which three years now set the range for 2026, and does 58.04% still fall below the minimum?
Then check:
`python scripts/show.py "SELECT * FROM eu_storage_vs_history WHERE date = '2026-12-11'"`.
Change it back to 5 when done (or leave it, if you'd rather argue for 3 in a review comment).

**Exercise 2: add a sixth check.**
Injection and withdrawal should never be negative. Add one entry to `CHECKS` in
`scripts/build_m1.py` that counts rows where either is below zero. Copy the shape of an
existing entry: a short name in quotes, then the query. Rerun and confirm six `PASS` lines.
Then break it on purpose: change `< 0` to `< 100`, rerun, and watch it fail. What does the
`FAIL` line tell you?

**Exercise 3: write your own query.**
Write a new file `sql/04_winter_to_date.sql` that makes a table `eu_winter_to_date`: for each
gas year, the total net flow in TWh from 1 October to today's calendar day (use 11 December).
Hints: start from `eu_storage_balance`; a `WHERE` that keeps October, November, and December
days up to the 11th; `GROUP BY gas_year`. Your numbers should match the table in section 7.
Then answer in one sentence: is this winter drawing faster than usual?

## 10. Quiz

Concepts, not arithmetic. Answers are below; try first.

**Q1.** Why does the balance query work out storage change two different ways?
- A) To convert TWh into GWh
- B) Because they are independent measures, so agreement tells us the data is consistent
- C) Because AGSI+ only reports one of them on weekdays
- D) To fill in missing days

**Q2.** EU storage was 58% full on 11 Dec 2026. What makes that a tightness signal?
- A) Any level under 60% is a shortage
- B) It is lower than the day before
- C) It is above the level on 1 April
- D) It is below every 11 December in the previous five years

**Q3.** What does `LAG(storage_twh) OVER (ORDER BY date)` give each row?
- A) The stock on the previous day
- B) The stock on the next day
- C) The lowest stock in the table
- D) The average stock so far

**Q4.** Why does `02_storage_vs_history.sql` use `LEFT JOIN` instead of `JOIN`?
- A) It is faster
- B) It removes duplicate dates
- C) It keeps days that have no past years to compare with, such as all of 2021
- D) It sorts the result by date

**Q5.** The biggest gaps between flows and stock change fall on 31 March and 1 April. Most likely why?
- A) Gas demand is highest then
- B) Clocks change for summer time
- C) Withdrawals stop completely
- D) The storage year starts, so capacity is re-declared and sites enter or leave the data

**Q6.** Why is reading the CSV (`read_storage_csv`) kept separate from saving the table (`load_storage`)?
- A) So the API can replace the CSV later without changing anything downstream
- B) Python does not allow one function to read and save
- C) It makes the CSV smaller
- D) DuckDB needs two connections

**Q7.** Based on section 7, why is storage low this winter?
- A) Europe is withdrawing far faster than in any recent year
- B) Storage started the winter lower than in any of the last six years
- C) Storage capacity was cut in half
- D) AGSI+ stopped reporting some countries

<details>
<summary>Answers</summary>

1. **B.** Flows are metered, stock is measured separately. If both tell the same story, we trust the data. The gap is the check.
2. **D.** A level only means something against the time of year. 58.04% is below the 5-year minimum of 61.55% for 11 December.
3. **A.** `LAG` looks one row back in date order, which is the previous gas day.
4. **C.** A plain `JOIN` drops rows with no match. 2021 has no earlier years in our data, so it would disappear.
5. **D.** 1 April starts the storage year. Capacity jumps on those days, which moves the stock total with no gas moving.
6. **A.** The rest of the pipeline only cares about the `eu_storage` table, not where its rows came from.
7. **B.** The draw since 1 October (−156.8 TWh) is similar to 2021/22 and 2024/25. The start point (72%) is what's unusual.

</details>
