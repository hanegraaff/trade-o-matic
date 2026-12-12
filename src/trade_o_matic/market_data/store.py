"""Short SQLite transactions for schedule registration and page checkpoints."""

from collections.abc import Iterable, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from importlib.resources import files
from pathlib import Path
import sqlite3

from .schedule import CALENDAR_VERSION, Slot


@dataclass(frozen=True, slots=True)
class Bar:
    timestamp_utc: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True, slots=True)
class Coverage:
    slot: Slot
    status: str
    checked_at_utc: datetime | None


def utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class Store:
    def __init__(self, path: Path):
        self.path = path
        with self._connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                db.executescript(files(__package__).joinpath("schema.sql").read_text(encoding="utf-8"))
            elif version != 1:
                raise RuntimeError("This database uses an unsupported tape-deck schema version.")

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def register(self, symbol: str, start: date, end: date, slots: Sequence[Slot], now: datetime) -> None:
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO requested_ranges VALUES (?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    requested_start = min(requested_start, excluded.requested_start),
                    requested_end = max(requested_end, excluded.requested_end),
                    evaluated_at_utc = max(evaluated_at_utc, excluded.evaluated_at_utc)
                """,
                (symbol, start.isoformat(), end.isoformat(), utc_text(now)),
            )
            db.executemany(
                """
                INSERT INTO expected_slots (symbol, timestamp_utc, session_date, time_et, session_bars, calendar_version)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, timestamp_utc) DO NOTHING
                """,
                (
                    (symbol, utc_text(slot.timestamp_utc), slot.session_date.isoformat(),
                     slot.time_et.isoformat(), slot.session_bars, CALENDAR_VERSION)
                    for slot in slots
                ),
            )

    def coverage(self, symbol: str, start: date, end: date) -> list[Coverage]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT c.timestamp_utc, c.session_date, c.time_et, e.session_bars, c.status, c.checked_at_utc
                FROM coverage AS c
                JOIN expected_slots AS e USING (symbol, timestamp_utc)
                WHERE c.symbol = ? AND c.session_date BETWEEN ? AND ?
                ORDER BY c.timestamp_utc
                """,
                (symbol, start.isoformat(), end.isoformat()),
            ).fetchall()
        return [
            Coverage(Slot(datetime.fromisoformat(stamp), date.fromisoformat(day), time.fromisoformat(local), total),
                     status, datetime.fromisoformat(checked) if checked else None)
            for stamp, day, local, total, status, checked in rows
        ]

    def save_page(self, symbol: str, bars: Sequence[Bar], slots: dict[datetime, Slot], now: datetime) -> int:
        saved = 0
        checked = utc_text(now)
        with self._connect() as db:
            for bar in bars:
                slot = slots[bar.timestamp_utc]
                stamp = utc_text(bar.timestamp_utc)
                inserted = db.execute(
                    """
                    INSERT INTO bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(symbol, timestamp_utc) DO NOTHING
                    """,
                    (symbol, stamp, slot.session_date.isoformat(), slot.time_et.isoformat(),
                     bar.open, bar.high, bar.low, bar.close, bar.volume, checked),
                ).rowcount
                if inserted:
                    db.execute(
                        "UPDATE expected_slots SET checked_at_utc = ? WHERE symbol = ? AND timestamp_utc = ?",
                        (checked, symbol, stamp),
                    )
                    saved += 1
        return saved

    def finish_window(self, symbol: str, targets: Iterable[datetime], now: datetime) -> None:
        checked = utc_text(now)
        with self._connect() as db:
            db.executemany(
                """
                UPDATE expected_slots SET checked_at_utc = ?
                WHERE symbol = ? AND timestamp_utc = ?
                AND NOT EXISTS (SELECT 1 FROM bars WHERE symbol = ? AND timestamp_utc = ?)
                """,
                ((checked, symbol, stamp, symbol, stamp) for stamp in map(utc_text, targets)),
            )
