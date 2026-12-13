"""Short SQLite transactions for UTC coverage registration and page checkpoints."""

from collections.abc import Iterable, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from importlib.resources import files
from pathlib import Path
import sqlite3

from .schedule import Slot

DATABASE_NAME = "binance-us-spot.sqlite3"
APPLICATION_ID = 0x54445553  # TDUS
SCHEMA_VERSION = 2
UNSUPPORTED_DATABASE = "This database uses an unsupported tape-deck schema version."


@dataclass(frozen=True, slots=True)
class Bar:
    timestamp_utc: datetime
    open: str
    high: str
    low: str
    close: str
    volume: str


@dataclass(frozen=True, slots=True)
class Coverage:
    slot: Slot
    status: str
    checked_at_utc: datetime | None


def utc_text(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class Store:
    def __init__(self, path: Path):
        self.path = path
        # SQLite may replay a hot journal on its first read. Check the on-disk
        # identity before giving it access to an existing database.
        try:
            with path.open("rb") as file:
                header = file.read(100)
        except FileNotFoundError:
            header = b""
        if header and not (
            len(header) == 100
            and header.startswith(b"SQLite format 3\x00")
            and int.from_bytes(header[60:64], "big") == SCHEMA_VERSION
            and int.from_bytes(header[68:72], "big") == APPLICATION_ID
        ):
            raise RuntimeError(UNSUPPORTED_DATABASE)

        with self._connect() as db:
            application, version, has_schema = db.execute(
                """
                SELECT application_id, user_version, EXISTS (SELECT 1 FROM sqlite_schema)
                FROM pragma_application_id(), pragma_user_version()
                """
            ).fetchone()
            if (application, version, has_schema) == (0, 0, 0):
                db.executescript(files(__package__).joinpath("schema.sql").read_text(encoding="utf-8"))
            elif (application, version, has_schema) != (APPLICATION_ID, SCHEMA_VERSION, 1):
                raise RuntimeError(UNSUPPORTED_DATABASE)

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
                INSERT INTO expected_slots (symbol, timestamp_utc, date_utc, time_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(symbol, timestamp_utc) DO NOTHING
                """,
                (
                    (symbol, utc_text(slot.timestamp_utc), slot.date_utc.isoformat(),
                     slot.time_utc.isoformat())
                    for slot in slots
                ),
            )

    def coverage(self, symbol: str, start: date, end: date) -> list[Coverage]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT timestamp_utc, status, checked_at_utc
                FROM coverage
                WHERE symbol = ? AND date_utc BETWEEN ? AND ?
                ORDER BY timestamp_utc
                """,
                (symbol, start.isoformat(), end.isoformat()),
            ).fetchall()
        return [
            Coverage(Slot(datetime.fromisoformat(stamp)), status, datetime.fromisoformat(checked) if checked else None)
            for stamp, status, checked in rows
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
                    (symbol, stamp, slot.date_utc.isoformat(), slot.time_utc.isoformat(),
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
