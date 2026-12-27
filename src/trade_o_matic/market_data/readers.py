"""Read committed tape-deck prices and coverage as pandas DataFrames."""

from __future__ import annotations

from contextlib import closing, nullcontext
from datetime import date
import os
from pathlib import Path
import sqlite3
from typing import TYPE_CHECKING

from .store import DATABASE_NAME

if TYPE_CHECKING:
    from pandas import DataFrame


def read_bars(symbol: str, start: str, end: str) -> DataFrame:
    """Read saved bars in UTC order for inclusive New York session dates.

    Prices remain decimal text and volume is an integer share count. Missing bars are omitted.
    """
    return _read("bars", "timestamp_utc", symbol, start, end)


def read_coverage(symbol: str, start: str, end: str) -> DataFrame:
    """Read saved slot statuses and check times in UTC order for inclusive New York session dates."""
    return _read("coverage", "timestamp_utc", symbol, start, end)


def read_daily_coverage(symbol: str, start: str, end: str) -> DataFrame:
    """Read the persisted daily snapshot with its evaluation time for inclusive New York session dates."""
    return _read("daily_coverage", "session_date", symbol, start, end)


def database_path() -> Path:
    """Return the configured local history path without opening it."""
    return Path(os.environ.get("TAPE_DECK_DATABASE", f"/data/{DATABASE_NAME}"))


def _read(relation: str, order: str, symbol: str, start: str, end: str,
          *, connection: sqlite3.Connection | None = None) -> DataFrame:
    """Read a fixed public relation from the configured database without writing.

    Use an existing read transaction when several queries must agree.

    Reject invalid or reversed dates. Propagate SQLite errors such as an
    unavailable database. Empty results retain the relation's columns.
    """
    from pandas import DataFrame

    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if (first.isoformat(), last.isoformat()) != (start, end) or first > last:
        raise ValueError("Use ascending session dates in YYYY-MM-DD format.")

    if connection is None:
        uri = database_path().resolve().as_uri() + "?mode=ro"
        context = closing(sqlite3.connect(uri, uri=True))
    else:
        context = nullcontext(connection)
    sql = f"SELECT * FROM {relation} WHERE symbol = ? AND session_date BETWEEN ? AND ? ORDER BY {order}"
    with context as db:
        with closing(db.execute(sql, (symbol.strip().upper(), start, end))) as cursor:
            columns = [field[0] for field in cursor.description]
            rows = cursor.fetchall()
    return DataFrame(rows, columns=columns, dtype=object)
