"""Verify delayed U.S. equity session eligibility and request windows."""

from collections import Counter
from datetime import date, datetime, timezone
import unittest

from trade_o_matic.market_data.planner import plan
from trade_o_matic.market_data.schedule import eligible_slots, validate_range


class PlannerTests(unittest.TestCase):
    """Exercise the actual XNYS calendar and missing-slot planner."""

    def test_holiday_weekend_and_early_close(self):
        """Expect regular, closed and shortened sessions over Thanksgiving."""
        slots = eligible_slots(date(2026, 11, 25), date(2026, 11, 30),
                               datetime(2026, 12, 1, tzinfo=timezone.utc))
        self.assertEqual(len(slots), 66)
        self.assertEqual(Counter(slot.session_date.isoformat() for slot in slots),
                         {"2026-11-25": 26, "2026-11-27": 14, "2026-11-30": 26})
        friday = [slot for slot in slots if slot.session_date.day == 27]
        self.assertEqual(friday[-1].timestamp_utc, datetime(2026, 11, 27, 17, 45, tzinfo=timezone.utc))
        self.assertEqual(friday[-1].day_bars, 14)

    def test_delayed_closed_bars(self):
        """Only bars fully closed and delayed by 15 minutes are eligible."""
        day = date(2026, 10, 5)
        before = datetime(2026, 10, 5, 13, 59, 59, tzinfo=timezone.utc)
        at = datetime(2026, 10, 5, 14, 0, tzinfo=timezone.utc)
        self.assertEqual(eligible_slots(day, day, before), ())
        slots = eligible_slots(day, day, at)
        self.assertEqual(len(slots), 1)
        self.assertEqual(slots[0].timestamp_utc, datetime(2026, 10, 5, 13, 30, tzinfo=timezone.utc))
        self.assertEqual(slots[0].day_bars, 26)

    def test_daylight_saving(self):
        """March session opens shift in UTC while session length stays fixed."""
        slots = eligible_slots(date(2026, 3, 6), date(2026, 3, 9),
                               datetime(2026, 3, 10, tzinfo=timezone.utc))
        self.assertEqual(len(slots), 52)
        self.assertEqual(slots[0].timestamp_utc, datetime(2026, 3, 6, 14, 30, tzinfo=timezone.utc))
        self.assertEqual(slots[26].timestamp_utc, datetime(2026, 3, 9, 13, 30, tzinfo=timezone.utc))

    def test_windows_cross_closed_sessions_but_not_unselected_slots(self):
        """Batch trading-session neighbors and split at an existing target gap."""
        slots = eligible_slots(date(2026, 10, 9), date(2026, 10, 13),
                               datetime(2026, 10, 14, tzinfo=timezone.utc))
        targets = {slot.timestamp_utc for slot in slots}
        self.assertEqual(len(plan(slots, targets)), 1)
        targets.remove(slots[26].timestamp_utc)
        first, second = plan(slots, targets)
        self.assertEqual(first.end, datetime(2026, 10, 9, 19, 45, tzinfo=timezone.utc))
        self.assertEqual(second.start, datetime(2026, 10, 12, 13, 45, tzinfo=timezone.utc))

    def test_invalid_dates_are_rejected(self):
        """Reject inverted, out-of-range or non-date values and a naive clock."""
        day = date(2026, 10, 5)
        for first, last in ((day, date(2026, 10, 4)), (date(1989, 1, 1), day),
                            (day, date(2051, 1, 1)), ("2026-10-05", day)):
            with self.subTest(first=first, last=last), self.assertRaises(ValueError):
                validate_range(first, last)
        with self.assertRaises(ValueError):
            eligible_slots(day, day, datetime(2026, 10, 5))
