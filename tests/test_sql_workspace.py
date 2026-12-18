"""Verify SQL against the real store, planner, and browser entry point."""

from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest

from playwright.sync_api import expect

from sample_year import EVALUATED, NO_BAR, seed
from test_first_run import BrowserHarness
from trade_o_matic.market_data.queries import Queries, QueryError
from trade_o_matic.market_data.schedule import Slot
from trade_o_matic.market_data.store import Bar, Store

EXPENSIVE_READ = """
WITH RECURSIVE ticks(n) AS (
    SELECT 1 WHERE EXISTS (SELECT 1 FROM bars)
    UNION ALL SELECT n + 1 FROM ticks WHERE n < 1000000000
)
SELECT sum(n) FROM ticks
"""


class SQLQueryTests(unittest.TestCase):
    """Exercise the constrained reader independently of the UI."""

    def setUp(self):
        """Create a store whose path contains URI punctuation and two due slots."""
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = directory / "prices #?.sqlite3"
        self.store = Store(self.path)
        self.queries = Queries(self.path)
        self.first = Slot(NO_BAR, NO_BAR.date(), 26)
        self.second = Slot(NO_BAR + timedelta(minutes=15), NO_BAR.date(), 26)
        self.store.register("AAPL", self.first.session_date, self.second.session_date,
                            [self.first, self.second], EVALUATED)
        self._save(self.first)

    def _save(self, slot):
        """Save one synthetic candle through the production writer."""
        stamp = slot.timestamp_utc
        bar = Bar(stamp, "100.0000000000000001", "102", "99", "101", 1234)
        return self.store.save_page("AAPL", [bar], {stamp: slot}, EVALUATED)

    def test_read_only_limits(self):
        """Check one-statement reads, exact truncation, and denied operations."""
        cte = """
            WITH RECURSIVE rows(n) AS (
                SELECT 1 UNION ALL SELECT n + 1 FROM rows WHERE n < ?
            ) SELECT n FROM rows
        """
        for count in (100, 101):
            with self.subTest(count=count):
                result = self.queries.preview_sql(cte, (count,))
                self.assertEqual(result.columns, ("n",))
                self.assertEqual(result.rows, tuple((n,) for n in range(1, 101)))
                self.assertEqual(result.truncated, count == 101)
        empty = self.queries.preview_sql("SELECT symbol FROM bars WHERE 0")
        self.assertEqual((empty.columns, empty.rows, empty.truncated), (("symbol",), (), False))
        self.assertEqual(self.queries.preview_sql("SELECT count(*) FROM bars; -- saved").rows, ((1,),))
        public = """
            SELECT b.open, d.status, c.symbol, s.status
            FROM bars b JOIN daily_coverage d USING (symbol, session_date)
            JOIN catalog c USING (symbol) JOIN coverage s USING (symbol, timestamp_utc)
        """
        self.assertEqual(self.queries.preview_sql(public).rows,
                         (("100.0000000000000001", "partial", "AAPL", "stored"),))

        before = self.path.read_bytes()
        attachment = self.path.with_name("attachment.sqlite3")
        for sql, params in [
            ("DELETE FROM bars", ()),
            ("WITH one AS (SELECT 1) UPDATE bars SET open = '1'", ()),
            ("ATTACH DATABASE ? AS external", (str(attachment),)),
            ("PRAGMA journal_mode", ()),
            ("SELECT * FROM pragma_table_info('bars')", ()),
            ("SELECT load_extension('example')", ()),
            ("SELECT * FROM expected_slots", ()),
            ("SELECT * FROM sqlite_schema", ()),
            ("SELECT 1; SELECT 2", ()),
        ]:
            with self.subTest(sql=sql), self.assertRaises(QueryError):
                self.queries.preview_sql(sql, params)
        self.assertFalse(attachment.exists())
        self.assertEqual(self.path.read_bytes(), before)

    def test_interrupted_reader_releases_lock(self):
        """Interrupt a long read at the budget and immediately save another bar."""
        started = monotonic()
        with self.assertRaisesRegex(QueryError, "two-second"):
            self.queries.preview_sql(EXPENSIVE_READ)
        elapsed = monotonic() - started
        self.assertGreaterEqual(elapsed, 1.9)
        self.assertLess(elapsed, 3.5)
        self.assertEqual(self._save(self.second), 1)
        self.assertEqual(self.queries.preview_sql("SELECT count(*) FROM bars").rows, ((2,),))


class SQLBrowserTests(BrowserHarness):
    """Drive the SQL workspace with the real app and synthetic exchange."""

    def test_gap_days_before_after(self):
        """Compare the five original gap dates and one remaining day after repair."""
        store = Store(self.database)
        seed(store)
        page = self._boot(EVALUATED.isoformat(), str(int(NO_BAR.timestamp()) * 1000))
        coverage = page.get_by_role("region", name="Bar coverage")
        expect(coverage).to_contain_text("Partial 2")
        expect(coverage).to_contain_text("Missing 3")
        page.get_by_role("link", name="SQL workspace").click()
        page.get_by_role("button", name="Gap days", exact=True).click()
        page.get_by_role("button", name="Run query").click()
        results = page.get_by_role("region", name="Results")
        expect(results.get_by_role("row")).to_have_count(6)
        for day in ("2026-10-05", "2026-10-06", "2026-10-07", "2026-11-18", "2026-11-19"):
            expect(results.get_by_role("cell", name=day)).to_be_visible()
        self.assertEqual(self._recorded(), [])
        self.assertEqual(sum((store.catalog()[0].missing_days, store.catalog()[0].partial_days)), 5)

        page.get_by_role("link", name="Data catalog").click()
        page.get_by_role("button", name="Fill all gaps", exact=True).click()
        expect(coverage).to_contain_text("6,501 of 6,502 bars")
        expect(coverage).to_contain_text("Partial 1")
        expect(coverage).to_contain_text("Missing 0")
        page.get_by_role("link", name="SQL workspace").click()
        page.get_by_role("button", name="Gap days", exact=True).click()
        page.get_by_role("button", name="Run query").click()
        expect(results.get_by_role("row")).to_have_count(2)
        expect(results.get_by_role("cell", name="2026-11-19")).to_be_visible()
        self.assertEqual(sum((store.catalog()[0].missing_days, store.catalog()[0].partial_days)), 1)
        self.assertEqual(len(self._recorded()), 3)

    def test_offline_presets_and_custom_results(self):
        """Run all presets, switch pairs, and preview custom SQL without any fetch."""
        store = Store(self.database)
        seed(store)
        seed(store, "MSFT", gaps=False)
        page = self._boot(EVALUATED.isoformat())
        page.get_by_role("link", name="SQL workspace").click()
        run = page.get_by_role("button", name="Run query")
        results = page.get_by_role("region", name="Results")
        status = page.get_by_role("status", name="Query result")
        editor = page.get_by_role("textbox", name="SQL query")
        for preset, count in [("Latest prices", 100), ("Gap days", 5),
                              ("Missing intervals", 82), ("Bars per day", 100)]:
            with self.subTest(preset=preset):
                page.get_by_role("button", name=preset, exact=True).click()
                run.click()
                expect(results.get_by_role("row")).to_have_count(count + 1)
        expect(status).to_contain_text("truncated")

        page.get_by_label("SQL ticker", exact=True).click()
        page.get_by_role("option", name="MSFT", exact=True).click()
        page.get_by_role("button", name="Gap days", exact=True).click()
        run.click()
        expect(status).to_have_text("0 rows")

        editor.fill("SELECT symbol, stored_bars FROM catalog ORDER BY symbol")
        run.click()
        expect(results.get_by_role("cell", name="AAPL", exact=True)).to_be_visible()
        expect(results.get_by_role("cell", name="MSFT", exact=True)).to_be_visible()
        editor.fill("DELETE FROM bars")
        run.click()
        expect(status).to_contain_text("read-only")
        expect(results.get_by_role("row")).to_have_count(0)
        page.get_by_role("link", name="Data catalog").click()
        expect(page.get_by_role("heading", name="MSFT", exact=True)).to_be_visible()
        self.assertEqual(self._recorded(), [])
