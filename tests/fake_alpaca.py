"""Synthetic Alpaca responses independent of the equity planner."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import json

import httpx


NOW = datetime(2026, 12, 12, 18, tzinfo=timezone.utc)


@dataclass
class Clock:
    """Control wall-clock time and retry delays in synthetic exchange tests."""

    elapsed: float = 0
    reference: datetime = NOW

    def now(self):
        """Return the reference time plus time advanced by the test."""
        return self.reference + timedelta(seconds=self.elapsed)

    def monotonic(self):
        """Return the simulated elapsed seconds for request pacing."""
        return self.elapsed

    def sleep(self, seconds):
        """Advance the simulated clock by the requested seconds."""
        self.elapsed += seconds


EASTERN = ZoneInfo("America/New_York")
HOLIDAYS = frozenset(date.fromisoformat(day) for day in (
    "2025-12-25", "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03",
    "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
))
EARLY_DAYS = frozenset(date.fromisoformat(day) for day in ("2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"))


def fixture_sessions(start, end):
    """Yield independent test dates, opening instants and session sizes."""
    for index in range((end - start).days + 1):
        day = start + timedelta(days=index)
        if day.weekday() < 5 and day not in HOLIDAYS:
            opens = datetime.combine(day, time(9, 30), EASTERN).astimezone(timezone.utc)
            yield day, opens, 14 if day in EARLY_DAYS else 26


def bar(stamp):
    """Build a stock-bar response with a UTC timestamp and integer share volume."""
    return {"t": stamp.isoformat().replace("+00:00", "Z"), "o": 100.125,
            "h": 102, "l": 99, "c": 101, "v": 1234, "n": 10, "vw": 100.5}


def matching_rows(params):
    """Generate bars within the requested inclusive date-time bounds."""
    first, last = (datetime.fromisoformat(params[key]) for key in ("start", "end"))
    return [bar(stamp) for _, opens, count in fixture_sessions(first.date(), last.date())
            for index in range(count) if first <= (stamp := opens + timedelta(minutes=15 * index)) <= last]


def response(call, rows=None, token=None, *, headers=None):
    """Encode a stock-bars page, retaining the fixture's exact decimal price."""
    rows = matching_rows(call.url.params) if rows is None else rows
    return httpx.Response(200, headers=headers, content=json.dumps(
        {"bars": {call.url.params["symbols"]: rows}, "next_page_token": token}
    ).replace('"o": 100.125', '"o": 100.0000000000000001'))


class RecordingAlpaca:
    """Record requests and attempt times before returning synthetic responses."""
    def __init__(self, clock, respond=None):
        """Start an empty request log with a clock and optional response handler."""
        self.clock = clock
        self.respond = respond or self.complete
        self.requests = []
        self.times = []

    @staticmethod
    def complete(request):
        """Return a populated response for the requested candle page."""
        return response(request)

    def __call__(self, request):
        """Record the request and forward it to the fixture's response handler."""
        self.requests.append(request)
        self.times.append(self.clock.monotonic())
        return self.respond(request)


def serve_fixture(directory, port, evaluated=None, omit_once=None):
    """Serve the production UI with deterministic candle responses on loopback."""
    from pathlib import Path
    import sys

    app = Path(__file__).resolve().parents[1] / "apps" / "tape-deck"
    sys.path.insert(0, str(app if app.is_dir() else Path("/app/apps/tape-deck")))

    from main import run
    from trade_o_matic.market_data.alpaca import Alpaca
    from trade_o_matic.market_data.downloads import Downloads
    from trade_o_matic.market_data.store import Store

    requests = Path(directory) / "calls.jsonl"
    empty_returned = False
    omitted_open = int(omit_once) if omit_once is not None else None

    def respond(call):
        """Log request parameters and return the requested success or error fixture."""
        nonlocal empty_returned
        nonlocal omitted_open
        params = dict(call.url.params)
        with requests.open("a") as output:
            output.write(json.dumps(params) + "\n")
        if params["symbols"] == "FAIL":
            return httpx.Response(403)
        if params["symbols"] == "EMPTY" and not empty_returned:
            empty_returned = True
            return response(call, [])
        rows = matching_rows(params)
        if any(int(datetime.fromisoformat(row["t"]).timestamp() * 1000) == omitted_open for row in rows):
            rows = [row for row in rows if int(datetime.fromisoformat(row["t"]).timestamp() * 1000) != omitted_open]
            omitted_open = None
        return response(call, rows)

    clock = Clock(reference=datetime.fromisoformat(evaluated) if evaluated else NOW)
    provider = Alpaca("synthetic-data-token", transport=httpx.MockTransport(respond), now=clock.now,
                         monotonic=clock.monotonic, sleep=clock.sleep)
    run(Downloads(Store(Path(directory) / "equity-history.sqlite3"), provider, now=clock.now), port=port)


if __name__ == "__main__":
    import sys

    serve_fixture(sys.argv[1], int(sys.argv[2]), *sys.argv[3:])
