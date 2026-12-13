from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
import unittest

import httpx

from fake_alpaca import Clock, RecordingAlpaca, bar, matching_rows, october_bars, page
from trade_o_matic.market_data.alpaca import Alpaca, ProviderError, RateBudget
from trade_o_matic.market_data.downloads import Downloads, Request
from trade_o_matic.market_data.planner import plan
from trade_o_matic.market_data.schedule import eligible_slots
from trade_o_matic.market_data.store import Store


def request(start=5, end=7, **kwargs):
    return Request("nvda", date(2026, 10, start), date(2026, 10, end), **kwargs)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "prices.sqlite3"
        self.clock = Clock()
        self.fake = RecordingAlpaca(self.clock)
        self.store = Store(self.path)
        self.alpaca = Alpaca(
            "synthetic-token", transport=httpx.MockTransport(self.fake), now=self.clock.now,
            monotonic=self.clock.monotonic, sleep=self.clock.sleep,
        )
        self.addCleanup(self.alpaca.close)
        self.downloads = Downloads(self.store, self.alpaca, now=self.clock.now)
        self.addCleanup(self.downloads.close)

    def download(self, submitted=None):
        return self.downloads.submit(submitted or request()).result(timeout=5)

    def prices(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT * FROM bars ORDER BY timestamp_utc").fetchall()

    def test_overlap_after_queue(self):
        entered = Event()
        release = Event()

        def respond(call):
            entered.set()
            if not release.wait(5):
                raise AssertionError("Test did not release the first provider call")
            return httpx.Response(200, json=page(matching_rows(call.url.params)))

        self.fake.respond = respond
        first = self.downloads.submit(request())
        try:
            self.assertTrue(entered.wait(5))
            duplicate = self.downloads.submit(request())
            overlapping = self.downloads.submit(request(6, 9))
        finally:
            release.set()
        self.assertEqual(first.result(timeout=5).added, 78)
        self.assertEqual(duplicate.result(timeout=5).added, 78)
        receipt = overlapping.result(timeout=5)
        self.assertEqual((receipt.windows, receipt.attempts, receipt.added, receipt.already_stored), (1, 1, 52, 52))
        self.assertEqual(len(self.fake.requests), 2)
        self.assertEqual(
            dict(self.fake.requests[-1].url.params),
            {"symbols": "NVDA", "timeframe": "15Min", "feed": "sip", "adjustment": "raw",
             "asof": "-", "sort": "asc", "limit": "10000",
             "start": "2026-10-08T13:30:00Z", "end": "2026-10-09T19:59:59.999999Z"},
        )
        self.assertEqual(self.download(request(5, 9)).attempts, 0)
        self.assertEqual(len(self.prices()), 130)

    def test_closed_dates_are_local(self):
        receipt = self.download(request(10, 11))
        self.assertEqual((receipt.eligible, receipt.windows, receipt.attempts), (0, 0, 0))
        self.assertEqual(self.fake.requests, [])

    def test_future_ranges_and_distinct_selected_dates(self):
        self.assertEqual(self.download(request(5, 7, dates=frozenset({
            date(2026, 10, 5), date(2026, 10, 7),
        }))).windows, 2)
        self.assertEqual(len(self.prices()), 52)
        future = Request("NVDA", date(2026, 12, 14), date(2026, 12, 14))
        self.assertEqual(self.download(future).eligible, 0)
        self.assertEqual(len(self.fake.requests), 2)

    def test_empty_page_with_token(self):
        def respond(call):
            if call.url.params.get("page_token") is None:
                return httpx.Response(200, json=page(token="more"))
            self.assertEqual(call.url.params["page_token"], "more")
            coverage = self.store.coverage("NVDA", date(2026, 10, 5), date(2026, 10, 7))
            self.assertEqual({slot.status for slot in coverage}, {"unchecked"})
            return httpx.Response(200, json=page(matching_rows(call.url.params)))

        self.fake.respond = respond
        receipt = self.download()
        self.assertEqual((receipt.windows, receipt.attempts, receipt.added, receipt.unresolved), (1, 2, 78, 0))

    def test_resume_after_page_one(self):
        def respond(call):
            if call.url.params.get("page_token") is None:
                return httpx.Response(200, json=page(october_bars()[:26], "next"))
            raise httpx.ReadTimeout("synthetic-token")

        self.fake.respond = respond
        receipt = self.download()
        self.assertEqual((receipt.attempts, receipt.added, receipt.unresolved), (5, 26, 52))
        self.assertNotIn("synthetic-token", receipt.error)
        self.assertEqual(self.fake.times, [0, 0, 1, 3, 7])
        coverage = self.store.coverage("NVDA", date(2026, 10, 5), date(2026, 10, 7))
        self.assertEqual([row.status for row in coverage], ["stored"] * 26 + ["unchecked"] * 52)

        self.fake.respond = lambda call: httpx.Response(200, json=page(matching_rows(call.url.params)))
        saved = self.prices()
        self.assertEqual(self.download().added, 52)
        self.assertEqual(self.fake.requests[-1].url.params["start"], "2026-10-06T13:30:00Z")
        self.assertEqual(self.prices()[:26], saved)

    def test_immutable_duplicate(self):
        first = october_bars()[0]
        different = {**first, "c": 100.5}

        def respond(call):
            if call.url.params.get("page_token"):
                self.clock.sleep(10)
                return httpx.Response(200, json=page([different, *october_bars()[1:26]]))
            return httpx.Response(200, json=page([first, different], "next"))

        self.fake.respond = respond
        receipt = self.download(request(5, 5))
        self.assertEqual((receipt.returned_rows, receipt.added), (28, 26))
        saved = self.prices()
        self.assertEqual(saved[0][6:10], (99, 101, 500, "2026-12-12T18:00:00Z"))
        self.assertEqual(self.download(request(5, 5)).attempts, 0)
        self.assertEqual(self.prices(), saved)

    def test_completed_empty_check_only_retries_explicitly(self):
        self.fake.respond = lambda call: httpx.Response(200, json=page())
        self.assertEqual(self.download(request(5, 5)).unresolved, 26)
        coverage = self.store.coverage("NVDA", date(2026, 10, 5), date(2026, 10, 5))
        self.assertEqual({slot.status for slot in coverage}, {"no_bar"})
        self.assertEqual(self.download(request(5, 5)).attempts, 0)
        self.fake.respond = lambda call: httpx.Response(200, json=page(matching_rows(call.url.params)))
        self.assertEqual(self.download(request(5, 5, retry_gaps=True)).added, 26)
        self.assertEqual(len(self.fake.requests), 2)

    def test_non_target_and_wrong_symbol_are_discarded(self):
        first = october_bars()[0]
        premarket = bar(datetime.fromisoformat(first["t"]) - timedelta(minutes=15))
        wire = page([first, premarket, october_bars()[26]])
        wire["bars"]["OTHER"] = [october_bars()[1]]
        self.fake.respond = lambda call: httpx.Response(200, json=wire)
        receipt = self.download(request(5, 5))
        self.assertEqual((receipt.returned_rows, receipt.added, receipt.unresolved), (4, 1, 25))
        self.assertEqual(len(self.prices()), 1)

    def test_malformed_rows_reject_the_whole_page(self):
        for change in (
            {"t": "2026-10-05 13:45"},
            {"h": "NaN"}, {"l": 102.5}, {"v": -1}, {"v": 1.5},
        ):
            with self.subTest(change=change):
                rows = [october_bars()[0], {**october_bars()[1], **change}]
                self.fake.respond = lambda call: httpx.Response(200, json=page(rows))
                receipt = self.download(request(5, 5))
                self.assertIsNotNone(receipt.error)
                self.assertEqual(receipt.unresolved, 26)
                self.assertEqual(self.prices(), [])

    def test_invalid_offset_is_not_normalized_to_a_target(self):
        invalid = {**october_bars()[1], "t": "2026-10-05T14:45:00+00:60"}
        self.fake.respond = lambda call: httpx.Response(200, json=page([october_bars()[0], invalid]))
        receipt = self.download(request(5, 5))
        self.assertIsNotNone(receipt.error)
        self.assertEqual((receipt.added, receipt.unresolved), (0, 26))
        self.assertEqual(self.prices(), [])
        coverage = self.store.coverage("NVDA", date(2026, 10, 5), date(2026, 10, 5))
        self.assertEqual({row.status for row in coverage}, {"unchecked"})

    def test_repeated_token_stops_without_finishing_checks(self):
        self.fake.respond = lambda call: httpx.Response(200, json=page(october_bars()[:1], "same"))
        receipt = self.download(request(5, 5))
        self.assertEqual((receipt.attempts, receipt.added, receipt.unresolved), (2, 1, 25))
        self.assertIsNotNone(receipt.error)
        coverage = self.store.coverage("NVDA", date(2026, 10, 5), date(2026, 10, 5))
        self.assertEqual(coverage[1].status, "unchecked")

    def test_provider_retry_after_and_authentication_are_safe(self):
        self.fake.respond = lambda call: (
            httpx.Response(429, headers={"Retry-After": "9"})
            if len(self.fake.requests) == 1
            else httpx.Response(401, json={"message": "synthetic-token"})
        )
        with self.assertNoLogs("httpx", level="WARNING"):
            receipt = self.download(request(5, 5))
        self.assertEqual(self.fake.times, [0, 9])
        self.assertEqual((receipt.attempts, receipt.unresolved), (2, 26))
        self.assertIn("credential", receipt.error.lower())
        self.assertNotIn("synthetic-token", receipt.error)
        self.fake.respond = lambda call: httpx.Response(403, json={"message": "synthetic-token"})
        receipt = self.download(request(5, 5))
        self.assertEqual(receipt.attempts, 1)
        self.assertIn("SIP", receipt.error)
        self.assertNotIn("synthetic-token", receipt.error)

    def test_server_error_uses_bounded_exponential_retries(self):
        self.fake.respond = lambda call: httpx.Response(503, text="synthetic-token")
        receipt = self.download(request(5, 5))
        self.assertEqual(self.fake.times, [0, 1, 3, 7])
        self.assertEqual(receipt.attempts, 4)
        self.assertNotIn("synthetic-token", receipt.error)

    def test_rate_budget(self):
        for configured, expected in ((None, 180), (2, 2), (900, 180)):
            with self.subTest(configured=configured):
                clock = Clock()
                budget = RateBudget(configured, clock.monotonic, clock.sleep)
                times = []
                for _ in range(expected * 2 + 1):
                    budget.acquire()
                    times.append(clock.elapsed)
                self.assertEqual(times, [0] * expected + [60] * expected + [120])

    def test_lower_server_budget_and_reset_are_honored(self):
        first = True

        def respond(call):
            nonlocal first
            if first:
                first = False
                self.assertEqual(call.headers["Authorization"], "Bearer synthetic-token")
                return httpx.Response(200, json=page(token="a"), headers={"X-RateLimit-Limit": "1"})
            if call.url.params["page_token"] == "a":
                reset = int(self.clock.now().timestamp()) + 73
                return httpx.Response(429, headers={"X-RateLimit-Reset": str(reset)})
            raise AssertionError("Wrong token")

        self.fake.respond = respond
        submitted = request(5, 5)
        slots = eligible_slots(submitted.start, submitted.end, self.clock.now())
        window = plan(slots, {slot.timestamp_utc for slot in slots})[0]
        pages = self.alpaca.pages("NVDA", window)
        next(pages)
        with self.assertRaises(ProviderError):
            next(pages)
        self.assertEqual(self.fake.times[:3], [0, 60, 133])
