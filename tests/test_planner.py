"""Verify UTC candle eligibility and how the planner groups missing intervals."""

from datetime import date, datetime, timezone
import unittest
from zoneinfo import ZoneInfo

from trade_o_matic.market_data.planner import plan
from trade_o_matic.market_data.schedule import eligible_slots


def day(value):
    """Parse an ISO date for a test range."""
    return date.fromisoformat(value)


def instant(value):
    """Parse an ISO timestamp and interpret it as UTC."""
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


NOW = instant("2026-12-12T18:00")


class PlannerTests(unittest.TestCase):
    """Check candle boundaries, UTC days, and request windows."""

    def test_utc_weekend(self):
        """Verify weekends and daylight saving transition dates retain 96 slots per UTC day."""
        slots = eligible_slots(day("2026-10-10"), day("2026-10-11"), NOW)
        self.assertEqual(len(slots), 192)
        self.assertEqual(slots[0].timestamp_utc, instant("2026-10-10T00:00"))
        self.assertEqual(slots[-1].timestamp_utc, instant("2026-10-11T23:45"))
        for transition in ("2026-03-08", "2026-11-01"):
            with self.subTest(transition=transition):
                slots = eligible_slots(day(transition), day(transition), NOW)
                self.assertEqual(len(slots), 96)
                self.assertEqual(slots[-1].time_utc.isoformat(), "23:45:00")
                self.assertEqual(slots[-1].day_bars, 96)

    def test_closed_candles_only(self):
        """Verify eligibility changes exactly at candle close and excludes future dates."""
        start = day("2026-10-05")
        now = instant("2026-10-05T10:00")
        slots = eligible_slots(start, start, now.astimezone(ZoneInfo("Asia/Tokyo")))
        self.assertEqual(len(slots), 40)
        self.assertEqual(slots[-1].timestamp_utc, instant("2026-10-05T09:45"))
        self.assertEqual(eligible_slots(day("2026-10-06"), day("2026-10-07"), now), ())
        self.assertEqual(eligible_slots(start, start, instant("2026-10-05T00:14:59.999999")), ())
        self.assertEqual(len(eligible_slots(start, start, instant("2026-10-05T00:15"))), 1)

    def test_midnight_and_skipped_slots(self):
        """Verify midnight does not split adjacent targets while a skipped slot does."""
        slots = eligible_slots(day("2026-10-10"), day("2026-10-11"), NOW)
        targets = {slots[95].timestamp_utc, slots[96].timestamp_utc}
        windows = plan(slots, targets)
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0].start, instant("2026-10-10T23:45"))
        self.assertEqual(windows[0].end, instant("2026-10-11T00:14:59.999"))
        self.assertEqual(windows[0].targets, targets)
        self.assertEqual(len(plan(slots, {slots[95].timestamp_utc, slots[97].timestamp_utc})), 2)
        self.assertEqual(plan(slots, set()), [])

    def test_invalid_dates_are_rejected(self):
        """Verify invalid dates and a naive evaluation time are rejected."""
        for start, end in (
            (day("2026-10-06"), day("2026-10-05")),
            ("2026-02-30", day("2026-10-05")),
            (day("2016-12-31"), day("2026-10-05")),
        ):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                eligible_slots(start, end, NOW)
        with self.assertRaises(ValueError):
            eligible_slots(day("2026-10-10"), day("2026-10-11"), datetime(2026, 12, 12))
