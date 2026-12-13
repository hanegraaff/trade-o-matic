"""Exercise candle downloads, the request budget, and SQLite recovery without network access."""

from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest

import httpx

from fake_binance_us import Clock, RecordingBinanceUS, bar, matching_rows
from trade_o_matic.market_data.binance_us import BinanceUS, RateBudget
from trade_o_matic.market_data.downloads import Downloads, Request
from trade_o_matic.market_data.store import Store


def request(start=5, end=7, symbol="btcusd", **kwargs):
    """Build an October 2026 download request with optional pair and selection settings."""
    return Request(symbol, date(2026, 10, start), date(2026, 10, end), **kwargs)


def millis(day, hour=0, minute=0):
    """Convert an October 2026 UTC day and time to epoch milliseconds."""
    return int(datetime(2026, 10, day, hour, minute, tzinfo=timezone.utc).timestamp() * 1_000)


class DownloadTests(unittest.TestCase):
    """Verify downloader behavior with a recording exchange and temporary database."""

    def setUp(self):
        """Create a fresh store, fake clock, exchange client, and download worker."""
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "binance-us-spot.sqlite3"
        self.clock = Clock()
        self.fake = RecordingBinanceUS(self.clock)
        self.store = Store(self.path)
        self.provider = BinanceUS(
            transport=httpx.MockTransport(self.fake), now=self.clock.now,
            monotonic=self.clock.monotonic, sleep=self.clock.sleep,
        )
        self.addCleanup(self.provider.close)
        self.downloads = Downloads(self.store, self.provider, now=self.clock.now)
        self.addCleanup(self.downloads.close)

    def download(self, submitted=None):
        """Submit a request and wait at most five seconds for its receipt."""
        return self.downloads.submit(submitted or request()).result(timeout=5)

    def prices(self):
        """Read saved price rows ordered by pair and opening time."""
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT * FROM bars ORDER BY symbol, timestamp_utc").fetchall()

    def coverage(self, start=5, end=5):
        """Read coverage for the fixture's default pair and requested days."""
        submitted = request(start, end)
        return self.store.coverage(submitted.symbol, submitted.start, submitted.end)

    def test_overlap_replans_and_concurrent_duplicates_share_one_fetch(self):
        """Verify duplicate jobs share a future and overlapping dates fetch only missing candles."""
        entered = Event()
        release = Event()

        def respond(call):
            """Hold the first response until both other requests have been submitted."""
            entered.set()
            if not release.wait(5):
                raise AssertionError("Test did not release the first exchange call")
            return self.fake.complete(call)

        self.fake.respond = respond
        first = self.downloads.submit(request(symbol=" btcusd "))
        try:
            self.assertTrue(entered.wait(5))
            self.assertIs(self.downloads.submit(request()), first)
            overlapping = self.downloads.submit(request(6, 9))
        finally:
            release.set()

        self.assertEqual(first.result(timeout=5).added, 288)
        receipt = overlapping.result(timeout=5)
        self.assertEqual((receipt.windows, receipt.attempts, receipt.added, receipt.already_stored),
                         (1, 1, 192, 192))
        self.assertEqual(len(self.fake.requests), 2)
        call = self.fake.requests[-1]
        self.assertEqual((call.method, call.url.scheme, call.url.host, call.url.path),
                         ("GET", "https", "api.binance.us", "/api/v3/klines"))
        self.assertEqual(dict(call.url.params), {
            "symbol": "BTCUSD", "interval": "15m", "limit": "1000",
            "startTime": str(millis(8)), "endTime": str(millis(10) - 1),
        })
        self.assertTrue({"authorization", "x-mbx-apikey"}.isdisjoint(call.headers))
        self.assertEqual(self.download(request(5, 9)).attempts, 0)
        self.assertEqual(len(self.prices()), 480)

    def test_weekend_future_and_distinct_selected_dates(self):
        """Verify weekend coverage, selected-day windows, and a future range with zero calls."""
        weekend = self.download(request(10, 11))
        self.assertEqual((weekend.eligible, weekend.windows, weekend.attempts, weekend.added), (192, 1, 1, 192))
        selection = self.download(request(5, 7, dates=frozenset({date(2026, 10, 5), date(2026, 10, 7)})))
        self.assertEqual((selection.windows, selection.added), (2, 192))
        future = Request("BTCUSD", date(2026, 12, 14), date(2026, 12, 14))
        receipt = self.download(future)
        self.assertEqual((receipt.eligible, receipt.attempts), (0, 0))
        self.assertEqual(len(self.fake.requests), 3)

    def test_resume_after_first_thousand(self):
        """Verify a failed second page leaves the first 1,000 candles saved for resume."""
        def respond(call):
            """Return the first page and simulate a timeout for later attempts."""
            if int(call.url.params["startTime"]) == millis(5):
                return self.fake.complete(call)
            raise httpx.ReadTimeout("private diagnostic")

        self.fake.respond = respond
        receipt = self.download(request(5, 15))
        self.assertEqual((receipt.windows, receipt.attempts, receipt.added, receipt.unresolved), (1, 5, 1000, 56))
        self.assertNotIn("private diagnostic", receipt.error)
        self.assertEqual(self.fake.times, [0, 0, 1, 3, 7])
        self.assertEqual(self.fake.requests[0].url.params["endTime"], str(millis(15, 10) - 1))
        self.assertEqual([row.status for row in self.coverage(5, 15)], ["stored"] * 1000 + ["unchecked"] * 56)

        saved = self.prices()
        self.fake.respond = self.fake.complete
        receipt = self.download(request(5, 15))
        self.assertEqual((receipt.attempts, receipt.added, receipt.unresolved), (1, 56, 0))
        self.assertEqual(self.fake.requests[-1].url.params["startTime"], str(millis(15, 10)))
        self.assertEqual(self.fake.requests[-1].url.params["endTime"], str(millis(16) - 1))
        self.assertEqual(self.prices()[:1000], saved)

    def test_short_and_empty_pages_advance_without_finishing_checks_early(self):
        """Verify short and empty pages advance without checking gaps before the window succeeds."""
        for first_page_count in (0, 1):
            with self.subTest(first_page_count=first_page_count):
                def respond(call):
                    """Return a short first page and verify slot states before returning the second."""
                    if int(call.url.params["startTime"]) == millis(5):
                        return httpx.Response(200, json=matching_rows(call.url.params)[:first_page_count])
                    symbol = call.url.params["symbol"]
                    rows = self.store.coverage(symbol, date(2026, 10, 5), date(2026, 10, 15))
                    self.assertEqual([row.status for row in rows],
                                     ["stored"] * first_page_count + ["unchecked"] * (1056 - first_page_count))
                    self.assertEqual(call.url.params["startTime"], str(millis(15, 10)))
                    return self.fake.complete(call)

                self.fake.respond = respond
                symbol = f"PAIR{first_page_count}USD"
                receipt = self.download(request(5, 15, symbol))
                self.assertEqual((receipt.attempts, receipt.added), (2, 56 + first_page_count))
                self.assertEqual(self.download(request(5, 15, symbol)).attempts, 0)

    def test_repeated_page_leaves_second_page_unchecked(self):
        """Verify an out-of-window replay fails and leaves unresolved slots unchecked."""
        self.fake.respond = lambda call: httpx.Response(200, json=[bar(millis(5))])
        receipt = self.download(request(5, 15))
        self.assertEqual((receipt.attempts, receipt.added, receipt.unresolved), (2, 1, 1055))
        self.assertIn("page", receipt.error)
        self.assertEqual([row.status for row in self.coverage(5, 15)], ["stored"] + ["unchecked"] * 1055)

    def test_duplicates_out_of_range_rows_and_exact_decimals(self):
        """Verify duplicate and out-of-range rows leave exact stored prices and pair coverage intact."""
        first = bar(millis(5))
        duplicate = first.copy()
        duplicate[4] = "100.50"
        self.fake.respond = lambda call: httpx.Response(200, json=[first, duplicate, bar(millis(6))])
        receipt = self.download(request(5, 5))
        self.assertEqual((receipt.returned_rows, receipt.added, receipt.unresolved), (3, 1, 95))
        saved = self.prices()
        self.assertEqual(saved[0][4:9], ("100.0000000000000001", "102.00", "99.00", "101.00", "0.00000001"))
        self.assertEqual(self.download(request(5, 5)).attempts, 0)
        self.assertEqual(self.prices(), saved)
        self.assertEqual(self.download(request(5, 5, "BTCUSDT")).added, 1)
        self.assertEqual([row[0] for row in self.prices()], ["BTCUSD", "BTCUSDT"])

    def test_completed_empty_check_only_retries_explicitly(self):
        """Verify completed empty slots require an explicit retry to fetch again."""
        self.fake.respond = lambda call: httpx.Response(200, json=[])
        self.assertEqual(self.download(request(5, 5)).unresolved, 96)
        self.assertEqual({row.status for row in self.coverage()}, {"no_bar"})
        self.assertEqual(self.download(request(5, 5)).attempts, 0)
        self.fake.respond = self.fake.complete
        self.assertEqual(self.download(request(5, 5, retry_gaps=True)).added, 96)
        self.assertEqual(len(self.fake.requests), 2)

    def test_malformed_rows_reject_the_whole_page(self):
        """Verify one malformed candle prevents any row on its page from being saved."""
        valid = bar(millis(5))
        second = bar(millis(5, 0, 15))
        for index, value in (
            (0, millis(5, 0, 15) + 1), (0, str(millis(5, 0, 15))), (6, second[6] + 1),
            (2, "NaN"), (3, "102.50"), (5, "-0.1"), (5, 0.5),
        ):
            with self.subTest(index=index, value=value):
                invalid = second.copy()
                invalid[index] = value
                self.fake.respond = lambda call: httpx.Response(200, json=[valid, invalid])
                receipt = self.download(request(5, 5))
                self.assertIsNotNone(receipt.error)
                self.assertEqual((receipt.added, receipt.unresolved), (0, 96))
                self.assertEqual(self.prices(), [])
                self.assertEqual({row.status for row in self.coverage()}, {"unchecked"})
        self.fake.respond = lambda call: httpx.Response(200, json=[valid[:-1]])
        self.assertIsNotNone(self.download(request(5, 5)).error)

    def test_throttle_denial_unknown_pair_and_local_validation(self):
        """Verify throttling and safe errors for denied access, unknown pairs, and invalid input."""
        self.fake.respond = lambda call: (
            httpx.Response(429, headers={"Retry-After": "9"})
            if len(self.fake.requests) == 1
            else httpx.Response(403, json={"msg": "private diagnostic"})
        )
        receipt = self.download(request(5, 5))
        self.assertEqual(self.fake.times, [0, 9])
        self.assertEqual((receipt.attempts, receipt.unresolved), (2, 96))
        self.assertIn("denied", receipt.error.lower())
        self.assertNotIn("private diagnostic", receipt.error)
        self.fake.respond = lambda call: httpx.Response(400, json={"code": -1121, "msg": "private diagnostic"})
        receipt = self.download(request(5, 5))
        self.assertEqual(receipt.attempts, 1)
        self.assertIn("pair", receipt.error.lower())
        with self.assertRaises(ValueError):
            request(symbol="BTC/USD")

    def test_ban_blocks_following_jobs_until_retry_after(self):
        """Verify a temporary exchange ban blocks later jobs until the specified delay."""
        self.fake.respond = lambda call: httpx.Response(418, headers={"Retry-After": "120"})
        self.assertEqual(self.download(request(5, 5)).attempts, 1)
        self.fake.respond = self.fake.complete
        blocked = self.download(request(5, 5))
        self.assertEqual(blocked.attempts, 0)
        self.assertIsNotNone(blocked.error)
        self.clock.sleep(120)
        self.assertEqual(self.download(request(5, 5)).added, 96)
        self.assertEqual(self.fake.times, [0, 120])

    def test_exchange_weight_and_bounded_server_retries(self):
        """Verify the reported weight limit and bounded retries for server errors."""
        def respond(call):
            """Return a full-weight response before simulating an exchange outage."""
            if len(self.fake.requests) == 1:
                return httpx.Response(200, json=matching_rows(call.url.params),
                                      headers={"X-MBX-USED-WEIGHT-1M": "6000"})
            return httpx.Response(503, text="private diagnostic")

        self.fake.respond = respond
        receipt = self.download(request(5, 15))
        self.assertEqual(self.fake.times, [0, 60, 61, 63, 67])
        self.assertEqual((receipt.attempts, receipt.added), (5, 1000))
        self.assertNotIn("private diagnostic", receipt.error)

    def test_last_exchange_weight_is_reserved_if_request_times_out(self):
        """Verify a timed-out request reserves the last available weight unit."""
        def respond(call):
            """Report one remaining weight unit, time out, then return the requested page."""
            if len(self.fake.requests) == 1:
                return httpx.Response(200, json=[], headers={"X-MBX-USED-WEIGHT-1M": "5999"})
            if len(self.fake.requests) == 2:
                raise httpx.ReadTimeout("private diagnostic")
            return self.fake.complete(call)

        self.fake.respond = respond
        receipt = self.download(request(5, 15))
        self.assertEqual(self.fake.times, [0, 0, 60])
        self.assertEqual((receipt.attempts, receipt.added), (3, 56))

    def test_rate_budget(self):
        """Verify default, reduced, and capped limits across rolling one-minute windows."""
        for configured, expected in ((None, 180), (2, 2), (900, 180)):
            with self.subTest(configured=configured):
                clock = Clock()
                budget = RateBudget(configured, clock.monotonic, clock.sleep)
                times = []
                for _ in range(expected * 2 + 1):
                    budget.acquire()
                    times.append(clock.elapsed)
                self.assertEqual(times, [0] * expected + [60] * expected + [120])

    def test_incompatible_file_is_rejected_without_writes(self):
        """Verify rejection leaves unrelated and legacy SQLite files byte-for-byte intact."""
        for version in (0, 1, 2):
            with self.subTest(version=version):
                original = self.path.with_name(f"existing-{version}.sqlite3")
                with closing(sqlite3.connect(original)) as db, db:
                    db.executescript(
                        "CREATE TABLE bars (symbol TEXT); INSERT INTO bars VALUES ('OLD');"
                        f"PRAGMA user_version = {version};"
                    )
                before = original.read_bytes()
                with self.assertRaisesRegex(RuntimeError, "unsupported"):
                    Store(original)
                self.assertEqual(original.read_bytes(), before)
        self.assertEqual(self.prices(), [])
        self.assertEqual(Store(self.path).coverage("BTCUSD", date(2026, 10, 5), date(2026, 10, 5)), [])

    def test_opening_an_incompatible_file_does_not_replay_its_journal(self):
        """Verify opening a legacy file preserves both its uncommitted pages and journal."""
        previous = self.path.with_name("previous.sqlite3")
        subprocess.run([sys.executable, "-c", """
import os
import sqlite3
import sys

db = sqlite3.connect(sys.argv[1])
db.executescript("PRAGMA page_size=1024; PRAGMA journal_mode=DELETE; PRAGMA user_version=1; CREATE TABLE bars(value);")
db.executemany("INSERT INTO bars VALUES (?)", [("old" * 250,)] * 100)
db.commit()
db.execute("PRAGMA cache_size=4")
db.execute("UPDATE bars SET value=?", ("new" * 250,))
os._exit(0)
""", str(previous)], check=True, timeout=5)

        journal = previous.with_name(previous.name + "-journal")
        database_before = previous.read_bytes()
        journal_before = journal.read_bytes()
        self.assertIn(b"new" * 250, database_before)
        self.assertEqual(journal_before[:8], bytes.fromhex("d9d505f920a163d7"))
        with self.assertRaisesRegex(RuntimeError, "unsupported"):
            Store(previous)
        self.assertEqual(previous.read_bytes(), database_before)
        self.assertEqual(journal.read_bytes(), journal_before)
