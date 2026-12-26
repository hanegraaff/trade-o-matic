"""Exercise the notebook report through real synthetic simulation runs."""

from datetime import time
from decimal import Decimal, localcontext
import re

from playwright.sync_api import sync_playwright

from test_simulation_prices import SavedHistory
from trade_o_matic.simulation import Simulation
from trade_o_matic.simulation.reporting import performance_report


def render(sim):
    """Render a strategy whose description contains untrusted notebook text."""
    return performance_report(sim, title="Opening test", entry="Second close > first",
                              size="10 shares", exit="Timed exit <script>alert(1)</script>")


class ReportTests(SavedHistory):
    """Verify reporting never alters a simulation or claims incomplete results."""

    def test_bottom_line(self):
        """Reconcile both price paths, execution timing, metadata and detached output."""
        self.save(prices={7: "110"}, end="2026-10-06")
        sim = Simulation(self.read(end="2026-10-06"), cash=10000, cost_bps=10)
        for i, step in enumerate(sim.replay()):
            if i == 3:
                sim.buy("XYZ", shares=10, reason="First & second")
            if i == 6:
                sim.sell("XYZ", reason="Time")
        before = sim.show_trades().to_csv()
        with localcontext() as context:
            context.prec = 3
            report = render(sim)
        html = report._repr_html_()
        self.assertEqual(before, sim.show_trades().to_csv())
        self.assertEqual(sim.cash, Decimal("10097.90"))
        # The inline and portable copies need independent radio groups.
        namespace = r"tom[0-9a-f]{32}"
        self.assertIn(re.sub(namespace, "report", html),
                      re.sub(namespace, "report", report.to_html()))
        self.assertNotIn("<script>", html)
        for token in ("+$97.90", "+0.98%", "$2.10", "$100.00", "$10,097.90",
                      "10:15", "10:30", "11:00", "11:15", "First &amp; second",
                      "2026-10-06", sim.run_id, "&lt;script&gt;"):
            self.assertIn(token, html)
        self.assertLess(html.index("+$97.90"), html.index("Second close"))
        self.assertEqual(html.count("data-fill-id="), 2)
        self.assertIn('data-shares="0,10,0"', html)

    def test_rejected_and_idle(self):
        """Explain empty runs, including rejections, without phantom trades."""
        self.save()
        sim = Simulation(self.read(), cash=1, cost_bps=0)
        clock = sim.replay()
        next(clock)
        sim.buy("XYZ", shares=1)
        with self.assertRaises(RuntimeError):
            render(sim)
        list(clock)
        html = render(sim)._repr_html_()
        self.assertIn("Insufficient cash", html)
        self.assertNotIn("data-fill-id=", html)
        self.assertIn("No closed trades", html)
        self.assertIn('data-shares="0"', html)
        empty = Simulation(self.read(start="2026-11-26", end="2026-11-26"), cash=1, cost_bps=0)
        list(empty.replay())
        self.assertIn("No sessions", render(empty)._repr_html_())
        with self.assertRaises(ValueError):
            performance_report(sim, title="A", entry="  ", size="1", exit="Close")

    def test_multiple_matches(self):
        """Plot each actual execution once when a sale spans lots and exits overlap."""
        self.save(prices={25: "99.999"})
        sim = Simulation(self.read(), cash=2000, cost_bps=0)
        for i, step in enumerate(sim.replay()):
            if i in (0, 1):
                sim.buy("XYZ", shares=5)
            if step.time == time(15, 30):
                sim.sell("XYZ", shares=7)
        html = render(sim)._repr_html_()
        self.assertEqual(html.count("data-fill-id="), 4)
        self.assertEqual(html.count('type="radio"'), 3)
        self.assertIn('data-shares="0,5,10,3,0"', html)
        self.assertIn("Session end", html)
        self.assertIn("99.999", html)
        self.assertIn("-$0.01", html)


class ReportBrowserTests(SavedHistory):
    """Inspect the rendered offline report with a browser and no JavaScript."""

    def test_select_and_resize(self):
        """Select by mouse or keyboard, keep charts aligned and avoid page overflow."""
        self.save()
        self.save("DEF", prices={3: "98"})
        sim = Simulation(self.read("XYZ", "DEF"), cash=2000, cost_bps=0)
        for index, step in enumerate(sim.replay()):
            if index == 0:
                sim.buy("XYZ", shares=2)
                sim.buy("DEF", shares=3)
            if index == 2:
                sim.sell("XYZ")
                sim.sell("DEF")
        with sync_playwright() as driver:
            browser = driver.chromium.launch()
            page = browser.new_page(java_script_enabled=False)
            page.set_content(render(sim).to_html())
            choices = page.get_by_role("radio")
            self.assertEqual(choices.count(), 2)
            chart = page.locator("[data-session]:visible")
            self.assertEqual(chart.count(), 1)
            self.assertIn("XYZ", chart.inner_text())
            choices.last.check()
            self.assertIn("DEF", chart.inner_text())
            self.assertIn("-$6.00", page.locator("table").first.inner_text())
            choices.last.press("ArrowUp")
            self.assertIn("XYZ", chart.inner_text())
            page.set_viewport_size({"width": 375, "height": 760})
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 375)
            overview = page.locator(".panel").first
            self.assertTrue(overview.evaluate("el => [...el.querySelectorAll('svg')].every(s => s.clientWidth <= el.clientWidth)"))
            browser.close()
