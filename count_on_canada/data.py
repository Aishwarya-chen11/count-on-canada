"""Load Statistics Canada's price index into SQLite, and run queries on it safely.

The model writes the SQL, so the SQL is treated as untrusted. Four locks:
  1. the database is opened read-only;
  2. SQLite's own authorizer allows reading and nothing else;
  3. a query that runs too long is stopped;
  4. only one statement, and only the first 50 rows, ever come back.
"""
from __future__ import annotations

import csv
import sqlite3
import tempfile
import time
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
MAX_ROWS = 50
MAX_SECONDS = 2.0
MAX_SQL = 2000

SCHEMA = """Table prices: one row per month, place and item.
  month  TEXT     'YYYY-MM', from 1914-01 to {last}
  year   INTEGER
  place  TEXT     'Canada' or one of the ten provinces, spelled in full
  item   TEXT     'All items', or for Canada only: {items}
  cpi    REAL     Consumer Price Index, where the average for 2002 is 100
Provinces have 'All items' only, from 1978-09. For Canada, most items start in 1949, 'Shelter' and
'Household operations, furnishings and equipment' in 1978, and the energy ones in 1961.
{last} is the latest month, so {last_year} is not a complete year.
There is no data on dollar prices, wages, cities, territories, rent alone, or any other country.
An index shows change over time in one place. It cannot say which place is more expensive."""


class QueryError(ValueError):
    """The query was refused or failed. The message is safe to show the model."""


def rows():
    def read(name):
        with open(DATA / name, newline="", encoding="utf-8") as f:
            yield from csv.DictReader(f)

    for r in read("canada-cpi.csv"):
        yield r["date"], int(r["date"][:4]), "Canada", "All items", float(r["cpi"])
    for r in read("cpi-by-province.csv"):
        yield r["date"], int(r["date"][:4]), r["province"], "All items", float(r["cpi"])
    for r in read("cpi-components.csv"):
        yield r["date"], int(r["date"][:4]), "Canada", r["component"], float(r["cpi"])


def build(path: Path) -> None:
    db = sqlite3.connect(path)
    with db:
        db.execute("CREATE TABLE prices (month TEXT, year INTEGER, place TEXT, item TEXT, cpi REAL, PRIMARY KEY (place, item, month)) WITHOUT ROWID")
        db.executemany("INSERT INTO prices VALUES (?, ?, ?, ?, ?)", rows())
    db.close()


_ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
_BANNED_FUNCTIONS = {"load_extension", "randomblob", "zeroblob", "readfile", "writefile"}


def _only_reading(action, arg1, arg2, _db, _trigger):
    if action not in _ALLOWED:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in _BANNED_FUNCTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_READ and arg1 not in ("prices", "", None):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


class Prices:
    def __init__(self) -> None:
        self._folder = tempfile.TemporaryDirectory()
        self._path = Path(self._folder.name) / "prices.db"
        build(self._path)

    def schema(self) -> str:
        last = self.query("SELECT MAX(month) FROM prices")["rows"][0][0]
        items = self.query("SELECT DISTINCT item FROM prices WHERE item <> 'All items' ORDER BY item")["rows"]
        return SCHEMA.format(last=last, last_year=last[:4], items=", ".join(f"'{r[0]}'" for r in items))

    def query(self, sql: str) -> dict:
        if len(sql) > MAX_SQL:
            raise QueryError("That query is too long.")
        db = sqlite3.connect(f"file:{self._path}?mode=ro", uri=True)
        db.set_authorizer(_only_reading)
        deadline = time.monotonic() + MAX_SECONDS
        db.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
        try:
            cursor = db.execute(sql)
            if cursor.description is None:
                raise QueryError("Only SELECT queries are allowed.")
            found = cursor.fetchmany(MAX_ROWS + 1)
            return {"columns": [c[0] for c in cursor.description], "rows": [list(r) for r in found[:MAX_ROWS]], "cut_short": len(found) > MAX_ROWS}
        except sqlite3.Error as error:
            raise QueryError(f"SQLite said: {error}") from None
        finally:
            db.close()
