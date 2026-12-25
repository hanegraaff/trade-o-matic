"""Derive notebook tables from one run without touching its replay iterator."""

from dataclasses import fields
from decimal import localcontext

from pandas import DataFrame

from ..market_data.schedule import EASTERN
from .account import Fill, Order, Position, Trade, ZERO


class Views:
    """Read-only presentation methods shared by the simulation and notebook."""

    def _table(self, rows, columns):
        """Retain empty schemas, identify exported rows and label partial results."""
        frame = DataFrame(rows, columns=columns, dtype=object)
        frame.insert(0, "complete", self.complete)
        frame["run_id"] = self.run_id
        frame.attrs.update(run_id=self.run_id, snapshot_id=self._prices.identity,
                           initial_cash=self._initial, cost_bps=self._account.cost_bps,
                           model_version=1, currency="USD", state=self._state,
                           started_at=self._points[0].at if self._points else None)
        return frame

    def _records(self, records, kind, clock=None):
        """Copy scalar fields and optionally add local session and wall time."""
        names = [f.name for f in fields(kind)]
        rows = [tuple(getattr(record, name) for name in names) for record in records]
        frame = self._table(rows, names)
        if clock:
            local = [at.astimezone(EASTERN) for at in frame[clock]]
            frame.insert(1, "day", [at.date() for at in local])
            frame.insert(2, "time", [at.time() for at in local])
        return frame

    def show_positions(self):
        """Return open positions valued at the latest observable marks."""
        positions = (self.position(symbol) for symbol in self._prices.symbols)
        return self._records((p for p in positions if p.shares), Position)

    def show_orders(self):
        """Return decisions in submission order, including unresolved requests."""
        return self._records(self._orders.values(), Order, "decision_at")

    def show_fills(self):
        """Return successful executions in sequence with signed cash changes."""
        return self._records(self._account.fills, Fill, "at")

    def show_trades(self, symbol=None):
        """List closed FIFO matches, optionally limited to one known symbol."""
        if symbol is not None:
            self._check_symbol(symbol)
        matches = (t for t in self._account.trades if symbol is None or t.symbol == symbol)
        return self._records(matches, Trade, "exit_at")

    def show_pnl(self, by=None):
        """Return one USD summary or session rows. Return and drawdown are ratios."""
        with localcontext(self._context):
            if by == "day":
                return self._daily()
            if by is not None:
                raise ValueError("Use by='day' or omit by.")
            point = self._points[-1] if self._points else self._initial_point
            net = point.equity - self._initial
            row = dict(initial_cash=self._initial, cash=self.cash, market_value=point.market_value,
                       realized_net=point.realized_net, unrealized_net=point.unrealized_net,
                       costs=point.costs, equity=point.equity, net=net,
                       net_return=net / self._initial,
                       max_drawdown=max((p.drawdown for p in self._points), default=ZERO),
                       fills=len(self._account.fills), matched_trades=len(self._account.trades),
                       currency="USD", cost_bps=self._account.cost_bps, model_version=1,
                       snapshot_id=self._prices.identity)
            return self._table([row], list(row))

    def _daily(self):
        """Use each session's last observed equity and the preceding day's close."""
        endings = {}
        for point in self._points:
            endings[point.at.astimezone(EASTERN).date()] = point
        rows = []
        previous = self._initial
        for day, point in endings.items():
            rows.append((day, point.equity - previous, point.equity, point.drawdown))
            previous = point.equity
        return self._table(rows, ["day", "daily_net", "equity", "drawdown"])

    def show_prices(self, symbol, *, day):
        """Chart a session using only published candles and actual fills until final."""
        from datetime import date
        from . import charts

        self._check_symbol(symbol)
        day = date.fromisoformat(day) if isinstance(day, str) else day
        session = next((s for s in self._prices._sessions if s.date == day), None)
        if session is None:
            raise ValueError("Choose a session in the snapshot.")
        bars = self._prices._bars[symbol, day]
        if not self.complete:
            bars = tuple(b for b in bars if self._step and b.available_at <= self._step.at)
        fills = [f for f in self._account.fills if f.symbol == symbol and f.at.date() == day]
        with localcontext(self._context):
            return charts.prices(symbol, session, bars, fills, self.complete)

    def show_equity(self):
        """Chart observed equity and drawdown through the current step."""
        from . import charts

        with localcontext(self._context):
            return charts.equity(self._initial_point, self._points, self.complete)
