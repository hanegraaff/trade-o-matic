"""Acceptance of the canonical equity history contract at real entry points."""

from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from trade_o_matic.market_data.schedule import eligible_slots
from trade_o_matic.market_data.store import DATABASE_NAME, Bar, Store


class EquityContractTests(unittest.TestCase):
    """Exercise session coverage and provider-neutral storage."""

    def test_early_close_and_metadata(self):
        """A full early close is complete and catalog records Alpaca SIP metadata."""
        path = Path(self.enterContext(TemporaryDirectory())) / DATABASE_NAME
        store = Store(path)
        first, last = date(2026, 11, 25), date(2026, 11, 30)
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        slots = eligible_slots(first, last, now)
        store.register("AAPL", first, last, slots, now)
        store.save_page("AAPL",
                        [Bar(slot.timestamp_utc, "100.0000000000000001", "102", "99", "101", 1234)
                         for slot in slots],
                        {slot.timestamp_utc: slot for slot in slots}, now)
        self.assertEqual(path.name, "equity-history.sqlite3")
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT source, market, feed, adjustment, stored_bars FROM catalog").fetchone(),
                             ("Alpaca", "us_equity", "sip", "raw", 66))
            self.assertEqual(db.execute(
                "SELECT session_date, expected_bars, day_bars, status FROM daily_coverage ORDER BY session_date"
            ).fetchall(), [("2026-11-25", 26, 26, "complete"), ("2026-11-27", 14, 14, "complete"),
                          ("2026-11-30", 26, 26, "complete")])
            self.assertEqual(db.execute("SELECT typeof(volume), open FROM bars LIMIT 1").fetchone(),
                             ("integer", "100.0000000000000001"))
