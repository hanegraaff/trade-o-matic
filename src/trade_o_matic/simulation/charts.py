"""Render self-contained, script-free SVG charts for Jupyter display."""

from dataclasses import dataclass
from decimal import Decimal
from html import escape

from ..market_data.schedule import BAR_INTERVAL, EASTERN


@dataclass(frozen=True, slots=True)
class Chart:
    """A detached chart that IPython can display without a plotting backend."""

    svg: str

    def _repr_svg_(self):
        """Return the notebook SVG representation."""
        return self.svg


def _chart(title, complete, items):
    """Frame drawing elements with a heading and an explicit completion label."""
    status = "Complete" if complete else "Incomplete"
    heading = escape(title)
    return Chart(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 356" width="100%" '
        'font-family="system-ui,sans-serif" font-size="12" fill="#30445e" role="img">'
        f'<title>{heading} · {status}</title>'
        '<rect width="880" height="356" rx="12" fill="#f8fafc"/>'
        f'<text x="24" y="30" font-size="17" font-weight="600">{heading}</text>'
        f'<text x="852" y="29" text-anchor="end">{status}</text>'
        + "".join(items) + "</svg>"
    )


def _scale(items, values, top, bottom, *, percent=False):
    """Draw grid lines and return a vertical coordinate function for exact values."""
    low, high = min(values), max(values)
    if low == high:
        padding = Decimal("0.01") if percent else max(abs(low) / 100, Decimal(".01"))
        high += padding
        if not percent:
            low -= padding

    def y(value):
        """Convert to pixels only after computing the relative price."""
        return bottom - (bottom - top) * float((value - low) / (high - low))

    tick = (high - low) / 2
    places = max(2, -tick.adjusted() - (2 if percent else 0))
    for i in range(3):
        value = low + tick * i
        label = f"{value:.{places}%}" if percent else f"{value:,.{places}f}"
        items.append(f'<path d="M95 {y(value)}H848" stroke="#d9e3ed"/>'
                     f'<text x="86" y="{y(value)+4}" text-anchor="end">{label}</text>')
    return y


def prices(symbol, session, bars, fills, complete):
    """Plot published candles and place each execution at its actual open."""
    title = f"{symbol}   /   {session.date}   ·   USD   ·   New York"
    items = []
    width = 752 / session.day_bars

    def x(index):
        """Center candle and fill on the same exchange slot."""
        return 95 + (index + .5) * width

    for i in range(0, session.day_bars, 2):
        local = (session.opens + i * BAR_INTERVAL).astimezone(EASTERN)
        items.append(f'<text x="{x(i)}" y="336" text-anchor="middle">{local:%H:%M}</text>')
    values = [v for b in bars for v in (b.low, b.high)] + [f.price for f in fills]
    if not values:
        return _chart(title, complete, items + ['<text x="95" y="175">No observations yet</text>'])
    y = _scale(items, values, 94, 260)
    for i, bar in enumerate(bars):
        color = "#087766" if bar.close >= bar.open else "#bd5038"
        top, bottom = sorted((y(bar.open), y(bar.close)))
        items.append(
            f'<g class="candle" fill="{color}"><title>{bar.start.astimezone(EASTERN):%H:%M} '
            f'O {bar.open} H {bar.high} L {bar.low} C {bar.close}</title>'
            f'<path d="M{x(i)} {y(bar.high)}V{y(bar.low)}" stroke="{color}"/>'
            f'<rect x="{x(i)-7}" y="{top}" width="14" height="{max(1.5, bottom-top)}"/></g>')
    previous = None
    for fill in fills:
        cx, cy = x((fill.at - session.opens) // BAR_INTERVAL), y(fill.price)
        color = "#175dc2" if fill.side == "buy" else "#993483"
        local = fill.at.astimezone(EASTERN)
        below = fill.side == "buy" or previous == fill.at
        offset = 24 if below else -16
        label = f"{fill.side.title()} {fill.shares} × {fill.price}"
        items.append(
            f'<g data-fill-id="{fill.fill_id}" data-price="{fill.price}" '
            f'data-at="{fill.at.isoformat()}" fill="{color}">'
            f'<title>#{fill.fill_id} {local:%H:%M} {label}</title>'
            f'<circle cx="{cx}" cy="{cy}" r="5" stroke="white" stroke-width="2"/>'
            f'<text x="{cx}" y="{cy+offset}" text-anchor="middle" font-weight="700" '
            f'stroke="#f8fafc" stroke-width="4" paint-order="stroke">{label}</text></g>')
        previous = fill.at
    return _chart(title, complete, items)


def equity(initial, points, complete):
    """Draw USD equity and fractional drawdown over observed opens, including flat runs."""
    items = ['<text x="95" y="215" font-weight="600">Drawdown from peak</text>']
    series = [initial, *points]
    for name, top, bottom, color in (("equity", 58, 182, "#087766"),
                                     ("drawdown", 236, 304, "#993483")):
        values = [getattr(p, name) for p in series]
        y = _scale(items, values, top, bottom, percent=name == "drawdown")
        coords = " ".join(f"{95 + 752*i/max(1,len(points))},{y(v)}" for i, v in enumerate(values))
        items.append(f'<polyline points="{coords}" stroke="{color}" stroke-width="2" fill="none"/>')
    if points:
        for point, x, anchor in ((points[0], 95, "start"), (points[-1], 847, "end")):
            label = point.at.astimezone(EASTERN).strftime("%Y-%m-%d %H:%M")
            items.append(f'<text x="{x}" y="335" text-anchor="{anchor}">{label}</text>')
    return _chart("Equity   /   USD   ·   New York", complete, items)
