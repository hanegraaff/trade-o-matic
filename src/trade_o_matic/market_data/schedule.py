"""Eligibility for closed Binance.US Spot candles on UTC days."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

BAR_INTERVAL = timedelta(minutes=15)
DAY_BARS = timedelta(days=1) // BAR_INTERVAL
FIRST_DATE = date(2017, 1, 1)


@dataclass(frozen=True, slots=True)
class Slot:
    """A 15-minute candle slot identified by its opening time in UTC."""
    timestamp_utc: datetime

    @property
    def date_utc(self) -> date:
        """Return the UTC date on which the candle opens."""
        return self.timestamp_utc.date()

    @property
    def time_utc(self) -> time:
        """Return the candle's opening time of day in UTC."""
        return self.timestamp_utc.time()

    @property
    def day_bars(self) -> int:
        """Return the 96 candle slots in a full UTC day."""
        return DAY_BARS


def validate_range(start: date, end: date) -> None:
    """Raise ValueError for non-date inputs, reversed dates, or a start before 2017."""
    if type(start) is not date or type(end) is not date:
        raise ValueError("Enter valid start and end dates.")
    if start > end:
        raise ValueError("Start date must be on or before end date.")
    if start < FIRST_DATE:
        raise ValueError(f"Start date must be on or after {FIRST_DATE}.")


def eligible_slots(start: date, end: date, now: datetime) -> tuple[Slot, ...]:
    """Return closed 15-minute slots within the inclusive UTC date range.

    Use the supplied timezone-aware evaluation time. A slot is eligible as soon
    as its candle closes, and a future-only range returns an empty tuple.
    """
    validate_range(start, end)
    if now.utcoffset() is None:
        raise ValueError("The evaluation time must include a time zone.")

    first = datetime.combine(start, time.min, timezone.utc)
    closed = (now.astimezone(timezone.utc) - first) // BAR_INTERVAL
    requested = ((end - start).days + 1) * DAY_BARS
    return tuple(Slot(first + index * BAR_INTERVAL) for index in range(min(closed, requested)))
