"""Display comparable notebook performance reports from completed simulations."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import localcontext
from html import escape
from importlib.resources import files
from uuid import uuid4

from ...market_data.schedule import EASTERN
from . import plots

__all__ = ["performance_report"]


@dataclass(frozen=True, slots=True)
class PerformanceReport:
    """A detached notebook display and optional single-file offline report."""

    title: str
    _body: str
    _summary: str

    def __repr__(self):
        """Provide a concise summary for terminals and plain-text notebook viewers."""
        return self._summary

    def _repr_html_(self):
        """Namespace controls on every display, including repeated notebook cells."""
        key = "tom" + uuid4().hex
        return self._body.replace("{{report-id}}", key)

    def to_html(self):
        """Return an offline HTML document with the same charts and controls."""
        return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{escape(self.title)}</title></head><body>{self._repr_html_()}</body></html>')


def _money(value, *, signed=False):
    """Display dollar totals to cents and retain small nonzero amounts."""
    amount = f"{abs(value):,.2f}"
    if value and amount == "0.00":
        amount = f"{abs(value):f}"
    sign = "-" if value < 0 else "+" if signed and value else ""
    return f"{sign}${amount}"


def _tone(value):
    """Style gains and losses in addition to the explicit dollar sign and sign."""
    return "gain" if value > 0 else "loss" if value < 0 else "flat"


def _time(at):
    """Display a UTC record in New York wall time."""
    return at.astimezone(EASTERN).strftime("%H:%M")


def _overview(sim, row, title):
    """Lead with cumulative net dollars and reconcile the run to starting capital."""
    prices = sim._prices
    symbols = escape(", ".join(prices.symbols))
    gross = row.net + row.costs
    summary = (f'{title} · Net P&L {_money(row.net, signed=True)} '
               f'({row.net_return:+.2%}) · {row.matched_trades} matched trades')
    metrics = (
        ("Ending equity", _money(row.equity), f"Started at {_money(row.initial_cash)}"),
        ("Max drawdown", f"{row.max_drawdown:.2%}", "From peak equity"),
        ("Matched trades", f"{row.matched_trades:,}", f"{row.fills:,} fills"),
    )
    stats = "".join(f'<div><span>{label}</span> <strong>{value}</strong> <small>{detail}</small></div>'
                    for label, value, detail in metrics)
    return summary, f"""
    <div class="meta">Historical simulation · {symbols} <span>{prices.start} – {prices.end}</span></div>
    <h2>{escape(title)}</h2>
    <div class="metrics"><div class="primary {_tone(row.net)}"><span>Net P&amp;L</span>
      <strong>{_money(row.net, signed=True)}</strong> <small>{row.net_return:+.2%} return</small>
    </div>{stats}</div>
    <div class="panel">
      <div class="heading"><h3>Cumulative P&amp;L</h3>
        <span class="key"><b>Net</b><i>Gross</i></span></div>
      {plots.performance(row.initial_cash, sim._points)}
      <div class="bridge">Gross <span>{_money(gross, signed=True)}</span> &nbsp; − &nbsp;
      Costs <span>{_money(row.costs)}</span> &nbsp; = &nbsp; <b>Net {_money(row.net, signed=True)}</b></div>
    </div>"""


def _strategy(row, entry, size, exit_rule):
    """Separate the author's rule from the simulator's execution assumptions."""
    rules = (("Entry", entry), ("Size", size), ("Exit", exit_rule))
    description = "".join(f"<dt>{key}</dt><dd>{escape(text)}</dd>" for key, text in rules)
    return f"""
    <h3>How the strategy works</h3>
    <dl>{description}</dl>
    <p>New York time · 15-minute bars published 15 minutes after close · Next-open fills
    · {row.cost_bps} bp per side · FIFO · Flat by session end</p>"""


def _ledger(trades):
    """Link each match to its session and exact pair of execution records."""
    rows = []
    for number, trade in enumerate(trades, 1):
        day = trade.entry_at.date()
        pick = f'{{{{report-id}}}}-{number}'
        checked = "checked" if number == 1 else ""
        fees = trade.entry_cost + trade.exit_cost
        values = (str(day), escape(trade.symbol), _time(trade.entry_at), f"{trade.entry_price:f}",
                  _time(trade.exit_at), f"{trade.exit_price:f}", str(trade.shares),
                  _money(fees), _money(trade.net, signed=True))
        cells = "".join(f'<td><label for="{pick}">{value}</label></td>' for value in values)
        rows.append(f'<tr class="{_tone(trade.net)}"><td><label><input type="radio" '
                    f'name="{{{{report-id}}}}" id="{pick}" aria-label="Inspect trade {number}" '
                    f'{checked}> {number}</label></td>{cells}</tr>')
    headings = ("Trade", "Date", "Symbol", "Buy", "Price", "Sell", "Price", "Shares", "Fees", "Net P&L")
    header = "".join(f'<th scope="col">{escape(label)}</th>' for label in headings)
    return (f'<div class="ledger" tabindex="0"><table aria-label="Closed FIFO matches in USD">'
            f'<thead><tr>{header}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def _session(bars, fills, orders, index):
    """Show a single session with one marker and one explanation per fill."""
    first = bars[0]
    executions = []
    held = 0
    for fill in fills:
        order = orders[fill.request_id]
        buy = fill.side == "buy"
        held += fill.shares if buy else -fill.shares
        decision = "Session end" if order.system else f"{_time(order.decision_at)} signal"
        label = "▲ Buy" if buy else "▼ Sell"
        executions.append(f'<li class="leg leg{fill.fill_id}"><b class="{fill.side}">{label}</b> '
                          f'{decision} → {_time(fill.at)} fill · {fill.shares} × ${fill.price:f} '
                          f'· {held} held · #{fill.fill_id} {escape(fill.reason)}</li>')
    return f"""
    <section class="session s{index}" data-session="{first.day}">
      <div class="heading"><h3>{escape(first.symbol)} · {first.day}</h3><span>New York time</span></div>
      <div class="legend"><span>B / S · Buy / sell signal</span>
      <b class="buy">▲ Buy fill</b><b class="sell">▼ Sell fill</b></div>
      <div class="plot">{plots.session_chart(bars, fills, orders)}</div>
      <ul>{"".join(executions)}</ul>
    </section>"""


def _inspection(sim, trades):
    """Share one chart across FIFO matches and highlight both selected fill IDs."""
    grouped = defaultdict(list)
    for fill in sim._account.fills:
        grouped[fill.symbol, fill.at.date()].append(fill)
    sessions = {key: i for i, key in enumerate(grouped)}
    panels = [_session(sim._prices._bars[key], fills, sim._orders, sessions[key])
              for key, fills in grouped.items()]
    styles = []
    captions = []
    for number, trade in enumerate(trades, 1):
        index = sessions[trade.symbol, trade.entry_at.date()]
        selector = f'#{{{{report-id}}}}:has(#{{{{report-id}}}}-{number}:checked)'
        styles.append(f'{selector} .s{index}, {selector} .m{number} {{display:block}}')
        for fill_id in (trade.entry_fill_id, trade.exit_fill_id):
            styles.append(f'{selector} .leg{fill_id} {{background:#e8f4ef;color:#17364a}}')
        captions.append(f'<div class="match m{number}">Trade {number} · {trade.shares} shares · '
                        f'Gross <span>{_money(trade.gross, signed=True)}</span> · Fees '
                        f'<span>{_money(trade.entry_cost + trade.exit_cost)}</span> · '
                        f'<b>Net {_money(trade.net, signed=True)}</b></div>')
    return f'<style>{"".join(styles)}</style><div class="panel">{"".join(captions + panels)}</div>'


def performance_report(sim, *, title: str, entry: str, size: str, exit: str) -> PerformanceReport:
    """Format a completed replay with an author-supplied title and trading rules.

    Display the return value in a notebook. Use to_html() for an offline copy.
    Reject partial runs and blank descriptions before accessing any session bars.
    """
    if not sim.complete:
        raise RuntimeError("Exhaust the replay before creating a performance report.")
    if any(not isinstance(s, str) or not s.strip() for s in (title, entry, size, exit)):
        raise ValueError("Provide a title and describe entry, size and exit.")
    with localcontext(sim._context):
        row = sim.show_pnl().iloc[0]
        summary, overview = _overview(sim, row, title)
        trades = sim._account.trades
        sections = [overview, _strategy(row, entry, size, exit), "<h3>Trades</h3>"]
        rejected = [order for order in sim._orders.values() if order.outcome == "rejected"]
        if rejected:
            sections.append(f'<p>{len(rejected)} rejected · {escape(rejected[0].rejection_reason)}</p>')
        if trades:
            sections.append('<p>Select a row to inspect the session. Each row matches sold shares '
                            'to one purchase. Times show fills. Prices and fees are in USD.</p>')
        else:
            sections.append("<p>No closed trades. No orders filled during this run.</p>")
        sections.append(_ledger(trades))
        if trades:
            sections.append(_inspection(sim, trades))
        elif sim._prices._sessions:
            key = sim._prices.symbols[0], sim._prices._sessions[0].date
            panel = _session(sim._prices._bars[key], [], {}, 0)
            sections.append(f'<div class="panel idle">{panel}</div>')
        sections.append(f'<details><summary>Run details</summary>Run {sim.run_id}<br>'
                        f'Snapshot {sim._prices.identity}<br>Model {row.model_version} · '
                        'USD · Totals use unrounded amounts.</details>')
        css = files(__package__).joinpath("style.css").read_text(encoding="utf-8")
        html = f'<style>{css}</style><div id="{{{{report-id}}}}" class="tom-report mathjax_ignore tex2jax_ignore">{"".join(sections)}</div>'
        return PerformanceReport(title, html, summary)
