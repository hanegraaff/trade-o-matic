"""Eligibility for closed Binance.US Spot candles on UTC days."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

BAR_INTERVAL = timedelta(minutes=15)
DAY_BARS = timedelta(days=1) // BAR_INTERVAL
FIRST_DATE = date(2017, 1, 1)


@dataclass(frozen=True, slots=True)
class Slot:
    timestamp_utc: datetime

    @property
    def date_utc(self) -> date:
        return self.timestamp_utc.date()

    @property
    def time_utc(self) -> time:
        return self.timestamp_utc.time()

    @property
    def day_bars(self) -> int:
        return DAY_BARS


def validate_range(start: date, end: date) -> None:
    if type(start) is not date or type(end) is not date:
        raise ValueError("Enter valid start and end dates.")
    if start > end:
        raise ValueError("Start date must be on or before end date.")
    if start < FIRST_DATE:
        raise ValueError(f"Start date must be on or after {FIRST_DATE}.")


def eligible_slots(start: date, end: date, now: datetime) -> tuple[Slot, ...]:
    validate_range(start, end)
    if now.utcoffset() is None:
        raise ValueError("The evaluation time must include a time zone.")

    first = datetime.combine(start, time.min, timezone.utc)
    closed = (now.astimezone(timezone.utc) - first) // BAR_INTERVAL
    requested = ((end - start).days + 1) * DAY_BARS
    return tuple(Slot(first + index * BAR_INTERVAL) for index in range(min(closed, requested)))
