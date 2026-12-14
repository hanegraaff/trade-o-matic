"""Synthetic exchange responses independent of the candle planner."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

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
        return self.elapsed

    def sleep(self, seconds):
        self.elapsed += seconds


def bar(open_time):
    return [
        open_time, "100.0000000000000001", "102.00", "99.00", "101.00", "0.00000001",
        open_time + 899_999, "0.00000101", 1, "0.00000001", "0.00000101", "0",
    ]


def matching_rows(params):
    start = int(params["startTime"])
    end = int(params["endTime"])
    return [bar(stamp) for stamp in range(start, end + 1, 900_000)][:int(params["limit"])]


class RecordingBinanceUS:
    def __init__(self, clock, respond=None):
        self.clock = clock
        self.respond = respond or self.complete
        self.requests = []
        self.times = []

    @staticmethod
    def complete(request):
        return httpx.Response(200, json=matching_rows(request.url.params))

    def __call__(self, request):
        self.requests.append(request)
        self.times.append(self.clock.monotonic())
        return self.respond(request)


def serve_fixture(directory, port, evaluated=None, omit_once=None):
    """Serve the production UI with deterministic candle responses on loopback."""
    import json
    from pathlib import Path
    import sys

    app = Path(__file__).resolve().parents[1] / "apps" / "tape-deck"
    sys.path.insert(0, str(app if app.is_dir() else Path("/app/apps/tape-deck")))

    from main import run
    from trade_o_matic.market_data.binance_us import BinanceUS
    from trade_o_matic.market_data.downloads import Downloads
    from trade_o_matic.market_data.store import Store

    requests = Path(directory) / "calls.jsonl"
    empty_returned = False
    omitted_open = int(omit_once) if omit_once is not None else None

    def respond(call):
        nonlocal empty_returned
        nonlocal omitted_open
        params = dict(call.url.params)
        with requests.open("a") as output:
            output.write(json.dumps(params) + "\n")
        if params["symbol"] == "FAIL":
            return httpx.Response(403)
        if params["symbol"] == "EMPTY" and not empty_returned:
            empty_returned = True
            return httpx.Response(200, json=[])
        rows = matching_rows(params)
        if any(row[0] == omitted_open for row in rows):
            rows = [row for row in rows if row[0] != omitted_open]
            omitted_open = None
        return httpx.Response(200, json=rows)

    clock = Clock(reference=datetime.fromisoformat(evaluated) if evaluated else NOW)
    provider = BinanceUS(transport=httpx.MockTransport(respond), now=clock.now,
                         monotonic=clock.monotonic, sleep=clock.sleep)
    run(Downloads(Store(Path(directory) / "binance-us-spot.sqlite3"), provider, now=clock.now), port=port)


if __name__ == "__main__":
    import sys

    serve_fixture(sys.argv[1], int(sys.argv[2]), *sys.argv[3:])
