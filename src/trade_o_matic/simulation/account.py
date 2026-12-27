"""Apply simulated executions in submission order and match long lots FIFO."""

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN
from fractions import Fraction

ZERO = Decimal(0)
CENT = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class Order:
    """One submission, replaced by its immutable outcome on resolution."""

    request_id: int
    sequence: int
    decision_at: datetime
    eligible_at: datetime
    side: str
    symbol: str
    shares: int
    reason: str
    system: bool = False
    outcome: str = "pending"
    rejection_reason: str = ""


@dataclass(frozen=True, slots=True)
class Fill:
    """One execution linked to the originating decision."""

    fill_id: int
    request_id: int
    sequence: int
    at: datetime
    symbol: str
    side: str
    shares: int
    price: Decimal
    cost: Decimal
    cash_change: Decimal
    reason: str


@dataclass(frozen=True, slots=True)
class Lot:
    """Unsold shares and unallocated purchase fee from one fill."""

    entry: Fill
    shares: int
    cost: Decimal


@dataclass(frozen=True, slots=True)
class Trade:
    """A realized match between one purchase and one sale."""

    symbol: str
    entry_fill_id: int
    exit_fill_id: int
    shares: int
    entry_at: datetime
    exit_at: datetime
    entry_price: Decimal
    exit_price: Decimal
    entry_cost: Decimal
    exit_cost: Decimal
    entry_reason: str
    exit_reason: str
    gross: Decimal
    net: Decimal


@dataclass(frozen=True, slots=True)
class Position:
    """An open holding valued at the latest observable price, or a flat symbol."""

    symbol: str
    shares: int = 0
    average_price: Decimal | None = None
    basis: Decimal = ZERO
    entry_cost: Decimal = ZERO
    mark: Decimal | None = None
    mark_at: datetime | None = None
    market_value: Decimal = ZERO
    unrealized_net: Decimal = ZERO


def _allocate(cost, count, remaining):
    """Round exact proportional cents half-even and give the last slice the rest."""
    if count == remaining:
        return cost
    cents = round(Fraction(cost) * 100 * count / remaining)
    return min(cost, CENT * cents)


class Account:
    """Maintain cash, marks and outstanding lots privately for one run."""

    def __init__(self, cash, cost_bps):
        """Start flat with the configured per-side friction."""
        self.cash = cash
        self.cost_bps = cost_bps
        self.costs = self.realized = ZERO
        self.fills = []
        self.trades = []
        self._lots = defaultdict(deque)
        self._marks = {}

    def publish(self, bar):
        """Use a delayed close only if it is newer than the last observation."""
        if bar.symbol not in self._marks or bar.end > self._marks[bar.symbol][0]:
            self._marks[bar.symbol] = bar.end, bar.close

    def position(self, symbol):
        """Compute value and net gain from exact basis without rounding the average."""
        lots = self._lots.get(symbol)
        if not lots:
            return Position(symbol)
        shares = sum(lot.shares for lot in lots)
        basis = sum(lot.shares * lot.entry.price for lot in lots)
        cost = sum(lot.cost for lot in lots)
        at, mark = self._marks[symbol]
        value = shares * mark
        return Position(symbol, shares, basis / shares, basis, cost, mark, at,
                        value, value - basis - cost)

    def execute(self, order, price, sequence):
        """Fill at the eligible open or return a rejection without changing balances."""
        value = price * order.shares
        fee = (value * self.cost_bps / 10000).quantize(CENT, rounding=ROUND_HALF_EVEN)
        if order.side == "buy":
            change = -value - fee
            if self.cash + change < 0:
                return "Insufficient cash including costs"
        else:
            fee = min(fee, value)
            change = value - fee
        fill = Fill(len(self.fills) + 1, order.request_id, sequence, order.eligible_at,
                    order.symbol, order.side, order.shares, price, fee, change, order.reason)
        self.fills.append(fill)
        self._marks[order.symbol] = fill.at, price
        self.cash += change
        self.costs += fee
        if order.side == "buy":
            self._lots[order.symbol].append(Lot(fill, order.shares, fee))
        else:
            self._match(fill)
        return ""

    def _match(self, sale):
        """Consume oldest shares, conserving both fees across partial matches."""
        lots = self._lots[sale.symbol]
        remaining, cost = sale.shares, sale.cost
        while remaining:
            lot = lots.popleft()
            entry = lot.entry
            count = min(remaining, lot.shares)
            purchase_fee = _allocate(lot.cost, count, lot.shares)
            sale_fee = _allocate(cost, count, remaining)
            gross = (sale.price - entry.price) * count
            net = gross - purchase_fee - sale_fee
            self.trades.append(Trade(
                sale.symbol, entry.fill_id, sale.fill_id, count, entry.at, sale.at,
                entry.price, sale.price, purchase_fee, sale_fee, entry.reason, sale.reason,
                gross, net,
            ))
            self.realized += net
            remaining -= count
            cost -= sale_fee
            if count < lot.shares:
                lots.appendleft(Lot(entry, lot.shares - count, lot.cost - purchase_fee))
