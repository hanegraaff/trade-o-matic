"""Seed the roadmap's synthetic BTCUSD coverage using the real store."""

from datetime import date, datetime, timedelta, timezone

from trade_o_matic.market_data.schedule import Slot
from trade_o_matic.market_data.store import Bar, Store

START = date(2025, 12, 1)
END = date(2026, 11, 30)
EVALUATED = datetime(2026, 12, 1, tzinfo=timezone.utc)
MISSING = {date(2026, 10, day) for day in (5, 6, 7)}
UNCHECKED = {datetime(2026, 11, 18, 10, minute, tzinfo=timezone.utc) for minute in (0, 15, 30)}
NO_BAR = datetime(2026, 11, 19, 13, tzinfo=timezone.utc)


def seed(store: Store, symbol: str = "BTCUSD", *, gaps: bool = True) -> None:
    """Store an independently generated year of candles with the specified gaps."""
    first = datetime(2025, 12, 1, tzinfo=timezone.utc)
    slots = [Slot(first + timedelta(minutes=15 * index)) for index in range(35_040)]
    store.register(symbol, START, END, slots, EVALUATED)
    store.save_page(
        symbol,
        [
            Bar(slot.timestamp_utc, "100", "102", "99", "101", "0.000001")
            for slot in slots
            if not gaps or (
                slot.date_utc not in MISSING and slot.timestamp_utc not in UNCHECKED
                and slot.timestamp_utc != NO_BAR
            )
        ],
        {slot.timestamp_utc: slot for slot in slots},
        EVALUATED,
    )
    if gaps:
        store.finish_window(symbol, [NO_BAR], EVALUATED)
