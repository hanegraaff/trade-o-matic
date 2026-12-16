"""Read committed tape-deck prices and coverage as pandas DataFrames."""

from __future__ import annotations

from contextlib import closing
from datetime import date
import os
from pathlib import Path
import sqlite3
from typing import TYPE_CHECKING

from .store import DATABASE_NAME

if TYPE_CHECKING:
    from pandas import DataFrame


def read_bars(symbol: str, start: str, end: str) -> DataFrame:
    """Read saved candles in UTC order for inclusive ISO dates.

    Prices and volumes remain decimal text. Missing candles are omitted.
    """
    return _read("bars", "timestamp_utc", symbol, start, end)


def read_coverage(symbol: str, start: str, end: str) -> DataFrame:
    """Read saved slot statuses and check times in UTC order for inclusive ISO dates."""
    return _read("coverage", "timestamp_utc", symbol, start, end)


def read_daily_coverage(symbol: str, start: str, end: str) -> DataFrame:
    """Read the persisted daily snapshot with its evaluation time for inclusive ISO dates."""
    return _read("daily_coverage", "date_utc", symbol, start, end)


def _read(relation: str, order: str, symbol: str, start: str, end: str) -> DataFrame:
    """Read a fixed public relation from the configured database without writing.

    Reject invalid or reversed dates. Propagate SQLite errors such as an
    unavailable database. Empty results retain the relation's columns.
    """
    from pandas import DataFrame

    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if (first.isoformat(), last.isoformat()) != (start, end) or first > last:
        raise ValueError("Use ascending UTC dates in YYYY-MM-DD format.")

    path = Path(os.environ.get("TAPE_DECK_DATABASE", f"/data/{DATABASE_NAME}"))
    uri = path.resolve().as_uri() + "?mode=ro"
    sql = f"SELECT * FROM {relation} WHERE symbol = ? AND date_utc BETWEEN ? AND ? ORDER BY {order}"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        with closing(db.execute(sql, (symbol.strip().upper(), start, end))) as cursor:
            columns = [field[0] for field in cursor.description]
            rows = cursor.fetchall()
    return DataFrame(rows, columns=columns, dtype=object)
