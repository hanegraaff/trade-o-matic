from datetime import date, datetime, timezone
import unittest

from trade_o_matic.market_data.planner import plan
from trade_o_matic.market_data.schedule import eligible_slots


def day(value):
    return date.fromisoformat(value)


def instant(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


NOW = instant("2026-12-12T18:00")


class PlannerTests(unittest.TestCase):
    def test_plan_excludes_stored_and_closed(self):
        slots = eligible_slots(day("2026-10-06"), day("2026-10-11"), NOW)
        targets = {slot.timestamp_utc for slot in slots[52:]}
        self.assertEqual(len(targets), 52)
        windows = plan(slots, targets)
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0].start, instant("2026-10-08T13:30"))
        self.assertEqual(windows[0].end, instant("2026-10-09T19:59:59.999999"))
        self.assertEqual(windows[0].targets, targets)
        self.assertEqual(eligible_slots(day("2026-10-10"), day("2026-10-11"), NOW), ())

    def test_dst_and_short_day(self):
        slots = eligible_slots(day("2026-03-06"), day("2026-03-09"), NOW)
        self.assertEqual(slots[0].timestamp_utc, instant("2026-03-06T14:30"))
        self.assertEqual(slots[26].timestamp_utc, instant("2026-03-09T13:30"))
        self.assertEqual(eligible_slots(day("2026-11-26"), day("2026-11-26"), NOW), ())
        slots = eligible_slots(day("2026-11-27"), day("2026-11-27"), NOW)
        self.assertEqual(len(slots), 14)
        self.assertEqual(slots[-1].time_et.isoformat(), "12:45:00")
        self.assertEqual(slots[-1].session_bars, 14)

    def test_feed_delay_applies_to_bar_end(self):
        slots = eligible_slots(day("2026-10-05"), day("2026-10-05"), instant("2026-10-05T14:00"))
        self.assertEqual([slot.timestamp_utc for slot in slots], [instant("2026-10-05T13:30")])
        self.assertEqual(slots[0].session_bars, 26)

    def test_overnight_and_weekend_are_adjacent_but_skipped_slots_split_windows(self):
        slots = eligible_slots(day("2026-03-06"), day("2026-03-09"), NOW)
        self.assertEqual(len(plan(slots, {slots[25].timestamp_utc, slots[26].timestamp_utc})), 1)
        self.assertEqual(len(plan(slots, {slots[25].timestamp_utc, slots[27].timestamp_utc})), 2)
        self.assertEqual(plan(slots, set()), [])

    def test_invalid_dates_are_rejected(self):
        for start, end in (
            (day("2026-10-06"), day("2026-10-05")),
            ("2026-02-30", day("2026-10-05")),
            (day("1800-01-01"), day("2026-10-05")),
        ):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                eligible_slots(start, end, NOW)
