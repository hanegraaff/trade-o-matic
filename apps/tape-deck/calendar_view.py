"""Render a trading-session coverage map and its actionable gap lists."""

from calendar import month_abbr, monthrange
from collections.abc import Callable, Sequence
from datetime import date

from nicegui import ui

from trade_o_matic.market_data.store import Day
from trade_o_matic.market_data.schedule import sessions

DAY_STATES = {
    "complete": "Complete", "partial": "Partial", "missing": "Missing",
    "in_progress": "In progress", "pending": "Nothing due yet", "closed": "Market closed",
}

STYLES = """
    .calendar-scroll { overflow-x: auto; padding: 4px; margin: 12px -4px 0; }
    .calendar-grid {
        display: grid; grid-template-columns: 74px repeat(31, minmax(18px, 1fr));
        gap: 4px; align-items: center; min-width: 756px;
        font: 12px ui-monospace, monospace;
    }
    .calendar-number { text-align: center; color: #546760; }
    .calendar-month { font-weight: 680; }
    .day-cell {
        appearance: none; width: 100%; aspect-ratio: 1; min-height: 18px;
        padding: 0; border-radius: 4px; border: 1px solid transparent; cursor: pointer;
    }
    .day-cell:focus-visible { outline: 2px solid #09533d; outline-offset: 1px; }
    .day-cell[aria-pressed=true] { background: #00543c; border-color: #00543c; }
    .day-complete { background: #d5e9df; border-color: #7eae95; }
    .day-partial {
        background: repeating-linear-gradient(135deg, #f8d382 0 4px, #9c6213 4px 7px);
        border-color: #9c6213;
    }
    .day-missing { background: #ed9e8f; border-color: #a94432; }
    .day-in_progress { border: 2px solid #2a8060; background: #fff; }
    .day-closed { background: #e6e9e7; border-color: #d2d8d4; cursor: default; }
    .day-pending { border-color: #acbdb4; background: #fff; }
    .coverage-legend { display: flex; flex-wrap: wrap; gap: 8px 18px; margin-top: 12px; }
    .state-label { display: inline-flex; align-items: center; gap: 7px; }
    .state-marker { border-style: solid; border-width: 1px; width: 12px; height: 12px; border-radius: 3px; }
    .day-hint { display: block; min-height: 20px; color: #4b6159; margin-top: 8px; font-size: 13px; }
    .gap-list, .missing-list { list-style: none; margin: 12px 0 0; padding: 0; }
    .gap-list li, .missing-list li { border-top: 1px solid #dce5dd; }
    .missing-list { margin: 0; }
    .missing-list li:first-child { border-top: 0; }
    .missing-overflow { display: block; padding: 4px 6px 0; letter-spacing: 0.08em; }
    .gap-row, .missing-date {
        appearance: none; width: 100%; display: grid; align-items: center; gap: 4px 14px;
        padding: 11px 6px; border: 0; border-radius: 5px; background: transparent; color: inherit;
        font: inherit; text-align: left; cursor: pointer;
    }
    .gap-row { grid-template-columns: minmax(155px, 1.4fr) 1fr 1fr; }
    .missing-date { grid-template-columns: 1fr auto; }
    .gap-row:hover, .missing-date:hover, .missing-date[aria-pressed=true] { background: #e8f3ed; }
    .gap-row:focus-visible, .missing-date:focus-visible { outline: 2px solid #09533d; outline-offset: 1px; }
    @media (max-width: 650px) {
        .gap-row { grid-template-columns: 1fr auto; }
    }
"""


def shift_month(month: date, count: int) -> date:
    """Shift a month by a signed number of months, returning its first day."""
    year, offset = divmod(month.year * 12 + month.month - 1 + count, 12)
    return date(year, offset + 1, 1)


def month_end(month: date) -> date:
    """Return the inclusive final date of the month."""
    return month.replace(day=monthrange(month.year, month.month)[1])


def state_label(state: str, text: str) -> None:
    """Show a state marker with an equivalent text description."""
    with ui.element("span").classes("state-label"):
        ui.element("span").classes(f"state-marker day-{state}").props("aria-hidden=true")
        ui.label(text)


def show_map(start: date, end: date, days: dict[date, Day],
             on_day: Callable[[date], None]) -> dict[date, ui.element]:
    """Draw each tracked date, returning controls that can show a shared selection."""
    buttons = {}
    trading_dates = {session.date for session in sessions(start, end)}

    def describe(text: str) -> None:
        """Expose a date's coverage in a stable area below the map."""
        hint.set_text(text)

    with ui.element("div").classes("calendar-scroll"):
        with ui.element("div").classes("calendar-grid"):
            ui.label("Month")
            for number in range(1, 32):
                ui.label(str(number)).classes("calendar-number")
            month = start.replace(day=1)
            while month <= end:
                ui.label(f"{month_abbr[month.month]} {month.year}").classes("calendar-month")
                length = month_end(month).day
                for number in range(1, 32):
                    if number <= length and start <= (day := month.replace(day=number)) <= end:
                        if day not in trading_dates:
                            name = f"{day}, Market closed"
                            ui.element("span").classes("day-cell day-closed").props(
                                f'role=img aria-label="{name}" title="{name}"'
                            )
                            continue
                        row = days.get(day)
                        status = row.status if row else "pending"
                        due = f"{row.stored_bars} of {row.expected_bars} due" if row else "0 of 0 due"
                        name = f"{day}, {DAY_STATES[status]}, {due}"
                        summary = f"{name} · {row.day_bars} for the full day" if row and row.expected_bars < row.day_bars else name
                        cell = ui.element("button").classes(f"day-cell day-{status}")
                        cell.props(f'type=button aria-label="{name}" aria-pressed=false title="{summary}"')
                        cell.on("focus", lambda value=summary: describe(value), args=[])
                        cell.on("mouseenter", lambda value=summary: describe(value), args=[])
                        cell.on("click", lambda value=day: on_day(value), args=[])
                        buttons[day] = cell
                    else:
                        ui.element("span").props("aria-hidden=true")
                if month.year == end.year and month.month == end.month:
                    break
                month = shift_month(month, 1)
    hint = ui.label().classes("day-hint").props('role=status aria-label="Focused day"')
    return buttons


def show_gaps(days: Sequence[Day], on_range: Callable[[date, date], None]) -> None:
    """List consecutive missing dates as a group and partial dates individually."""
    with ui.element("section").classes("catalog-card").props('aria-label="Days with gaps"'):
        ui.html("Days with gaps", tag="h2").classes("catalog-heading")
        groups = []
        previous = None
        for day in days:
            if day.status == "partial":
                groups.append([day])
            elif day.status == "missing":
                if previous and previous.status == "missing":
                    groups[-1].append(day)
                else:
                    groups.append([day])
            previous = day
        if not groups:
            ui.label("No gaps in this window.").classes("catalog-muted")
            return
        with ui.element("ul").classes("gap-list").props("role=list"):
            for group in reversed(groups):
                first, last = group[0], group[-1]
                multiple = first != last
                span = f"{first.session_date} to {last.session_date}" if multiple else str(first.session_date)
                state = f"{len(group)} missing days" if multiple else DAY_STATES[first.status]
                with ui.element("li").props("role=listitem"):
                    row = ui.element("button").classes("gap-row").props('type=button')
                    row.on("click", lambda a=first.session_date, b=last.session_date: on_range(a, b), args=[])
                    with row:
                        ui.label(span)
                        state_label(first.status, state)
                        ui.label(f"{sum(day.stored_bars for day in group):,} / "
                                 f"{sum(day.expected_bars for day in group):,} bars").classes("catalog-muted")


def show_missing_dates(days: Sequence[Day], on_day: Callable[[date], None]) -> dict[date, ui.element]:
    """List the earliest ten dates with due gaps and return their toggle buttons."""
    if not days:
        return {}

    buttons = {}
    with ui.element("section").classes("catalog-card").props('aria-label="Missing dates"'):
        with ui.element("ul").classes("missing-list").props("role=list"):
            for day in days[:10]:
                missing = day.expected_bars - day.stored_bars
                count = f"{missing} missing {'bar' if missing == 1 else 'bars'}"
                with ui.element("li").props("role=listitem"):
                    button = ui.element("button").classes("missing-date")
                    button.props(f'type=button aria-pressed=false aria-label="{day.session_date}, {count}"')
                    button.on("click", lambda value=day.session_date: on_day(value), args=[])
                    with button:
                        ui.label(str(day.session_date))
                        ui.label(count).classes("catalog-muted")
                    buttons[day.session_date] = button
        if len(days) > 10:
            ui.label("...").classes("catalog-muted missing-overflow").props(
                'role=img aria-label="More missing dates" title="More missing dates"'
            )
    return buttons
