"""Short SQLite transactions for UTC coverage registration and page checkpoints."""

from collections.abc import Iterable, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from importlib.resources import files
from itertools import groupby
from pathlib import Path
import sqlite3

from .schedule import BAR_INTERVAL, DAY_BARS, Slot, eligible_slots

DATABASE_NAME = "binance-us-spot.sqlite3"
APPLICATION_ID = 0x54445553  # TDUS
SCHEMA_VERSION = 2
UNSUPPORTED_DATABASE = "This database uses an unsupported tape-deck schema version."


@dataclass(frozen=True, slots=True)
class Bar:
    """A validated candle with exact decimal text."""

    timestamp_utc: datetime
    open: str
    high: str
    low: str
    close: str
    volume: str


@dataclass(frozen=True, slots=True)
class Coverage:
    """A due slot and the outcome of the latest check."""

    slot: Slot
    status: str
    checked_at_utc: datetime | None


@dataclass(frozen=True, slots=True)
class Day:
    """Coverage for one UTC date at the saved evaluation time."""

    date_utc: date
    stored_bars: int
    expected_bars: int
    status: str
    day_bars: int
    evaluated_at_utc: datetime


@dataclass(frozen=True, slots=True)
class Dataset:
    """Tracked bounds, stored history and day counts for a saved pair."""

    symbol: str
    source: str
    market: str
    interval_minutes: int
    requested_start: date
    requested_end: date
    first_bar_utc: datetime
    last_bar_utc: datetime
    stored_bars: int
    complete_days: int
    partial_days: int
    missing_days: int
    in_progress_days: int
    last_checked_at_utc: datetime | None
    evaluated_at_utc: datetime


def utc_text(value: datetime) -> str:
    """Format an instant for lexicographic comparisons in SQLite."""
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class Store:
    """Persist immutable candles and serve local coverage snapshots."""

    def __init__(self, path: Path):
        """Verify database identity and install any missing v2 views."""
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
            if (application, version, has_schema) not in ((0, 0, 0), (APPLICATION_ID, SCHEMA_VERSION, 1)):
                raise RuntimeError(UNSUPPORTED_DATABASE)
            views, = db.execute(
                "SELECT COUNT(*) FROM sqlite_schema WHERE type = 'view' AND name IN ('daily_coverage', 'catalog')"
            ).fetchone()
            if views != 2:
                db.executescript(files(__package__).joinpath("schema.sql").read_text(encoding="utf-8"))

    @contextmanager
    def _connect(self):
        """Open a connection and finish its transaction before closing it."""
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def register(self, symbol: str, start: date, end: date, slots: Sequence[Slot], now: datetime) -> None:
        """Record submitted bounds and extend coverage before planning targets."""
        submitted = (start.isoformat(), end.isoformat(), utc_text(now))
        with self._connect() as db:
            bounds = db.execute(
                """
                INSERT INTO requested_ranges VALUES (?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    requested_start = min(requested_start, excluded.requested_start),
                    requested_end = max(requested_end, excluded.requested_end),
                    evaluated_at_utc = max(evaluated_at_utc, excluded.evaluated_at_utc)
                RETURNING requested_start, requested_end, evaluated_at_utc
                """,
                (symbol, *submitted),
            ).fetchone()
            self._insert_slots(db, symbol, slots)
            if bounds != submitted:
                self._extend_due(db, symbol, *bounds)

    def refresh_coverage(self, now: datetime) -> None:
        """Advance all saved pairs to this evaluation time without contacting the provider."""
        with self._connect() as db:
            pairs = db.execute(
                """
                UPDATE requested_ranges
                SET evaluated_at_utc = max(evaluated_at_utc, ?)
                WHERE EXISTS (SELECT 1 FROM bars WHERE bars.symbol = requested_ranges.symbol)
                RETURNING symbol, requested_start, requested_end, evaluated_at_utc
                """,
                (utc_text(now),),
            ).fetchall()
            for bounds in pairs:
                self._extend_due(db, *bounds)

    @staticmethod
    def _extend_due(db, symbol: str, start: str, end: str, evaluated: str) -> None:
        """Insert previously unregistered slots in the elapsed part of a pair's bounds."""
        now = datetime.fromisoformat(evaluated)
        last_due = now - BAR_INTERVAL
        first = date.fromisoformat(start)
        last = min(date.fromisoformat(end), last_due.date())
        if last < first:
            return

        counts = dict(db.execute(
            """
            SELECT date_utc, COUNT(*) FROM expected_slots
            WHERE symbol = ? AND date_utc BETWEEN ? AND ?
            GROUP BY date_utc
            """,
            (symbol, start, last.isoformat()),
        ))
        for offset in range((last - first).days + 1):
            day = first + timedelta(days=offset)
            due = DAY_BARS
            if day == now.date():
                due = (now.hour * 60 + now.minute) // (BAR_INTERVAL.seconds // 60)
            if counts.get(day.isoformat(), 0) < due:
                Store._insert_slots(db, symbol, eligible_slots(day, day, now))

    @staticmethod
    def _insert_slots(db, symbol: str, slots: Iterable[Slot]) -> None:
        """Insert new expectations while retaining existing checked timestamps."""
        db.executemany(
            """
            INSERT INTO expected_slots (symbol, timestamp_utc, date_utc, time_utc)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(symbol, timestamp_utc) DO NOTHING
            """,
            (
                (symbol, utc_text(slot.timestamp_utc), slot.date_utc.isoformat(), slot.time_utc.isoformat())
                for slot in slots
            ),
        )

    @contextmanager
    def snapshot(self):
        """Share one committed SQLite snapshot across related coverage reads."""
        with self._connect() as db:
            db.execute("BEGIN")
            yield CoverageSnapshot(db)

    def catalog(self) -> list[Dataset]:
        """Read all saved pairs and their tracked coverage counts in symbol order."""
        with self.snapshot() as snapshot:
            return snapshot.catalog()

    def days(self, symbol: str, start: date, end: date) -> list[Day]:
        """Read UTC coverage for eligible days within an inclusive range."""
        with self.snapshot() as snapshot:
            return snapshot.days(symbol, start, end)

    def coverage(self, symbol: str, start: date, end: date) -> list[Coverage]:
        """Read each eligible slot and its state in chronological order."""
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
        """Commit one validated page and return the number of newly inserted bars."""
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
        """Mark absent targets checked once all pages of their window have succeeded."""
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


class CoverageSnapshot:
    """Read related coverage records through a single SQLite transaction."""

    def __init__(self, db: sqlite3.Connection):
        """Use the connection and transaction owned by the store."""
        self._db = db

    def catalog(self) -> list[Dataset]:
        """Read the saved pairs, including coverage counts and evaluation times."""
        rows = self._db.execute("SELECT * FROM catalog ORDER BY symbol").fetchall()
        return [
            Dataset(*row[:4], date.fromisoformat(row[4]), date.fromisoformat(row[5]),
                    datetime.fromisoformat(row[6]), datetime.fromisoformat(row[7]), *row[8:13],
                    datetime.fromisoformat(row[13]) if row[13] else None, datetime.fromisoformat(row[14]))
            for row in rows
        ]

    def days(self, symbol: str, start: date, end: date) -> list[Day]:
        """Read the UTC day summaries for the requested part of the snapshot."""
        rows = self._db.execute(
            """
            SELECT date_utc, stored_bars, expected_bars, status, day_bars, evaluated_at_utc
            FROM daily_coverage
            WHERE symbol = ? AND date_utc BETWEEN ? AND ?
            ORDER BY date_utc
            """,
            (symbol, start.isoformat(), end.isoformat()),
        )
        return [Day(date.fromisoformat(row[0]), *row[1:5], datetime.fromisoformat(row[5])) for row in rows]

    def slot_states(self, symbol: str, start: date, end: date) -> dict[date, tuple[str, ...]]:
        """Read each eligible slot's state in UTC order for the selected window."""
        rows = self._db.execute(
            """
            SELECT date_utc, status FROM coverage
            WHERE symbol = ? AND date_utc BETWEEN ? AND ?
            ORDER BY date_utc, timestamp_utc
            """,
            (symbol, start.isoformat(), end.isoformat()),
        )
        return {date.fromisoformat(day): tuple(state for _, state in slots)
                for day, slots in groupby(rows, key=lambda row: row[0])}
