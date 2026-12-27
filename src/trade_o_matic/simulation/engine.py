"""Advance one isolated portfolio across the saved exchange calendar."""

from dataclasses import dataclass, field, replace
from datetime import date, datetime, time
from decimal import Context, Decimal, InvalidOperation, localcontext
from itertools import count
from types import MappingProxyType
from typing import Mapping
from uuid import uuid4

from ..market_data.schedule import BAR_INTERVAL, EASTERN, FEED_DELAY
from .account import Account, Order, ZERO
from .prices import Bar, Prices
from .views import Views


@dataclass(frozen=True, slots=True)
class Step:
    """A fixed decision instant and the bars already published in this session."""

    at: datetime
    day: date
    time: time
    _published: Mapping[str, tuple[Bar, ...]] = field(repr=False)

    def bars(self, symbol, *, count):
        """Return up to count completed observations, oldest first."""
        if type(count) is not int or count <= 0:
            raise ValueError("Use a positive whole bar count.")
        if symbol not in self._published:
            raise ValueError(f"Unknown symbol {symbol!r}")
        return self._published[symbol][-count:]


@dataclass(frozen=True, slots=True)
class Point:
    """Portfolio valuation and fractional decline from the running peak."""

    at: datetime | None
    cash: Decimal
    market_value: Decimal
    costs: Decimal
    realized_net: Decimal
    unrealized_net: Decimal
    equity: Decimal
    drawdown: Decimal


def _decimal(value):
    """Parse a finite account setting without accepting binary floats."""
    if type(value) not in (int, str, Decimal):
        raise ValueError("Use decimal text, Decimal or an integer.")
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise ValueError("Invalid decimal setting.") from error
    if not number.is_finite():
        raise ValueError("Settings must be finite.")
    return number


def _width(value):
    """Count places needed on both sides of the decimal point."""
    return max(value.adjusted() + 1, 0) + max(-value.as_tuple().exponent, 0)


class Simulation(Views):
    """Run a single-use, long-only, next-open simulation from saved prices."""

    def __init__(self, prices: Prices, *, cash, cost_bps):
        """Create a flat USD account with positive cash and costs below 10000 bp."""
        cash, rate = _decimal(cash), _decimal(cost_bps)
        if cash <= 0 or not 0 <= rate < 10000:
            raise ValueError("Require cash > 0 and 0 <= cost_bps < 10000.")
        self._prices = prices
        self._run_id = uuid4().hex
        self._account = Account(cash, rate)
        self._initial = self._peak = cash
        self._initial_point = Point(None, cash, ZERO, ZERO, ZERO, ZERO, cash, ZERO)
        self._points = []
        self._orders = {}
        self._pending = {}
        self._sequence = count(1)
        self._state = "ready"
        self._step = None
        self._remaining = 0
        # Isolate notebook decimal settings. Reserve space for products, sums
        # across the calendar and subtraction across different price scales.
        width = max((_width(p) for rows in prices._bars.values() for bar in rows
                     for p in (bar.open, bar.close)), default=1)
        self._precision = 32 + 2 * width + _width(cash) + _width(rate)
        self._context = Context(prec=self._precision)

    @property
    def run_id(self):
        """Return the unique identifier shared by this run's tables."""
        return self._run_id

    @property
    def complete(self):
        """Return true only after the replay iterator has been exhausted."""
        return self._state == "complete"

    @property
    def cash(self):
        """Return available USD after all executions at the current step."""
        return self._account.cash

    @property
    def pending(self):
        """Return unresolved requests in submission order."""
        return tuple(self._pending.values())

    def _check_symbol(self, symbol):
        """Reject tickers outside the frozen universe."""
        if symbol not in self._prices.symbols:
            raise ValueError(f"Unknown symbol {symbol!r}")

    def position(self, symbol):
        """Return a detached holding, including zero shares for a known flat symbol."""
        self._check_symbol(symbol)
        with localcontext(self._context):
            return self._account.position(symbol)

    def buy(self, symbol, *, shares, reason=""):
        """Queue whole shares for the next open and return the request ID."""
        return self._submit("buy", symbol, shares, reason)

    def sell(self, symbol, *, shares=None, reason=""):
        """Queue a reduction or the entire current holding for the next open."""
        return self._submit("sell", symbol, shares, reason)

    def _submit(self, side, symbol, shares, reason):
        """Validate before consuming an ID or mutating pending requests."""
        if self._state != "active" or not self._remaining:
            raise RuntimeError("Orders require an active decision step before the final open.")
        self._check_symbol(symbol)
        if symbol in self._pending:
            raise ValueError(f"{symbol} already has a pending request.")
        if side == "buy" and self._remaining == 1:
            raise ValueError("Cannot buy at the final open.")
        held = self.position(symbol).shares
        if side == "sell" and shares is None:
            shares = held
        if type(shares) is not int or shares <= 0 or (side == "sell" and shares > held):
            raise ValueError("Use positive whole shares and sell at most the current holding.")
        if not isinstance(reason, str):
            raise ValueError("Supply a text reason.")
        self._context.prec = max(self._context.prec, self._precision + _width(Decimal(shares)))
        return self._queue(side, symbol, shares, reason, self._step.at, system=False)

    def _queue(self, side, symbol, shares, reason, at, *, system):
        """Record a user request or an immediate session-end liquidation."""
        request_id = len(self._orders) + 1
        eligible = at if system else at + BAR_INTERVAL
        order = Order(request_id, next(self._sequence), at, eligible, side, symbol,
                      shares, reason, system)
        self._orders[request_id] = self._pending[symbol] = order
        return request_id

    def _execute(self, day, index):
        """Apply pending decisions in order against the same scheduled open."""
        for order in self.pending:
            price = self._prices._bars[order.symbol, day][index].open
            error = self._account.execute(order, price, next(self._sequence))
            self._orders[order.request_id] = replace(
                order, outcome="rejected" if error else "filled", rejection_reason=error)
        self._pending.clear()

    def replay(self):
        """Start the sole replay iterator. Keep this iterator to resume a paused run."""
        if self._state != "ready":
            raise RuntimeError("Create a new Simulation to replay these prices again.")
        self._state = "active"
        return self._steps()

    def _steps(self):
        """Yield only after all executions, releases and valuation at each open."""
        for session in self._prices._sessions:
            for index in range(session.day_bars):
                if self._state != "active":
                    return
                self._remaining = session.day_bars - index - 1
                with localcontext(self._context):
                    self._step = self._advance(session, index)
                yield self._step
        if self._state == "active":
            self._state = "complete"

    def _advance(self, session, index):
        """Liquidate before the final observation and freeze the visible history."""
        at = session.opens + index * BAR_INTERVAL
        self._execute(session.date, index)
        if not self._remaining:
            for symbol in self._prices.symbols:
                shares = self._account.position(symbol).shares
                if shares:
                    self._queue("sell", symbol, shares, "Session end", at, system=True)
            self._execute(session.date, index)
        visible = {}
        released = max(0, index - FEED_DELAY // BAR_INTERVAL)
        for symbol in self._prices.symbols:
            rows = self._prices._bars[symbol, session.date]
            visible[symbol] = rows[:released]
            if released:
                self._account.publish(rows[released - 1])
        self._record_point(at)
        return Step(at, session.date, at.astimezone(EASTERN).time(), MappingProxyType(visible))

    def _record_point(self, at):
        """Mark positions once per open, including idle days and the initial peak."""
        holdings = [self._account.position(symbol) for symbol in self._prices.symbols]
        value = sum((p.market_value for p in holdings), ZERO)
        unrealized = sum((p.unrealized_net for p in holdings), ZERO)
        equity = self.cash + value
        self._peak = max(self._peak, equity)
        self._points.append(Point(at, self.cash, value, self._account.costs,
                                  self._account.realized, unrealized, equity,
                                  (self._peak - equity) / self._peak))

    def close(self):
        """Cancel unfilled requests and preserve a partial run without liquidation."""
        if not self.complete:
            self._state = "closed"
            for order in self.pending:
                self._orders[order.request_id] = replace(order, outcome="cancelled")
            self._pending.clear()
