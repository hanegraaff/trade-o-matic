"""Verify catalogue snapshots, aggregates and offline browser navigation."""

from collections import Counter
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import httpx
from playwright.sync_api import expect

from fake_binance_us import Clock, RecordingBinanceUS
from sample_year import END, EVALUATED, START, seed
import test_first_run as browser
from trade_o_matic.market_data.binance_us import BinanceUS
from trade_o_matic.market_data.downloads import Downloads, Request
from trade_o_matic.market_data.store import DATABASE_NAME, Store


class CatalogTests(unittest.TestCase):
    """Exercise coverage aggregates and snapshot growth on SQLite."""

    def setUp(self):
        """Provide a fresh store and a credential-free downloader."""
        self.path = Path(self.enterContext(TemporaryDirectory())) / DATABASE_NAME
        self.store = Store(self.path)
        self.clock = Clock()
        self.transport = RecordingBinanceUS(self.clock)
        self.provider = BinanceUS(transport=httpx.MockTransport(self.transport), now=self.clock.now,
                                  monotonic=self.clock.monotonic, sleep=self.clock.sleep)
        self.downloads = Downloads(self.store, self.provider, now=self.clock.now)
        self.addCleanup(self.provider.close)
        self.addCleanup(self.downloads.close)

    def test_sample_year(self):
        """Distinguish stored, unchecked and checked-empty coverage by pair."""
        seed(self.store)
        seed(self.store, "ETHUSD", gaps=False)
        self.store.register("EMPTY", START, START, (), EVALUATED)
        self.assertTrue(hasattr(self.store, "catalog"), "Store must expose the saved-pair catalog")
        btc, eth = self.store.catalog()
        self.assertEqual((btc.symbol, btc.source, btc.market, btc.interval_minutes),
                         ("BTCUSD", "Binance.US", "spot", 15))
        self.assertEqual((btc.requested_start, btc.requested_end), (START, END))
        self.assertEqual((btc.stored_bars, btc.complete_days, btc.partial_days, btc.missing_days),
                         (34_748, 360, 2, 3))
        self.assertEqual((eth.symbol, eth.stored_bars, eth.complete_days), ("ETHUSD", 35_040, 365))
        days = self.store.days("BTCUSD", START, END)
        self.assertEqual((len(days), sum(day.expected_bars for day in days)), (365, 35_040))
        states = Counter(row.status for row in self.store.coverage("BTCUSD", START, END))
        self.assertEqual(states, {"stored": 34_748, "unchecked": 291, "no_bar": 1})
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute(
                "SELECT status, stored_bars, expected_bars, day_bars FROM daily_coverage "
                "WHERE symbol = 'BTCUSD' AND date_utc = '2026-11-19'"
            ).fetchone(), ("partial", 95, 96, 96))

    def test_snapshot_age(self):
        """Grow a caught-up UTC day after midnight while retaining the earlier snapshot."""
        today = self.clock.now().date()
        opening = datetime.combine(today, time(), timezone.utc)
        at_ten = opening.replace(hour=10)
        self.downloads.now = lambda: at_ten
        tomorrow = today + timedelta(days=1)
        self.assertEqual(self.downloads.submit(Request("BTCUSD", today, tomorrow)).result().added, 40)
        self.assertTrue(hasattr(self.store, "days"), "Store must expose the UTC day snapshot")
        snapshot, = self.store.days("BTCUSD", today, tomorrow)
        self.assertEqual((snapshot.status, snapshot.stored_bars, snapshot.expected_bars, snapshot.day_bars,
                          snapshot.evaluated_at_utc), ("in_progress", 40, 40, 96, at_ten))
        self.store.refresh_coverage(opening + timedelta(days=1, minutes=14))
        updated, = self.store.days("BTCUSD", today, tomorrow)
        self.assertEqual((updated.status, updated.stored_bars, updated.expected_bars), ("partial", 40, 96))
        self.assertEqual(snapshot.evaluated_at_utc, at_ten)
        self.assertEqual(self.store.catalog()[0].evaluated_at_utc, updated.evaluated_at_utc)
        self.assertEqual(len(self.transport.requests), 1)

    def test_older_submission_cannot_undercount_a_later_snapshot(self):
        """Backfill new bounds to the saved evaluation while preserving the submitted targets."""
        today = self.clock.now().date()
        yesterday = today - timedelta(days=1)
        opening = datetime.combine(today, time(), timezone.utc)
        self.downloads.now = lambda: opening
        self.assertEqual(self.downloads.submit(Request("BTCUSD", yesterday, yesterday)).result().added, 96)
        at_ten = opening.replace(hour=10)
        self.store.refresh_coverage(at_ten)
        self.downloads.now = lambda: opening.replace(hour=9)
        receipt = self.downloads.submit(Request("BTCUSD", yesterday, today)).result()
        self.assertEqual((receipt.added, receipt.already_stored), (36, 96))
        current, = self.store.days("BTCUSD", today, today)
        self.assertEqual((current.stored_bars, current.expected_bars, current.evaluated_at_utc), (36, 40, at_ten))
        self.assertEqual(len(self.transport.requests), 2)

    def test_existing_v2_database_and_unrequested_gap(self):
        """Reopen an old schema and expose interior holes without fetching or changing bars."""
        first = date(2026, 11, 1)
        last = date(2026, 11, 9)
        for day in (first, last):
            self.assertEqual(self.downloads.submit(Request("BTCUSD", day, day)).result().added, 96)
        with closing(sqlite3.connect(self.path)) as db, db:
            original = db.execute("SELECT * FROM bars ORDER BY timestamp_utc").fetchall()
            db.execute("DROP VIEW IF EXISTS daily_coverage")
            db.execute("DROP VIEW IF EXISTS catalog")
            db.execute("DELETE FROM expected_slots WHERE date_utc BETWEEN '2026-11-02' AND '2026-11-08'")
        reopened = Store(self.path)
        self.assertTrue(hasattr(reopened, "refresh_coverage"), "Opening the catalog must extend legacy bounds")
        reopened.refresh_coverage(self.clock.now())
        days = reopened.days("BTCUSD", first, last)
        self.assertEqual([row.status for row in days], ["complete", *["missing"] * 7, "complete"])
        self.assertEqual(len(reopened.coverage("BTCUSD", first + timedelta(days=1), last - timedelta(days=1))), 672)
        self.assertEqual(len(self.transport.requests), 2)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT * FROM bars ORDER BY timestamp_utc").fetchall(), original)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (2,))


class CatalogBrowserTests(browser.BrowserHarness):
    """Run the actual catalog and download form with a recording transport."""

    def test_sample_catalog_navigation(self):
        """Verify missing dates, keyboard access, pair changes and calendar paging."""
        seed(Store(self.database))
        page = self._boot()

        coverage = page.get_by_role("region", name="Candle coverage")
        expect(coverage).to_contain_text("34,748 of 35,040 bars")
        expect(coverage).to_contain_text("365 days")
        expect(coverage).to_contain_text("Complete 360")
        expect(coverage).to_contain_text("Partial 2")
        expect(coverage).to_contain_text("Missing 3")
        gaps = page.get_by_role("region", name="Days with gaps")
        expect(gaps.get_by_role("listitem")).to_have_count(3)
        expect(gaps.get_by_role("listitem").filter(has_text="2026-10-05")).to_contain_text("3 missing days")

        day = page.get_by_role("button", name="2026-11-18, Partial, 93 of 96 due")
        expect(day).to_be_visible()
        day.focus()
        expect(day).to_be_focused()
        expect(page.get_by_role("status", name="Focused day")).to_contain_text("93 of 96 due")
        day.press("Enter")
        missing = page.get_by_role("region", name="First 10 missing dates")
        expect(missing.get_by_role("listitem")).to_have_count(5)
        expect(missing.get_by_role("button", name="2026-11-18, 3 missing bars")).to_have_attribute("aria-pressed", "true")
        expect(missing.get_by_role("button", name="2026-11-19, 1 missing bar")).to_be_visible()
        expect(page.get_by_role("region", name="Day detail")).to_have_count(0)
        self.assertEqual(self._recorded(), [])

        page.get_by_role("button", name="Add pair").click()
        self._submit(page, "2026-11-28", "2026-11-28", pair="ETHUSD")
        expect(coverage).to_contain_text("96 of 96 bars")
        expect(page.get_by_role("button", name="2026-11-27", exact=False)).to_have_count(0)
        self.assertEqual([row["symbol"] for row in self._recorded()], ["ETHUSD"])
        page.get_by_role("combobox", name="Saved pair").click()
        page.get_by_role("option", name="BTCUSD", exact=False).click()
        expect(coverage).to_contain_text("34,748 of 35,040 bars")
        expect(page.get_by_role("button", name="Download range", exact=True)).to_be_enabled()

        page.get_by_label("Start date (UTC)", exact=True).fill("2026-12-08")
        page.get_by_label("End date (UTC)", exact=True).fill("2026-12-08")
        page.get_by_role("button", name="Download range").click()
        expect(gaps.get_by_role("listitem").filter(has_text="2026-12-01")).to_contain_text("7 missing days")
        page.get_by_role("button", name="Previous year").click()
        expect(page.get_by_text("December 2025", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="2026-11-18", exact=False)).to_have_count(0)
        page.get_by_role("button", name="Next year").click()
        expect(page.get_by_text("January 2026 — December 2026", exact=True)).to_be_visible()
        self.assertEqual([row["symbol"] for row in self._recorded()], ["ETHUSD", "BTCUSD"])

    def test_in_progress_day_in_browser(self):
        """Show 40 due candles and 96 full-day slots at precisely 10:00 UTC."""
        page = self._boot("2026-12-12T10:00:00+00:00")
        self._submit(page, "2026-12-12", "2026-12-12", pair="BTCUSD")
        coverage = page.get_by_role("region", name="Candle coverage")
        expect(coverage).to_contain_text("Evaluated 2026-12-12 10:00 UTC")
        # A later browser can evaluate the shared store while this map is still open.
        Store(self.database).refresh_coverage(datetime(2026, 12, 12, 11, tzinfo=timezone.utc))
        day = page.get_by_role("button", name="2026-12-12, In progress, 40 of 40 due")
        day.focus()
        expect(page.get_by_role("status", name="Focused day")).to_contain_text("96 for the full day")
        day.click()
        expect(day).to_have_attribute("aria-pressed", "true")
        expect(page.get_by_role("button", name="Download 1 day", exact=True)).to_be_disabled()
        missing = page.get_by_role("region", name="First 10 missing dates")
        expect(missing.get_by_role("listitem")).to_have_count(0)
        page.reload()
        page.wait_for_function("() => window.did_handshake === true")
        expect(coverage).to_contain_text("Evaluated 2026-12-12 11:00 UTC")
        expect(page.get_by_role("button", name="2026-12-12, Partial, 40 of 44 due")).to_be_visible()
        expect(missing.get_by_role("button", name="2026-12-12, 4 missing bars")).to_be_visible()
        self.assertEqual(len(self._recorded()), 1)
