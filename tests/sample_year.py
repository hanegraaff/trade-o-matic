"""Seed the roadmap's synthetic AAPL coverage using the real store."""

from datetime import date, datetime, timedelta, timezone

from fake_alpaca import fixture_sessions

from trade_o_matic.market_data.schedule import Slot
from trade_o_matic.market_data.store import Bar, Store

START = date(2025, 12, 1)
END = date(2026, 11, 30)
EVALUATED = datetime(2026, 12, 1, tzinfo=timezone.utc)
MISSING = {date(2026, 10, day) for day in (5, 6, 7)}
UNCHECKED = {datetime(2026, 11, 18, 15, minute, tzinfo=timezone.utc) for minute in (0, 15, 30)}
NO_BAR = datetime(2026, 11, 19, 15, tzinfo=timezone.utc)


def seed(store: Store, symbol: str = "AAPL", *, gaps: bool = True) -> None:
    """Store an independently generated year of candles with the specified gaps."""
    slots = [Slot(opens + timedelta(minutes=15 * index), day, count)
             for day, opens, count in fixture_sessions(START, END) for index in range(count)]
    store.register(symbol, START, END, slots, EVALUATED)
    store.save_page(
        symbol,
        [
            Bar(slot.timestamp_utc, "100", "102", "99", "101", 1234)
            for slot in slots
            if not gaps or (
                slot.session_date not in MISSING and slot.timestamp_utc not in UNCHECKED
                and slot.timestamp_utc != NO_BAR
            )
        ],
        {slot.timestamp_utc: slot for slot in slots},
        EVALUATED,
    )
    if gaps:
        store.finish_window(symbol, [NO_BAR], EVALUATED)
