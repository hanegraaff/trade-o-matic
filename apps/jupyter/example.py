"""Build a synthetic teaching database in the image, separate from saved prices."""

from datetime import date, datetime, timezone
from pathlib import Path

from trade_o_matic.market_data.schedule import eligible_slots
from trade_o_matic.market_data.store import Bar, Store


def build_example():
    """Write two complete XYZ sessions with one rising morning and one idle day."""
    first, last = date(2026, 10, 5), date(2026, 10, 6)
    now = datetime(2026, 10, 7, tzinfo=timezone.utc)
    slots = eligible_slots(first, last, now)
    store = Store(Path(__file__).with_name("example.sqlite3"))
    store.register("XYZ", first, last, slots, now)
    closes = [99, 100, 101, 100, 105, 107, 110, 109, 108, 109, 107, 108, 106,
              104, 105, 107, 108, 107, 106, 104, 103, 105, 104, 103, 102, 101]
    bars = []
    opening = 98
    for slot, close in zip(slots, closes + [101] * 26, strict=True):
        high, low = max(opening, close) + 1, min(opening, close) - 1
        bars.append(Bar(slot.timestamp_utc, str(opening), str(high), str(low), str(close), 500))
        opening = close
    store.save_page("XYZ", bars, {s.timestamp_utc: s for s in slots}, now)


if __name__ == "__main__":
    build_example()
