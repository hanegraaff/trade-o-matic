"""Synthetic provider fixtures independent of the exchange calendar and planner."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import httpx

NOW = datetime(2026, 12, 12, 18, tzinfo=timezone.utc)


@dataclass
class Clock:
    elapsed: float = 0

    def now(self):
        return NOW + timedelta(seconds=self.elapsed)

    def monotonic(self):
        return self.elapsed

    def sleep(self, seconds):
        self.elapsed += seconds


def bar(timestamp, price=100):
    return {
        "t": timestamp.isoformat().replace("+00:00", "Z"),
        "o": price,
        "h": price + 2,
        "l": price - 1,
        "c": price + 1,
        "v": 500,
        "n": 6,
        "vw": price + 0.5,
    }


def october_bars():
    return [
        bar(datetime.combine(date(2026, 10, day), datetime.min.time(), tzinfo=timezone.utc)
            + timedelta(hours=13, minutes=30 + 15 * index))
        for day in range(5, 10)
        for index in range(26)
    ]


def page(rows=(), token=None, symbol="NVDA"):
    return {"bars": {symbol: list(rows)}, "next_page_token": token}


def matching_rows(params):
    start = datetime.fromisoformat(params["start"])
    end = datetime.fromisoformat(params["end"])
    return [row for row in october_bars() if start <= datetime.fromisoformat(row["t"]) <= end]


class RecordingAlpaca:
    def __init__(self, clock, respond=None):
        self.clock = clock
        self.respond = respond or (lambda request: httpx.Response(200, json=page(matching_rows(request.url.params))))
        self.requests = []
        self.times = []

    def __call__(self, request):
        self.requests.append(request)
        self.times.append(self.clock.monotonic())
        return self.respond(request)


def serve_fixture(directory, port):
    import json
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

    def respond(call):
        nonlocal empty_returned
        params = dict(call.url.params)
        with requests.open("a") as output:
            output.write(json.dumps(params) + "\n")
        symbol = params["symbols"]
        if symbol == "FAIL":
            return httpx.Response(401, json={"message": "synthetic-token"})
        if symbol == "EMPTY" and not empty_returned:
            empty_returned = True
            return httpx.Response(200, json=page(symbol=symbol))
        return httpx.Response(200, json=page(matching_rows(params), symbol=symbol))

    clock = Clock()
    alpaca = Alpaca("synthetic-token", transport=httpx.MockTransport(respond), now=clock.now,
                    monotonic=clock.monotonic, sleep=clock.sleep)
    run(Downloads(Store(Path(directory) / "prices.sqlite3"), alpaca, now=clock.now), port=port)


if __name__ == "__main__":
    import sys

    serve_fixture(sys.argv[1], int(sys.argv[2]))
