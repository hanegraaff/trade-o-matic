"""Regular U.S. equity sessions and delayed historical bar eligibility."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars

EASTERN = ZoneInfo("America/New_York")
BAR_INTERVAL = timedelta(minutes=15)
FEED_DELAY = timedelta(minutes=15)
FIRST_DATE = date(1990, 1, 1)
LAST_DATE = date(2050, 12, 31)


@dataclass(frozen=True, slots=True)
class Session:
    """A scheduled trading date with UTC open and close instants."""

    date: date
    opens: datetime
    closes: datetime

    @property
    def day_bars(self) -> int:
        """Return the number of complete intervals in the scheduled session."""
        return (self.closes - self.opens) // BAR_INTERVAL

    def due_bars(self, now: datetime) -> int:
        """Count scheduled intervals available after the feed delay."""
        return max(0, min(self.day_bars, (now - FEED_DELAY - self.opens) // BAR_INTERVAL))


@dataclass(frozen=True, slots=True)
class Slot:
    """An eligible 15-minute bar start and its session's full expected count."""

    timestamp_utc: datetime
    session_date: date
    day_bars: int

    @property
    def time_utc(self) -> time:
        """Return the UTC time on which the bar opens."""
        return self.timestamp_utc.time()


def validate_range(start: date, end: date) -> None:
    """Reject invalid, reversed or unsupported calendar dates."""
    if type(start) is not date or type(end) is not date:
        raise ValueError("Enter valid start and end dates.")
    if start > end:
        raise ValueError("Start date must be on or before end date.")
    if start < FIRST_DATE or end > LAST_DATE:
        raise ValueError(f"Dates must be between {FIRST_DATE} and {LAST_DATE}.")


@lru_cache(maxsize=1)
def _calendar():
    """Load the pinned offline NYSE calendar once."""
    return exchange_calendars.get_calendar("XNYS", start=str(FIRST_DATE), end=str(LAST_DATE))


def sessions(start: date, end: date) -> tuple[Session, ...]:
    """Return regular trading sessions in the inclusive New York date range."""
    validate_range(start, end)
    rows = _calendar().schedule.loc[str(start):str(end), ["open", "close"]]
    return tuple(Session(day.date(), opens.to_pydatetime(), closes.to_pydatetime())
                 for day, opens, closes in rows.itertuples())


def eligible_slots(start: date, end: date, now: datetime) -> tuple[Slot, ...]:
    """Return only closed and delayed regular-session bars for the requested dates."""
    validate_range(start, end)
    if now.utcoffset() is None:
        raise ValueError("The evaluation time must include a time zone.")
    now = now.astimezone(timezone.utc)
    last = min(end, now.astimezone(EASTERN).date())
    if last < start:
        return ()
    return tuple(
        Slot(session.opens + index * BAR_INTERVAL, session.date, session.day_bars)
        for session in sessions(start, last)
        for index in range(session.due_bars(now))
    )
