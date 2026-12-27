"""Freeze validated raw SIP history for one or more independent replays."""

from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from itertools import zip_longest
import json
import sqlite3
from types import MappingProxyType
from typing import Mapping

from ..market_data import readers
from ..market_data.schedule import BAR_INTERVAL, FEED_DELAY, Session, sessions
from ..market_data.store import APPLICATION_ID, SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class Bar:
    """A complete candle with separate observation and publication times."""

    symbol: str
    start: datetime
    end: datetime
    available_at: datetime
    day: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


@dataclass(frozen=True, slots=True)
class Prices:
    """Replayable input with public provenance and private, immutable rows."""

    identity: str
    start: date
    end: date
    symbols: tuple[str, ...]
    coverage: Mapping[str, int]
    _sessions: tuple[Session, ...] = field(repr=False)
    _bars: Mapping[tuple[str, date], tuple[Bar, ...]] = field(repr=False)
    feed: str = "sip"
    adjustment: str = "raw"
    interval_minutes: int = 15


def _identity(path, db):
    """Detect a replaced file, a concurrent commit or an incompatible schema."""
    info = path.stat()
    version = db.execute("PRAGMA data_version").fetchone()[0]
    if (db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID or
            db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION):
        raise ValueError("Unsupported tape-deck database.")
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size, version


def _bar(symbol, at, row):
    """Check a reader row against its scheduled start and decode exact prices."""
    where = f"{symbol} {at.isoformat()}"
    if row is None:
        raise ValueError(f"{where}: missing bar")
    try:
        stamp = datetime.fromisoformat(row.timestamp_utc)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{where}: invalid UTC timestamp") from error
    if (stamp != at or stamp.utcoffset().total_seconds() != 0 or
            row.session_date != at.date().isoformat() or row.time_utc != at.time().isoformat()):
        raise ValueError(f"{where}: missing, unordered or inconsistent slot ({row.timestamp_utc})")
    try:
        prices = tuple(Decimal(p) for p in (row.open, row.high, row.low, row.close))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"{where}: invalid OHLC") from error
    opening, high, low, close = prices
    if not (all(p.is_finite() and p > 0 for p in prices)
            and low <= opening <= high and low <= close <= high):
        raise ValueError(f"{where}: invalid OHLC")
    if type(row.volume) is not int or row.volume < 0:
        raise ValueError(f"{where}: invalid volume")
    end = at + BAR_INTERVAL
    return Bar(symbol, at, end, end + FEED_DELAY, at.date(), *prices, row.volume)


def _load(db, symbol, start, end, calendar, digest):
    """Require one saved bar and coverage record per scheduled open."""
    metadata = db.execute(
        "SELECT source, market, feed, adjustment, interval_minutes FROM catalog WHERE symbol=?",
        (symbol,),
    ).fetchone()
    if metadata is not None and metadata != ("Alpaca", "us_equity", "sip", "raw", 15):
        raise ValueError(f"{symbol} {start}: expected raw Alpaca SIP 15-minute equities")
    frame = readers._read("bars", "timestamp_utc", symbol, start, end, connection=db)
    slots = db.execute(
        "SELECT timestamp_utc, session_date, time_utc, day_bars FROM expected_slots "
        "WHERE symbol=? AND session_date BETWEEN ? AND ? ORDER BY timestamp_utc",
        (symbol, start, end),
    )
    expected = ((session, session.opens + i * BAR_INTERVAL)
                for session in calendar for i in range(session.day_bars))
    bars = {}
    for scheduled, row, slot in zip_longest(expected, frame.itertuples(index=False), slots):
        if scheduled is None:
            stamp = row.timestamp_utc if row else slot[0]
            raise ValueError(f"{symbol} {stamp}: unexpected extra slot")
        session, at = scheduled
        bar = _bar(symbol, at, row)
        if metadata is None or slot != (row.timestamp_utc, row.session_date, row.time_utc, session.day_bars):
            raise ValueError(f"{symbol} {at}: missing or inconsistent coverage")
        digest.update(json.dumps(tuple(row)).encode())
        bars.setdefault((symbol, session.date), []).append(bar)
    return {key: tuple(values) for key, values in bars.items()}


def read_prices(symbols, *, start: str, end: str) -> Prices:
    """Freeze complete sessions for unique tickers over inclusive New York dates.

    Raise ValueError on invalid inputs or coverage and RuntimeError on a
    concurrent change. SQLite errors propagate if the database is unavailable.
    """
    if isinstance(symbols, str):
        raise ValueError("Supply a collection of symbols.")
    names = tuple(s.strip().upper() if isinstance(s, str) else "" for s in symbols)
    if not names or "" in names or len(set(names)) != len(names):
        raise ValueError("Supply unique nonempty symbols.")
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    calendar = sessions(first, last)
    conventions = ("Alpaca", "us_equity", "sip", "raw", "XNYS", str(BAR_INTERVAL), str(FEED_DELAY))
    digest = sha256(json.dumps((names, start, end, conventions, [
        (str(day.date), day.opens.isoformat(), day.closes.isoformat()) for day in calendar
    ])).encode())
    path = readers.database_path()
    original = path.stat()
    bars = {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        before = _identity(path, db)
        db.execute("BEGIN")
        for symbol in names:
            bars.update(_load(db, symbol, start, end, calendar, digest))
        db.commit()
        if before != _identity(path, db) or (
                original.st_dev, original.st_ino) != before[:2]:
            raise RuntimeError("Price database changed during snapshot. Retry the read.")
    count = sum(day.day_bars for day in calendar)
    return Prices(digest.hexdigest(), first, last, names,
                  MappingProxyType(dict.fromkeys(names, count)), calendar, MappingProxyType(bars))
