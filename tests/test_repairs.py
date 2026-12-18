"""Drive calendar gap downloads through the production browser and request planner."""

from datetime import date, datetime

from playwright.sync_api import expect

from sample_year import END, EVALUATED, NO_BAR, START, seed
from test_first_run import BrowserHarness
from trade_o_matic.market_data.store import Store


class RepairBrowserTests(BrowserHarness):
    """Verify selected days, grouped ranges and visible years against the synthetic exchange."""

    def test_fill_all_gaps_repairs_only_the_displayed_pair_and_year(self):
        """Log exactly three gap windows and retry the remaining absence only on demand."""
        store = Store(self.database)
        seed(store)
        seed(store, "MSFT")
        older = date(2025, 11, 28)
        store.register("AAPL", older, END, (), EVALUATED)
        store.refresh_coverage(EVALUATED)
        older_before = store.coverage("AAPL", older, older)
        self.assertEqual(len(older_before), 14)
        other_pair_before = store.coverage("MSFT", START, END)
        stamp = int(NO_BAR.timestamp()) * 1000
        page = self._boot(EVALUATED.isoformat(), str(stamp))

        start = page.get_by_label("Start date (ET)", exact=True)
        end = page.get_by_label("End date (ET)", exact=True)
        start.fill("2026-10-01")
        end.fill("2026-10-02")
        page.get_by_role("button", name="2026-10-01, Complete, 26 of 26 due", exact=True).click()
        expect(page.get_by_role("button", name="Download 1 day", exact=True)).to_be_disabled()
        fill = page.get_by_role("button", name="Fill all gaps", exact=True)
        expect(fill).to_be_enabled()
        fill.click()

        result = page.get_by_role("status", name="Download result")
        expect(result).to_contain_text("81 bars added")
        expect(result).to_contain_text("3 request windows · 3 HTTP attempts")
        coverage = page.get_by_role("region", name="Bar coverage")
        expect(coverage).to_contain_text("6,501 of 6,502 bars")
        expect(coverage).to_contain_text("Complete 250")
        expect(coverage).to_contain_text("Partial 1")
        expect(coverage).to_contain_text("Missing 0")
        remaining = page.get_by_role("region", name="Missing dates", exact=True)
        expect(remaining.get_by_role("listitem")).to_have_count(1)
        expect(remaining.get_by_role("button", name="2026-11-19, 1 missing bar")).to_be_visible()
        gaps = page.get_by_role("region", name="Days with gaps")
        expect(gaps.get_by_role("listitem")).to_have_count(1)
        expect(gaps.get_by_role("button", name="2026-11-19", exact=False)).to_be_visible()
        expect(start).to_be_enabled()
        expect(start).to_have_value("2026-10-01")
        expect(end).to_have_value("2026-10-02")

        calls = self._recorded()
        self.assertEqual(
            [(call["symbols"], call["start"], call["end"]) for call in calls],
            [
                ("AAPL", "2026-10-05T13:30:00.000000Z", "2026-10-07T19:45:00.000000Z"),
                ("AAPL", "2026-11-18T15:00:00.000000Z", "2026-11-18T15:30:00.000000Z"),
                ("AAPL", "2026-11-19T15:00:00.000000Z", "2026-11-19T15:00:00.000000Z"),
            ],
        )
        self.assertEqual(store.coverage("AAPL", older, older), older_before)
        self.assertEqual(store.coverage("MSFT", START, END), other_pair_before)
        unresolved = [row for row in store.coverage("AAPL", START, END) if row.status != "stored"]
        self.assertEqual([(row.slot.timestamp_utc, row.status) for row in unresolved], [(NO_BAR, "no_bar")])

        self._submit(page, str(START), str(END))
        expect(result).to_contain_text("0 request windows · 0 HTTP attempts")
        self.assertEqual(self._recorded(), calls)

        fill.click()
        expect(result).to_contain_text("1 bar added")
        expect(result).to_contain_text("1 request windows · 1 HTTP attempts")
        expect(coverage).to_contain_text("6,502 of 6,502 bars")
        expect(remaining).to_have_count(0)
        expect(gaps).to_contain_text("No gaps in this window.")
        expect(fill).to_be_disabled()
        calls = self._recorded()
        self.assertEqual(len(calls), 4)
        self.assertEqual((calls[-1]["symbols"], calls[-1]["start"], calls[-1]["end"]),
                         ("AAPL", "2026-11-19T15:00:00.000000Z", "2026-11-19T15:00:00.000000Z"))

    def test_noncontiguous_selection(self):
        """Toggle days, restore the draft, and repair only the two selected dates."""
        seed(Store(self.database))
        page = self._boot()
        start = page.get_by_label("Start date (ET)", exact=True)
        end = page.get_by_label("End date (ET)", exact=True)
        start.fill("2026-10-01")
        end.fill("2026-10-11")
        days = [page.get_by_role("button", name=f"2026-10-0{day}, Missing, 0 of 26 due") for day in (5, 6, 7)]
        days[0].click()
        expect(page.get_by_role("button", name="Download 1 day", exact=True)).to_be_enabled()
        expect(start).to_be_disabled()
        expect(end).to_be_disabled()
        days[0].click()
        expect(start).to_be_enabled()
        expect(end).to_be_enabled()
        expect(start).to_have_value("2026-10-01")
        expect(end).to_have_value("2026-10-11")

        for day in days:
            day.click()
        expect(page.get_by_role("button", name="Download 3 days")).to_be_visible()
        days[1].click()
        expect(days[1]).to_have_attribute("aria-pressed", "false")
        expect(days[2]).to_have_attribute("aria-pressed", "true")
        self.assertEqual(self._recorded(), [])
        page.get_by_role("button", name="Download 2 days").click()
        expect(page.get_by_role("status", name="Download result")).to_contain_text("52 bars added")
        expect(days[1]).to_be_visible()
        expect(start).to_have_value("2026-10-01")
        expect(end).to_have_value("2026-10-11")
        self.assertEqual(
            [(row["start"], row["end"]) for row in self._recorded()],
            [("2026-10-05T13:30:00.000000Z", "2026-10-05T19:45:00.000000Z"),
             ("2026-10-07T13:30:00.000000Z", "2026-10-07T19:45:00.000000Z")],
        )

    def test_grouped_range_populates_picker_and_repairs_checked_gap(self):
        """Populate an editable range from a row, including one previously checked slot."""
        seed(Store(self.database))
        page = self._boot()
        gaps = page.get_by_role("region", name="Days with gaps")
        start = page.get_by_label("Start date (ET)", exact=True)
        end = page.get_by_label("End date (ET)", exact=True)
        page.get_by_role("button", name="2026-10-07, Missing, 0 of 26 due").click()
        gaps.get_by_role("button", name="2026-10-05 to 2026-10-07", exact=False).click()
        expect(start).to_be_enabled()
        expect(end).to_be_enabled()
        expect(start).to_have_value("2026-10-05")
        expect(end).to_have_value("2026-10-07")
        expect(page.get_by_role("button", name="View first day")).to_have_count(0)
        self.assertEqual(self._recorded(), [])
        page.get_by_role("button", name="Download range", exact=True).click()
        expect(page.get_by_role("status", name="Download result")).to_contain_text("78 bars added")
        self.assertEqual(len(self._recorded()), 1)

        self._submit(page, "2026-11-19", "2026-11-19")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("0 HTTP attempts")
        gaps.get_by_role("button", name="2026-11-19", exact=False).click()
        page.get_by_role("button", name="2026-11-18, Partial, 23 of 26 due").click()
        page.get_by_role("button", name="Download 1 day", exact=True).click()
        expect(page.get_by_role("status", name="Download result")).to_contain_text("3 bars added")
        expect(start).to_have_value("2026-11-19")
        expect(end).to_have_value("2026-11-19")
        page.get_by_role("button", name="Download range", exact=True).click()
        expect(page.get_by_role("status", name="Download result")).to_contain_text("1 bar added")
        self.assertEqual(len(self._recorded()), 3)
        row = self._recorded()[-1]
        self.assertEqual((row["start"], row["end"]), ("2026-11-19T15:00:00.000000Z", "2026-11-19T15:00:00.000000Z"))

    def test_loaded_gap_range_can_retry_after_empty_response(self):
        """Keep explicit retry enabled when the exchange still has no remaining candle."""
        seed(Store(self.database), "EMPTY")
        page = self._boot()
        gaps = page.get_by_role("region", name="Days with gaps")
        gaps.get_by_role("button", name="2026-11-19", exact=False).click()
        download = page.get_by_role("button", name="Download range", exact=True)
        result = page.get_by_role("status", name="Download result")
        download.click()
        expect(result).to_contain_text("0 bars added")
        expect(result).to_contain_text("1 HTTP attempts")
        download.click()
        expect(result).to_contain_text("1 bar added")
        self.assertEqual(len(self._recorded()), 2)

    def test_first_ten_gap_dates(self):
        """List the earliest ten dates, including gaps between non-overlapping downloads."""
        page = self._boot()
        self._submit(page, "2026-10-01", "2026-10-01", pair="AAPL")
        expect(page.get_by_role("region", name="Bar coverage")).to_be_visible()
        self._submit(page, "2026-10-16", "2026-10-16")
        missing = page.get_by_role("region", name="Missing dates", exact=True)
        expect(missing.get_by_role("listitem")).to_have_count(10)
        expect(missing.get_by_role("heading")).to_have_count(0)
        expect(missing.get_by_text("...", exact=True)).to_have_count(0)

        self._submit(page, "2026-10-20", "2026-10-20")
        expect(missing.get_by_role("img", name="More missing dates")).to_have_text("...")
        expect(missing.get_by_role("listitem")).to_have_count(10)
        self.assertEqual(
            [item.get_attribute("aria-label").split(",")[0] for item in missing.get_by_role("button").all()],
            [f"2026-10-{day:02d}" for day in (2, 5, 6, 7, 8, 9, 12, 13, 14, 15)],
        )
        self.assertEqual(len(self._recorded()), 3)
        missing.get_by_role("button", name="2026-10-02", exact=False).click()
        expect(page.get_by_role("button", name="Download 1 day", exact=True)).to_be_enabled()
        self.assertEqual(len(self._recorded()), 3)
