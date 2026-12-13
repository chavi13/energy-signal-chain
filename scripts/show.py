"""
Run one SQL query against data/energy.duckdb and print the result.

Use it to look inside the tables after a build, for example:
    python scripts/show.py "SELECT * FROM eu_storage_monthly ORDER BY month DESC LIMIT 6"

It opens the database read-only, so nothing you type here can change the tables.
"""

import sys

import duckdb

from load_storage import DB_PATH

if len(sys.argv) != 2:
    print('Usage: python scripts/show.py "SELECT ..."')
    sys.exit(1)

# sys.argv is the list of words typed on the command line.
# sys.argv[0] is the script name, sys.argv[1] is the query in quotes.
query = sys.argv[1]

with duckdb.connect(str(DB_PATH), read_only=True) as con:
    # max_rows keeps long results readable; DuckDB shows the first and last rows.
    con.sql(query).show(max_rows=40)
