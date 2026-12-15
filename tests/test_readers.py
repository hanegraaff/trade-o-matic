"""Verify public Python readers against saved, synthetic tape-deck history."""

from contextlib import closing
from datetime import date
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx
from pandas import DataFrame

from fake_binance_us import Clock, RecordingBinanceUS
from trade_o_matic.market_data import read_bars, read_coverage, read_daily_coverage
from trade_o_matic.market_data.binance_us import BinanceUS
from trade_o_matic.market_data.downloads import Downloads, Request
from trade_o_matic.market_data.store import Store


class ReaderTests(unittest.TestCase):
    """Exercise reads through the public package and the production writer."""

    def setUp(self):
        """Save three synthetic BTCUSD days and one overlapping ETHUSD day."""
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = directory / "saved #?.sqlite3"
        self.enterContext(patch.dict(os.environ, {"TAPE_DECK_DATABASE": str(self.path)}))
        clock = Clock()
        self.exchange = RecordingBinanceUS(clock)
        provider = self.enterContext(closing(BinanceUS(
            transport=httpx.MockTransport(self.exchange), now=clock.now,
            monotonic=clock.monotonic, sleep=clock.sleep,
        )))
        self.downloads = Downloads(Store(self.path), provider, now=clock.now)
        self.addCleanup(self.downloads.close)
        self.download("BTCUSD", 5, 7)
        self.download("ETHUSD", 5, 5)

    def download(self, pair, first, last):
        """Download inclusive October dates through the synthetic exchange."""
        request = Request(pair, date(2026, 10, first), date(2026, 10, last))
        receipt = self.downloads.submit(request).result(timeout=5)
        self.assertEqual(receipt.added, (last - first + 1) * 96)

    def test_reader_sql_parity(self):
        """Match the public views in column order, row order and exact values."""
        for relation, order, reader, count in (
            ("bars", "timestamp_utc", read_bars, 288),
            ("coverage", "timestamp_utc", read_coverage, 288),
            ("daily_coverage", "date_utc", read_daily_coverage, 3),
        ):
            with self.subTest(relation=relation):
                with closing(sqlite3.connect(self.path)) as db:
                    cursor = db.execute(f"SELECT * FROM {relation} WHERE symbol = ? ORDER BY {order}", ("BTCUSD",))
                    rows = cursor.fetchall()
                    columns = [field[0] for field in cursor.description]
                result = reader("BTCUSD", "2026-10-01", "2026-10-09")
                self.assertIsInstance(result, DataFrame)
                self.assertEqual(len(result), count)
                self.assertEqual(result.columns.tolist(), columns)
                self.assertEqual(list(result.itertuples(index=False, name=None)), rows)
                column = "evaluated_at_utc" if relation == "daily_coverage" else order
                self.assertTrue(result[column].iloc[-1].endswith("Z"))
        self.assertEqual(len(self.exchange.requests), 2)

    def test_partial_and_empty_reads(self):
        """Return only saved rows in inclusive ranges and retain empty columns."""
        for reader, count in ((read_bars, 96), (read_coverage, 96), (read_daily_coverage, 1)):
            with self.subTest(reader=reader.__name__):
                partial = reader(" btcusd ", "2026-10-07", "2026-10-09")
                self.assertEqual(partial["date_utc"].tolist(), ["2026-10-07"] * count)
                for pair, first, last in (
                    ("BTCUSD", "2026-10-01", "2026-10-04"),
                    ("LTCUSD", "2026-10-05", "2026-10-07"),
                ):
                    empty = reader(pair, first, last)
                    self.assertTrue(empty.empty)
                    self.assertEqual(empty.columns.tolist(), partial.columns.tolist())

    def test_read_again_after_appending(self):
        """Pick up new committed prices and coverage without another request."""
        original = read_bars("BTCUSD", "2026-10-01", "2026-10-09")
        self.download("BTCUSD", 8, 8)
        updated = read_bars("BTCUSD", "2026-10-01", "2026-10-09")
        self.assertEqual(len(updated), 384)
        self.assertTrue(updated.iloc[:288].equals(original))
        daily = read_daily_coverage("BTCUSD", "2026-10-08", "2026-10-08")
        self.assertEqual(daily["status"].tolist(), ["complete"])
        self.assertEqual(len(self.exchange.requests), 3)

    def test_invalid_utc_ranges(self):
        """Reject reversed ranges and dates outside the documented ISO format."""
        for first, last in (("2026-10-08", "2026-10-07"), ("20261005", "2026-10-07"),
                            ("2026-02-30", "2026-10-07")):
            with self.subTest(first=first, last=last), self.assertRaises(ValueError):
                read_bars("BTCUSD", first, last)

    def test_missing_database_is_not_created(self):
        """Report an unavailable database without opening a writer."""
        missing = str(self.path.with_name("missing.sqlite3"))
        with patch.dict(os.environ, {"TAPE_DECK_DATABASE": missing}), self.assertRaises(sqlite3.OperationalError):
            read_bars("BTCUSD", "2026-10-05", "2026-10-07")
        self.assertFalse(Path(missing).exists())
