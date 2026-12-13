"""Regular XNYS sessions and delayed SIP bar eligibility."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars

EASTERN = ZoneInfo("America/New_York")
BAR_INTERVAL = timedelta(minutes=15)
FEED_DELAY = timedelta(minutes=15)
CALENDAR_VERSION = exchange_calendars.__version__
FIRST_DATE = date(1990, 1, 1)
LAST_DATE = date(2050, 12, 31)


@dataclass(frozen=True, slots=True)
class Slot:
    timestamp_utc: datetime
    session_date: date
    time_et: time
    session_bars: int


def validate_range(start: date, end: date) -> None:
    if type(start) is not date or type(end) is not date:
        raise ValueError("Enter valid start and end dates.")
    if start > end:
        raise ValueError("Start date must be on or before end date.")
    if start < FIRST_DATE or end > LAST_DATE:
        raise ValueError(f"Dates must be between {FIRST_DATE} and {LAST_DATE}.")


@lru_cache(maxsize=1)
def _calendar():
    return exchange_calendars.get_calendar("XNYS", start=str(FIRST_DATE), end=str(LAST_DATE))


def eligible_slots(start: date, end: date, now: datetime) -> tuple[Slot, ...]:
    validate_range(start, end)
    if now.utcoffset() is None:
        raise ValueError("The evaluation time must include a time zone.")
    latest_start = now.astimezone(timezone.utc) - FEED_DELAY - BAR_INTERVAL
    last_session = min(end, latest_start.astimezone(EASTERN).date())
    if start > last_session:
        return ()

    slots = []
    sessions = _calendar().schedule.loc[str(start):str(last_session), ["open", "close"]]
    for session, opens, closes in sessions.itertuples():
        timestamp = opens.to_pydatetime()
        close = closes.to_pydatetime()
        session_bars = (close - timestamp) // BAR_INTERVAL
        while timestamp + BAR_INTERVAL <= close and timestamp <= latest_start:
            slots.append(Slot(timestamp, session.date(), timestamp.astimezone(EASTERN).time(), session_bars))
            timestamp += BAR_INTERVAL
    return tuple(slots)
