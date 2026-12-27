"""Check published information, order lifecycle and independent cash arithmetic."""

from datetime import time
from decimal import Decimal as D, localcontext

from test_simulation_prices import DAY, SavedHistory
from trade_o_matic.simulation import Simulation


class ReplayTests(SavedHistory):
    """Drive the public notebook API with fixed market sessions."""

    def test_round_trip(self):
        """Delay bars and fills, mark at observation time and reconcile both days."""
        self.save(prices={0: "99", 3: "90", 4: ("100", "105", "100", "105"), 7: "110"},
                  end="2026-10-06")
        sim = Simulation(self.read(end="2026-10-06"), cash="10000", cost_bps=10)
        columns = sim.show_positions().columns.tolist()
        for i, step in enumerate(sim.replay()):
            history = step.bars("XYZ", count=2)
            if i == 2:
                first = step
                self.assertEqual([b.close for b in history], [99])
            if i == 3:
                self.assertEqual(step.time, time(10, 15))
                self.assertGreater(history[1].close, history[0].close)
                self.assertEqual(history[-1].available_at, step.at)
                request = sim.buy("XYZ", shares=10, reason="rise")
                self.assertEqual(sim.pending[0].request_id, request)
                self.assertTrue(sim.show_fills().empty)
            if i in (4, 5):
                self.assertEqual(sim.cash, 8999)
                self.assertEqual(sim.position("XYZ").mark, 100)
                self.assertEqual(sim.show_pnl().iloc[0].equity, 9999)
            if i == 6:
                self.assertEqual(sim.position("XYZ").unrealized_net, 49)
                sim.sell("XYZ", reason="exit")
            if i == 26:
                self.assertEqual(history, ())
            row = sim.show_pnl().iloc[0]
            self.assertEqual(row.equity - 10000, row.realized_net + row.unrealized_net)
            self.assertFalse(row.complete)
        self.assertEqual(len(first.bars("XYZ", count=50)), 1)
        self.assertTrue(sim.complete)
        self.assertEqual(sim.cash, D("10097.90"))
        self.assertEqual(sim.show_positions().columns.tolist(), columns)
        self.assertTrue(sim.show_positions().empty)
        self.assertEqual(sim.show_pnl(by="day").daily_net.tolist(), [D("97.90"), 0])
        fills = sim.show_fills()
        self.assertEqual(fills.cost.tolist(), [1, D("1.10")])
        self.assertEqual(fills.time.tolist(), [time(10, 30), time(11, 15)])
        fills.loc[0, "price"] = 0
        self.assertEqual(sim.show_fills().iloc[0].price, 100)
        trade, = sim.show_trades("XYZ").itertuples()
        self.assertEqual((trade.entry_reason, trade.exit_reason, trade.gross, trade.net),
                         ("rise", "exit", 100, D("97.90")))
        with self.assertRaises(RuntimeError):
            sim.replay()

    def test_fifo(self):
        """Match four then one and keep only the unsold entry cost."""
        self.save(prices={2: "110", 3: "120"})
        sim = Simulation(self.read(), cash=10000, cost_bps=D("10"))
        clock = sim.replay()
        next(clock)
        sim.buy("XYZ", shares=4)
        next(clock)
        sim.buy("XYZ", shares=6)
        next(clock)
        self.assertEqual(sim.position("XYZ").average_price, 106)
        sim.sell("XYZ", shares=5)
        next(clock)
        p = sim.position("XYZ")
        self.assertEqual((p.shares, p.average_price, p.entry_cost), (5, 110, D(".55")))
        self.assertEqual(sim.show_trades().shares.tolist(), [4, 1])
        self.assertEqual(sim.show_trades().exit_cost.tolist(), [D(".48"), D(".12")])
        row = sim.show_pnl().iloc[0]
        self.assertEqual((row.realized_net, row.unrealized_net), (D("88.89"), D("49.45")))
        self.assertEqual((sim.cash, row.equity), (D("9538.34"), D("10138.34")))

    def test_cash_priority_and_isolation(self):
        """Process pending orders by submission and allow immediate sale proceeds."""
        self.save()
        self.save("ABC")
        prices = self.read("ABC", "XYZ")
        sim = Simulation(prices, cash=1000, cost_bps=0)
        other = Simulation(prices, cash=1000, cost_bps=0)
        clock = sim.replay()
        next(clock)
        sim.buy("XYZ", shares=6)
        sim.buy("ABC", shares=6)
        next(clock)
        self.assertEqual(sim.show_orders().outcome.tolist(), ["filled", "rejected"])
        self.assertEqual(sim.show_fills().symbol.tolist(), ["XYZ"])
        self.assertEqual((sim.cash, other.cash), (400, 1000))
        sim.sell("XYZ")
        sim.buy("ABC", shares=10)
        next(clock)
        self.assertEqual((sim.cash, sim.position("ABC").shares), (0, 10))
        self.assertIsNone(other.position("ABC").average_price)
        self.assertNotEqual(sim.run_id, other.run_id)

    def test_pause_and_cancel(self):
        """Reject invalid inputs without mutation and keep a broken loop resumable."""
        self.save()
        prices = self.read()
        for value in (1.0, True, "-1", "NaN", "Infinity"):
            with self.assertRaises(ValueError):
                Simulation(prices, cash=value, cost_bps=0)
            with self.assertRaises(ValueError):
                Simulation(prices, cash=1, cost_bps=value)
        for cash, cost in ((0, 1), (1, 10000)):
            with self.assertRaises(ValueError):
                Simulation(prices, cash=cash, cost_bps=cost)
        sim = Simulation(prices, cash=1000, cost_bps=0)
        with self.assertRaises(RuntimeError):
            sim.buy("XYZ", shares=1)
        clock = sim.replay()
        for step in clock:
            break
        for value in (0, -1, 1.5, True):
            with self.assertRaises(ValueError):
                step.bars("XYZ", count=value)
            with self.assertRaises(ValueError):
                sim.buy("XYZ", shares=value)
        with self.assertRaises(ValueError):
            sim.sell("XYZ")
        with self.assertRaises(ValueError):
            sim.buy("ABC", shares=1)
        sim.buy("XYZ", shares=1)
        with self.assertRaises(ValueError):
            sim.buy("XYZ", shares=1)
        next(clock)
        with self.assertRaises(ValueError):
            sim.sell("XYZ", shares=2)
        sim.sell("XYZ")
        sim.close()
        self.assertEqual(list(clock), [])
        self.assertFalse(sim.complete)
        self.assertEqual(sim.show_orders().outcome.tolist(), ["filled", "cancelled"])
        self.assertEqual((sim.cash, sim.position("XYZ").shares), (900, 1))
        with self.assertRaises(RuntimeError):
            sim.sell("XYZ")
        with self.assertRaises(AttributeError):
            sim.cash = 1

    def test_short_day(self):
        """Apply a partial sale then a system exit at 12:45, with no rollover."""
        day = "2026-11-27"
        self.save(start=day, end=day)
        sim = Simulation(self.read(start=day, end=day), cash=500, cost_bps=10)
        for step in sim.replay():
            if step.time == time(12):
                sim.buy("XYZ", shares=3)
            if step.time == time(12, 30):
                with self.assertRaises(ValueError):
                    sim.buy("XYZ", shares=1)
                sim.sell("XYZ", shares=1)
            if step.time == time(12, 45):
                with self.assertRaises(RuntimeError):
                    sim.buy("XYZ", shares=1)
                self.assertEqual(sim.position("XYZ").shares, 0)
        self.assertEqual(sim.show_fills().shares.tolist(), [3, 1, 2])
        self.assertEqual(sim.show_orders().system.tolist(), [False, False, True])
        self.assertEqual(sim.cash, D("499.40"))

    def test_tiny_sale_and_precision(self):
        """Cap a rounded charge at proceeds and retain sub-cent values exactly."""
        self.save(prices={1: "1", 25: "1.006"})
        sim = Simulation(self.read(), cash=2, cost_bps=9999)
        for step in sim.replay():
            if step.time == time(9, 30):
                sim.buy("XYZ", shares=1)
        self.assertEqual(sim.show_fills().cost.tolist(), [1, D("1.006")])
        self.assertEqual(sim.cash, 0)
        self.assertEqual(sim.show_pnl().iloc[0].max_drawdown, 1)
        with localcontext() as context:
            context.prec = 4
            sim = Simulation(self.read(), cash="1.00000000000000000000000000001", cost_bps=0)
            for step in sim.replay():
                if step.time == time(9, 30):
                    sim.buy("XYZ", shares=1)
            self.assertEqual(sim.cash, D("1.00600000000000000000000000001"))

    def test_calendar(self):
        """Use one UTC clock over DST and allow a completely idle holiday."""
        start, end = "2026-10-30", "2026-11-02"
        self.save(start=start, end=end)
        sim = Simulation(self.read(start=start, end=end), cash=1, cost_bps=0)
        steps = list(sim.replay())
        self.assertEqual((len(steps), steps[0].at.hour, steps[26].at.hour), (52, 13, 14))
        self.assertEqual(sim.show_pnl(by="day").daily_net.tolist(), [0, 0])
        holiday = self.read(start="2026-11-26", end="2026-11-26")
        idle = Simulation(holiday, cash=1, cost_bps=0)
        self.assertEqual(list(idle.replay()), [])
        self.assertTrue(idle.complete)
        self.assertTrue(idle.show_pnl(by="day").empty)

    def test_half_even_and_final_remainder(self):
        """Allocate a penny twice at half-cent ties without losing a cent."""
        self.save(prices={1: "5", 2: "5", 3: "5", 4: "5"})
        sim = Simulation(self.read(), cash="20.02", cost_bps=10)
        clock = sim.replay()
        next(clock)
        sim.buy("XYZ", shares=2)
        next(clock)
        sim.buy("XYZ", shares=1)
        next(clock)
        sim.sell("XYZ", shares=1)
        next(clock)
        sim.sell("XYZ")
        next(clock)
        self.assertEqual(sim.show_fills().cost.tolist(), [D(".01"), 0, 0, D(".01")])
        self.assertEqual(sim.show_trades().entry_cost.tolist(), [0, D(".01"), 0])
        self.assertEqual(sim.show_trades().exit_cost.tolist(), [0, 0, D(".01")])
        self.assertEqual(sim.cash, 20)

    def test_chart_visibility(self):
        """A marker discloses the fill only, even when two exits share an open."""
        self.save(prices={1: ("100", "888", "99", "103")})
        self.save("DEF")
        sim = Simulation(self.read("XYZ", "DEF"), cash=250, cost_bps=0)
        clock = sim.replay()
        next(clock)
        sim.buy("XYZ", shares=2)
        sim.buy("DEF", shares=2)
        next(clock)
        chart = sim.show_prices("XYZ", day=DAY)._repr_svg_()
        self.assertIn("Incomplete", chart)
        self.assertNotIn("888", chart)
        self.assertNotIn('class="candle"', chart)
        self.assertIn('data-fill-id="1"', chart)
        self.assertNotIn("data-fill-id", sim.show_prices("DEF", day=DAY)._repr_svg_())
        for step in clock:
            if step.time == time(15, 30):
                sim.sell("XYZ", shares=1)
        chart = sim.show_prices("XYZ", day=DAY)._repr_svg_()
        self.assertEqual(chart.count('class="candle"'), 26)
        self.assertEqual(chart.count("data-fill-id"), 3)
        self.assertIn("888", chart)
        self.assertIn("Drawdown", sim.show_equity()._repr_svg_())
        self.assertTrue(sim.complete)

    def test_small_drawdown_labels(self):
        """Keep the half-basis-point grid line distinct from zero."""
        self.save()
        sim = Simulation(self.read(), cash=10000, cost_bps=10)
        for step in sim.replay():
            if step.time == time(9, 30):
                sim.buy("XYZ", shares=10)
            if step.time == time(9, 45):
                break
        chart = sim.show_equity()._repr_svg_()
        self.assertIn("0.005%", chart)
