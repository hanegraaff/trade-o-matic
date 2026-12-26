"""Draw portfolio and instrument charts directly from completed replay records."""

from decimal import Decimal
from html import escape

from ...market_data.schedule import BAR_INTERVAL, EASTERN

LEFT, RIGHT = 98, 886
GREEN, ORANGE, INK = "#00765b", "#b64c15", "#17364a"


def _text(x, y, label, *, anchor="middle", color="#4e6676", bold=False):
    """Place an escaped tick or annotation at a chart coordinate."""
    weight = 650 if bold else 450
    return (f'<text x="{x:.2f}" y="{y:.2f}" fill="{color}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{escape(str(label))}</text>')


def _grid(items, values, top, bottom, *, labels=None):
    """Add evenly spaced ticks with enough precision to distinguish the levels."""
    low, high = min(values), max(values)
    if low == high:
        pad = max(Decimal("0.02"), abs(low) / 100)
        low, high = low - pad, high + pad
    tick = (high - low) / 4
    places = max(2, -tick.adjusted() + 1)

    def y(value):
        """Scale relative decimal differences before converting them to pixels."""
        return bottom - (bottom - top) * float((value - low) / (high - low))

    for i in range(5):
        value = low + i * tick
        if labels is None:
            items.append(_text(LEFT - 11, y(value) + 5, f"{value:,.{places}f}", anchor="end"))
        else:
            labels.append(("-" if value < 0 else "") + f"${abs(value):,.{places}f}")
        items.append(f'<path d="M{LEFT} {y(value):.2f}H{RIGHT}" stroke="#dfe7e7"/>')
    return y


def _svg(label, height, items):
    """Make each figure legible to assistive technology and on a small screen."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 910 {height}" '
            f'role="img" aria-label="{escape(label)}">{"".join(items)}</svg>')


def _local(at):
    """Label an execution or observation in New York time."""
    return at.astimezone(EASTERN).strftime("%H:%M")


def performance(initial, points):
    """Compare cumulative net with gross on the same path, at every replay step."""
    if not points:
        return '<p>No sessions in the selected period.</p>'
    net = [Decimal(0), *(p.equity - initial for p in points)]
    gross = [Decimal(0), *(p.equity - initial + p.costs for p in points)]
    items = []
    labels = []
    y = _grid(items, net + gross, 0, 200, labels=labels)
    baseline = y(0)
    items.append(f'<path d="M{LEFT} {baseline}H{RIGHT}" stroke="#8498a2" stroke-dasharray="3 4"/>')
    for series, color, width, pattern in ((gross, "#657c91", 2, "7 5"), (net, GREEN, 3, "none")):
        coords = " ".join(f"{LEFT + (RIGHT - LEFT) * i / len(points):.2f},{y(v):.2f}"
                          for i, v in enumerate(series))
        items.append(f'<polyline vector-effect="non-scaling-stroke" points="{coords}" fill="none" stroke="{color}" '
                     f'stroke-width="{width}" stroke-dasharray="{pattern}" stroke-linejoin="round"/>')
    ticks = min(5, len(points))
    dates = []
    intraday = points[0].at.date() == points[-1].at.date()
    for i in range(ticks):
        index = round(i * (len(points) - 1) / max(1, ticks - 1))
        at = points[index].at.astimezone(EASTERN)
        label = _local(at) if intraday else at.strftime("%d %b %y")
        if not dates or dates[-1] != label:
            dates.append(label)
    axis = "".join(f"<span>{v}</span>" for v in reversed(labels))
    times = "".join(f"<span>{v}</span>" for v in dates)
    return (f'<div class="trend"><div class="levels">{axis}</div>'
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{LEFT} 0 {RIGHT-LEFT} 200" '
            'preserveAspectRatio="none" role="img" aria-label="Net and gross P&amp;L in USD">'
            f'{"".join(items)}</svg><div class="dates">{times}</div></div>')


def _execution(items, fill, x, y, offset):
    """Anchor a directional marker to the fill price, stacking coincident legs."""
    buy = fill.side == "buy"
    direction = 1 if buy else -1
    color = GREEN if buy else ORANGE
    tip = y + direction * (4 + 19 * offset)
    base = tip + direction * 14
    label = f"{fill.side.title()} {fill.shares} at {fill.price} · {_local(fill.at)}"
    items.append(
        f'<g data-fill-id="{fill.fill_id}" data-at="{fill.at.isoformat()}" '
        f'data-price="{fill.price}" fill="{color}"><title>{label}</title>'
        f'<path d="M{x} {y}V{tip}" stroke="{color}"/>'
        f'<circle cx="{x}" cy="{y}" r="3"/>'
        f'<path d="M{x} {tip}L{x-8} {base}H{x+8}Z" stroke="white" stroke-width="1.2"/></g>')


def session_chart(bars, fills, orders):
    """Align candles, decision guides and post-execution shares on one time axis."""
    items = []
    width = (RIGHT - LEFT) / len(bars)

    def x(at):
        """Place a decision and its corresponding candle at the scheduled open."""
        return round(LEFT + ((at - bars[0].start) // BAR_INTERVAL + .5) * width, 2)

    y = _grid(items, [p for b in bars for p in (b.low, b.high)], 59, 207)
    items.append(_text(LEFT, 21, "Price · USD", anchor="start", color=INK, bold=True))
    items.append(_text(LEFT, 264, "Position · shares", anchor="start", color=INK, bold=True))
    for bar in bars:
        cx = x(bar.start)
        color = "#577589" if bar.close >= bar.open else "#253e50"
        body = "#fff" if bar.close >= bar.open else color
        top, bottom = sorted((y(bar.open), y(bar.close)))
        items.append(
            f'<g stroke="{color}"><title>{_local(bar.start)} · O {bar.open} H {bar.high} '
            f'L {bar.low} C {bar.close}</title><path d="M{cx} {y(bar.high)}V{y(bar.low)}"/>'
            f'<rect x="{cx-6}" y="{top}" width="12" height="{max(1.3, bottom-top)}" fill="{body}"/></g>')

    quantities = [0]
    for fill in fills:
        quantities.append(quantities[-1] + (fill.shares if fill.side == "buy" else -fill.shares))
    peak = max(quantities)
    line = f"M{LEFT} 344"
    previous = None
    for fill, held in zip(fills, quantities[1:]):
        order = orders[fill.request_id]
        color = GREEN if fill.side == "buy" else ORANGE
        if not order.system:
            decision = x(order.decision_at)
            items.append(f'<path d="M{decision} 49V218" stroke="{color}" stroke-dasharray="4 4"/>')
            items.append(_text(decision, 42, "B" if fill.side == "buy" else "S",
                               color=color, bold=True))
        cx = x(fill.at)
        items.append(f'<path d="M{cx} {y(fill.price)}V344" stroke="{color}" opacity=".27"/>')
        _execution(items, fill, cx, y(fill.price), int(previous == fill.at))
        previous = fill.at
        line += f"H{cx}V{344 - 62 * held / peak:.2f}"
    if peak:
        items.append(_text(LEFT - 11, 287, peak, anchor="end"))
    items.append(_text(LEFT - 11, 349, 0, anchor="end"))
    items.append(f'<path d="M{LEFT} 282H{RIGHT}M{LEFT} 344H{RIGHT}" stroke="#dfe7e7"/>')
    steps = ",".join(map(str, quantities))
    items.append(f'<path data-shares="{steps}" d="{line}H{RIGHT}" stroke="{GREEN}" '
                 f'stroke-width="2.5" fill="#d5eee7"/>')
    for bar in bars[::2]:
        items.append(_text(x(bar.start), 369, _local(bar.start)))
    return _svg("Session candles, buy and sell decisions, executions and shares held", 382, items)
