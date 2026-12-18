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

from fake_alpaca import Clock, RecordingAlpaca, bar, matching_rows, response
from trade_o_matic.market_data.alpaca import Alpaca, RateBudget
from trade_o_matic.market_data.downloads import Downloads, Request
from trade_o_matic.market_data.store import Store


def request(start=5, end=7, symbol="aapl", **kwargs):
    """Build an October 2026 download request with optional pair and selection settings."""
    return Request(symbol, date(2026, 10, start), date(2026, 10, end), **kwargs)


class DownloadTests(unittest.TestCase):
    """Verify downloader behavior with a recording exchange and temporary database."""
    def setUp(self):
        """Create a fresh store, fake clock, exchange client, and download worker."""
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "equity-history.sqlite3"
        self.clock = Clock()
        self.fake = RecordingAlpaca(self.clock)
        self.store = Store(self.path)
        self.provider = Alpaca("synthetic-data-token",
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
        first = self.downloads.submit(request(symbol=" aapl "))
        try:
            self.assertTrue(entered.wait(5))
            self.assertIs(self.downloads.submit(request()), first)
            overlapping = self.downloads.submit(request(6, 9))
        finally:
            release.set()

        self.assertEqual(first.result(timeout=5).added, 78)
        receipt = overlapping.result(timeout=5)
        self.assertEqual((receipt.windows, receipt.attempts, receipt.added, receipt.already_stored),
                         (1, 1, 52, 52))
        self.assertEqual(len(self.fake.requests), 2)
        call = self.fake.requests[-1]
        self.assertEqual((call.method, call.url.scheme, call.url.host, call.url.path),
                         ("GET", "https", "data.alpaca.markets", "/v2/stocks/bars"))
        self.assertEqual(dict(call.url.params), {
            "symbols": "AAPL", "timeframe": "15Min", "feed": "sip", "adjustment": "raw",
            "asof": "-", "sort": "asc", "limit": "10000",
            "start": "2026-10-08T13:30:00.000000Z", "end": "2026-10-09T19:45:00.000000Z",
        })
        self.assertEqual(call.headers["authorization"], "Bearer synthetic-data-token")
        self.assertEqual(self.download(request(5, 9)).attempts, 0)
        self.assertEqual(len(self.prices()), 130)

    def test_api_key_authentication(self):
        """Use the complete API key pair on historical GET requests, ahead of any old token."""
        for token, symbol in (("", "AAPL"), ("old-token", "MSFT")):
            with self.subTest(token_configured=bool(token)):
                with closing(Alpaca(token, api_key_id="synthetic-id", api_secret_key="synthetic-secret",
                                    transport=httpx.MockTransport(self.fake), now=self.clock.now)) as provider:
                    with closing(Downloads(self.store, provider, now=self.clock.now)) as worker:
                        receipt = worker.submit(request(5, 5, symbol)).result(timeout=5)
                    self.assertEqual((receipt.added, receipt.attempts), (26, 1))
                call = self.fake.requests[-1]
                self.assertEqual((call.method, call.url.host, call.url.path),
                                 ("GET", "data.alpaca.markets", "/v2/stocks/bars"))
                self.assertEqual(call.headers["APCA-API-KEY-ID"], "synthetic-id")
                self.assertEqual(call.headers["APCA-API-SECRET-KEY"], "synthetic-secret")
                self.assertNotIn("authorization", call.headers)

    def test_incomplete_or_invalid_api_key_pair(self):
        """Reject partial or malformed keys before attempting a request, even with a token."""
        for key_id, secret_key in (("synthetic-id", ""), ("", "synthetic-secret"),
                                   ("synthetic-id", "private\ninvalid"), ("invalid-€", "synthetic-secret")):
            with self.subTest(configured_pair=bool(key_id and secret_key)):
                with closing(Alpaca("old-token", api_key_id=key_id, api_secret_key=secret_key,
                                    transport=httpx.MockTransport(self.fake), now=self.clock.now)) as provider:
                    with closing(Downloads(self.store, provider, now=self.clock.now)) as worker:
                        receipt = worker.submit(request(5, 5)).result(timeout=5)
                self.assertEqual((receipt.attempts, receipt.added, receipt.unresolved), (0, 0, 26))
                self.assertIn("APCA_API_KEY_ID", receipt.error)
                self.assertNotIn("private", receipt.error)
        self.assertEqual(self.fake.requests, [])

    def test_api_key_denial_sanitizes_response(self):
        """Report a rejected API key without exposing the provider response."""
        self.fake.respond = lambda call: httpx.Response(401, text="synthetic-secret private diagnostic")
        with closing(Alpaca("", api_key_id="synthetic-id", api_secret_key="synthetic-secret",
                            transport=httpx.MockTransport(self.fake), now=self.clock.now)) as provider:
            with closing(Downloads(self.store, provider, now=self.clock.now)) as worker:
                receipt = worker.submit(request(5, 5)).result(timeout=5)
        self.assertEqual(receipt.attempts, 1)
        self.assertIn("rejected", receipt.error)
        self.assertNotIn("synthetic-secret", receipt.error)
        self.assertNotIn("private diagnostic", receipt.error)

    def test_weekend_future_and_distinct_selected_dates(self):
        """Closed and future dates make no requests; unselected sessions split windows."""
        weekend = self.download(request(10, 11))
        self.assertEqual((weekend.eligible, weekend.attempts, weekend.added), (0, 0, 0))
        selection = self.download(request(5, 7, dates=frozenset({date(2026, 10, 5), date(2026, 10, 7)})))
        self.assertEqual((selection.windows, selection.added), (2, 52))
        self.assertEqual(self.download(Request("AAPL", date(2026, 12, 14), date(2026, 12, 14))).attempts, 0)
        self.assertEqual(len(self.fake.requests), 2)

    def test_resume_after_first_page(self):
        """A failed continuation preserves the first page and resumes just uncovered slots."""
        def respond(call):
            """Return a short page followed by simulated timeout responses."""
            if "page_token" not in call.url.params:
                return response(call, matching_rows(call.url.params)[:26], "next")
            raise httpx.ReadTimeout("private diagnostic")

        self.fake.respond = respond
        receipt = self.download()
        self.assertEqual((receipt.windows, receipt.attempts, receipt.added, receipt.unresolved), (1, 5, 26, 52))
        self.assertNotIn("private diagnostic", receipt.error)
        self.assertEqual(self.fake.times, [0, 0, 1, 3, 7])
        self.assertEqual([row.status for row in self.coverage(5, 7)], ["stored"] * 26 + ["unchecked"] * 52)
        saved = self.prices()
        self.fake.respond = self.fake.complete
        receipt = self.download()
        self.assertEqual((receipt.attempts, receipt.added, receipt.unresolved), (1, 52, 0))
        self.assertEqual(self.fake.requests[-1].url.params["start"], "2026-10-06T13:30:00.000000Z")
        self.assertEqual(self.prices()[:26], saved)

    def test_empty_and_short_pages_follow_tokens(self):
        """Do not mark absent slots checked until every continuation succeeds."""
        for count in (0, 1):
            with self.subTest(count=count):
                def respond(call):
                    """Return a short page and check database state during continuation."""
                    rows = matching_rows(call.url.params)
                    if "page_token" not in call.url.params:
                        return response(call, rows[:count], "next")
                    coverage = self.store.coverage(call.url.params["symbols"], date(2026, 10, 5), date(2026, 10, 5))
                    self.assertEqual([row.status for row in coverage], ["stored"] * count + ["unchecked"] * (26-count))
                    return response(call, rows[count:])

                self.fake.respond = respond
                receipt = self.download(request(5, 5, f"TEST{count}"))
                self.assertEqual((receipt.attempts, receipt.added), (2, 26))

    def test_repeated_page_leaves_remaining_unchecked(self):
        """Reject a replayed continuation and preserve only the committed first page."""
        self.fake.respond = lambda call: response(call, matching_rows(call.url.params)[:1], "next")
        receipt = self.download()
        self.assertEqual((receipt.attempts, receipt.added, receipt.unresolved), (2, 1, 77))
        self.assertIn("page", receipt.error)
        self.assertEqual([row.status for row in self.coverage(5, 7)], ["stored"] + ["unchecked"] * 77)

    def test_extended_hours_and_exact_decimals(self):
        """Ignore non-session bars inside a window and preserve exact prices."""
        extended = bar(datetime(2026, 10, 6, 12, tzinfo=timezone.utc))
        self.fake.respond = lambda call: response(call, matching_rows(call.url.params)[:26] + [extended] +
                                                  matching_rows(call.url.params)[26:])
        receipt = self.download()
        self.assertEqual((receipt.returned_rows, receipt.added, receipt.unresolved), (79, 78, 0))
        saved = self.prices()
        self.assertEqual(saved[0][4:9], ("100.0000000000000001", "102", "99", "101", 1234))
        self.assertEqual(self.download().attempts, 0)
        self.assertEqual(self.prices(), saved)
        self.fake.respond = self.fake.complete
        self.assertEqual(self.download(request(5, 5, "BRK.B")).added, 26)

    def test_completed_empty_check_only_retries_explicitly(self):
        """Verify completed empty slots require an explicit retry to fetch again."""
        self.fake.respond = lambda call: response(call, [])
        self.assertEqual(self.download(request(5, 5)).unresolved, 26)
        self.assertEqual({row.status for row in self.coverage()}, {"no_bar"})
        self.assertEqual(self.download(request(5, 5)).attempts, 0)
        self.fake.respond = self.fake.complete
        self.assertEqual(self.download(request(5, 5, retry_gaps=True)).added, 26)
        self.assertEqual(len(self.fake.requests), 2)

    def test_malformed_rows_reject_the_whole_page(self):
        """An invalid time, price or volume prevents partial page insertion."""
        for key, value in (("t", "2026-10-05T13:45:01Z"), ("h", "NaN"), ("l", 103), ("v", -1), ("v", 0.5)):
            with self.subTest(key=key, value=value):
                def respond(call):
                    """Corrupt the second bar in an otherwise valid result."""
                    first, second = matching_rows(call.url.params)[:2]
                    second[key] = value
                    return response(call, [first, second])
                self.fake.respond = respond
                receipt = self.download(request(5, 5))
                self.assertIsNotNone(receipt.error)
                self.assertEqual((receipt.added, receipt.unresolved), (0, 26))
                self.assertEqual(self.prices(), [])

    def test_unrepresentable_decimal_is_a_provider_error(self):
        """A numeric JSON token beyond Decimal's exponent range leaves coverage retryable."""
        self.fake.respond = lambda call: httpx.Response(
            200, content='{"bars":{"AAPL":[{"t":"2026-10-05T13:30:00Z",'
                         '"o":1e999999999999999999999,"h":102,"l":99,"c":101,"v":1234}]},'
                         '"next_page_token":null}')
        receipt = self.download(request(5, 5))
        self.assertIn("invalid bars page", receipt.error)
        self.assertEqual((receipt.added, receipt.unresolved), (0, 26))
        self.assertEqual({row.status for row in self.coverage()}, {"unchecked"})

    def test_throttle_denial_and_missing_credential(self):
        """Respect a throttle, redact provider payloads and handle absent authentication locally."""
        self.fake.respond = lambda call: (httpx.Response(429, headers={"Retry-After": "9"})
                                         if len(self.fake.requests) == 1 else httpx.Response(403, text="private diagnostic"))
        receipt = self.download(request(5, 5))
        self.assertEqual(self.fake.times, [0, 9])
        self.assertIn("denied", receipt.error.lower())
        self.assertNotIn("private diagnostic", receipt.error)
        self.provider.token = ""
        receipt = self.download(request(5, 5))
        self.assertEqual(receipt.attempts, 0)
        self.assertIn("credential", receipt.error)
        with self.assertRaises(ValueError):
            request(symbol="BTC/USD")

    def test_server_rate_limit_and_bounded_retries(self):
        """Respect a reported exhausted budget before attempting the next page."""
        def respond(call):
            """Return a first page with remaining zero and then a server failure."""
            if "page_token" not in call.url.params:
                return response(call, matching_rows(call.url.params)[:1], "next",
                                headers={"X-RateLimit-Remaining": "0"})
            return httpx.Response(503, text="private diagnostic")
        self.fake.respond = respond
        receipt = self.download()
        self.assertEqual(self.fake.times, [0, 60, 61, 63, 67])
        self.assertEqual((receipt.attempts, receipt.added), (5, 1))
        self.assertNotIn("private diagnostic", receipt.error)

    def test_reported_remaining_is_reserved_on_timeout(self):
        """A timed-out request must consume the last reported unit until reset."""
        def respond(call):
            """Report one remaining request, then time out before the next page."""
            if len(self.fake.requests) == 1:
                return response(call, matching_rows(call.url.params)[:1], "next",
                                headers={"X-RateLimit-Remaining": "1"})
            if len(self.fake.requests) == 2:
                raise httpx.ReadTimeout("private diagnostic")
            return response(call, matching_rows(call.url.params)[1:])

        self.fake.respond = respond
        receipt = self.download(request(5, 5))
        self.assertEqual(self.fake.times, [0, 0, 60])
        self.assertEqual((receipt.attempts, receipt.added), (3, 26))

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
        self.assertEqual(Store(self.path).coverage("AAPL", date(2026, 10, 5), date(2026, 10, 5)), [])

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
