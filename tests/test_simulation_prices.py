"""Exercise immutable replay inputs against the real SQLite schema."""

from contextlib import closing
from datetime import date, datetime, timezone
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from trade_o_matic.market_data import readers
from trade_o_matic.market_data.schedule import eligible_slots
from trade_o_matic.market_data.store import Bar, Store
from trade_o_matic.simulation import read_prices

DAY = "2026-10-05"


class SavedHistory(unittest.TestCase):
    """Build isolated synthetic sessions with optional per-slot price changes."""

    def setUp(self):
        """Point the public readers at a private temporary store."""
        self.path = Path(self.enterContext(TemporaryDirectory())) / "test #1.sqlite"
        self.enterContext(patch.dict(os.environ, TAPE_DECK_DATABASE=str(self.path)))
        self.store = Store(self.path)

    def save(self, symbol="XYZ", prices=None, start=DAY, end=DAY):
        """Save complete sessions with equal OHLC unless given an OHLC tuple."""
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        now = datetime(2026, 12, 31, tzinfo=timezone.utc)
        slots = eligible_slots(first, last, now)
        self.store.register(symbol, first, last, slots, now)
        bars = []
        for index, slot in enumerate(slots):
            price = (prices or {}).get(index, "100")
            candle = price if isinstance(price, tuple) else (price,) * 4
            bars.append(Bar(slot.timestamp_utc, *candle, 12))
        self.store.save_page(symbol, bars, {s.timestamp_utc: s for s in slots}, now)

    def read(self, *symbols, start=DAY, end=DAY):
        """Read the requested history through the package entry point."""
        return read_prices(symbols or ["XYZ"], start=start, end=end)


class SnapshotTests(SavedHistory):
    """Check complete calendars, consistency and data validation."""

    def test_metadata_and_corrections(self):
        """Keep a stable digest until an input changes and preserve earlier handles."""
        self.save()
        prices = self.read(" xyz ")
        self.assertEqual(prices.symbols, ("XYZ",))
        self.assertEqual(prices.coverage["XYZ"], 26)
        self.assertEqual((prices.feed, prices.adjustment), ("sip", "raw"))
        self.assertEqual(prices.identity, self.read().identity)
        with self.assertRaises(TypeError):
            prices.coverage["XYZ"] = 0
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE bars SET volume=5")
        self.assertNotEqual(prices.identity, self.read().identity)
        for symbols in ([], ["XYZ", "xyz"], [" "], "XYZ"):
            with self.assertRaises(ValueError):
                read_prices(symbols, start=DAY, end=DAY)

    def test_holiday_and_short_day(self):
        """Expect no Thanksgiving slots and only fourteen on Friday."""
        day, friday = "2026-11-26", "2026-11-27"
        self.save(start=day, end=friday)
        self.assertEqual(self.read(start=day, end=day).coverage["XYZ"], 0)
        self.assertEqual(self.read(start=day, end=friday).coverage["XYZ"], 14)

    def test_invalid_history(self):
        """Reject corrupt rows and gaps before a simulation can start."""
        self.save()
        for sql in ("UPDATE requested_ranges SET feed='iex'",
                    "UPDATE bars SET low='101'", "UPDATE bars SET open='NaN'",
                    "UPDATE bars SET close='0'", "UPDATE bars SET volume=1.25",
                    "UPDATE bars SET session_date='2026-10-06'",
                    "UPDATE bars SET time_utc='12:01:00'",
                    "UPDATE bars SET timestamp_utc='bad' WHERE rowid=1",
                    "DELETE FROM bars WHERE rowid=2"):
            with self.subTest(sql=sql), closing(sqlite3.connect(self.path)) as db:
                db.execute(sql)
                db.commit()
                with self.assertRaisesRegex(ValueError, "XYZ.*2026"):
                    self.read()
                self.path.unlink()
                self.store = Store(self.path)
                self.save()

    def test_replacement(self):
        """Fail if an identical copy replaces the file between symbol reads."""
        self.save()
        self.save("DEF")
        original = readers._read

        def replace(*args, **kwargs):
            """Swap in a different inode after the first query."""
            result = original(*args, **kwargs)
            shutil.copyfile(self.path, self.path.with_suffix(".new")).replace(self.path)
            return result

        with patch.object(readers, "_read", replace), self.assertRaises(RuntimeError):
            self.read("XYZ", "DEF")
