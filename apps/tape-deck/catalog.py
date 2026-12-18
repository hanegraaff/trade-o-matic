"""Browse local ticker history and open the shared range download form."""

from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date
import sqlite3

from nicegui import run, ui

from calendar_view import DAY_STATES, STYLES as CALENDAR_STYLES
from calendar_view import month_end, shift_month, show_gaps, show_map, show_missing_dates, state_label
from download import RangeDraft, show_download
from trade_o_matic.market_data.downloads import Downloads, Receipt, Request
from trade_o_matic.market_data.store import Dataset, Day
from trade_o_matic.market_data.schedule import EASTERN

STYLES = CALENDAR_STYLES + """
    .catalog { width: min(1500px, 100%); padding: 28px clamp(16px, 4vw, 52px) 40px; margin: 0 auto; }
    .catalog-top, .catalog-picker, .catalog-pager { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .catalog-top { justify-content: space-between; margin-bottom: 22px; }
    .catalog-picker .q-select { min-width: 215px; }
    .catalog-pair { margin: 0 0 2px; font: 700 clamp(23px, 4vw, 32px)/1.15 system-ui, sans-serif; }
    .catalog-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(270px, 0.38fr); gap: 20px; }
    .catalog-stack { display: flex; flex-direction: column; min-width: 0; gap: 20px; }
    .catalog-card {
        width: 100%; min-width: 0; padding: clamp(15px, 2vw, 24px); background: white;
        border: 1px solid #d4dfd8; border-radius: 13px;
    }
    .catalog-heading { margin: 0 0 7px; font-size: 22px; font-weight: 720; line-height: 1.2; }
    .catalog-muted { color: #4b6159; }
    .catalog .nicegui-link { color: #0e5a44; text-underline-offset: 3px; }
    .coverage-as-of { display: block; margin-top: 4px; font-size: 12px; }
    .catalog .download-card { margin: 0; }
    .catalog .download-fields { grid-template-columns: 1fr; gap: 13px; }
    .catalog .download-action { background: #eff7f2 !important; color: #0e5a44 !important; border: 1px solid #a3c7b5; }
    .catalog .q-field--disabled .q-field__control { background: #ecefeb; }
    @media (max-width: 1130px) {
        .catalog-layout { grid-template-columns: minmax(0, 1fr); }
    }
"""


async def show_catalog(downloads: Downloads, pair: str = "") -> None:
    """Load the requested saved ticker, the first saved ticker, or the download form."""
    store = downloads.store
    generation = 0
    database_error = "Could not access the local price database. Check the data directory and reload."

    def evaluate() -> list[Dataset]:
        """Advance persisted coverage and read the saved ticker list."""
        store.refresh_coverage(downloads.now())
        return store.catalog()

    def redraw(symbol: str | None, page: int = 0, *, adding: bool = False,
               receipt: Receipt | None = None, request: Request | None = None,
               draft: RangeDraft | None = None, selection: frozenset[date] = frozenset()) -> None:
        """Replace the current browser view with fresh navigation state."""
        container.clear()
        with container:
            screen(symbol, page, adding=adding, receipt=receipt, request=request, draft=draft, selection=selection)

    def screen(symbol: str | None = None, page: int = 0, *, adding: bool = False,
               receipt: Receipt | None = None, request: Request | None = None,
               draft: RangeDraft | None = None, selection: frozenset[date] = frozenset()) -> None:
        """Render one pair and page, or the initial and add-pair forms."""
        nonlocal generation
        generation += 1
        version = generation

        async def finished(submitted: Request, result: Receipt, submitted_selection: frozenset[date]) -> bool:
            """Refresh saved coverage after a download if this screen is still current."""
            updated = await run.io_bound(evaluate)
            if version != generation:
                return True
            saved = next((item for item in updated if item.symbol == submitted.symbol), None)
            if saved and ((symbol == saved.symbol and not adding) or result.added or result.already_stored):
                same_end = dataset and saved.requested_end == dataset.requested_end and not adding
                redraw(saved.symbol, page if same_end else 0, receipt=result, request=submitted,
                       draft=form.draft() if dataset and not adding else None,
                       selection=submitted_selection if result.error else frozenset())
                return True
            return False

        with store.snapshot() as snapshot:
            datasets = snapshot.catalog()
            dataset = next((item for item in datasets if item.symbol == symbol), None)
            if dataset and not adding:
                first_month = dataset.requested_start.replace(day=1)
                last_month = dataset.requested_end.replace(day=1)
                end_month = shift_month(last_month, -12 * page)
                start_month = max(first_month, shift_month(end_month, -11))
                first = max(dataset.requested_start, start_month)
                last = min(dataset.requested_end, month_end(end_month))
                days = snapshot.days(dataset.symbol, first, last)
        if adding or not dataset:
            if datasets:
                back = dataset.symbol if dataset else datasets[0].symbol
                ui.button("Back to catalog", icon="west", on_click=lambda: redraw(back, page)).props(
                    "flat no-caps"
                ).classes("q-ma-md")
            show_download(downloads, on_receipt=finished)
            return

        missing = [day for day in days if day.stored_bars < day.expected_bars]
        gap_days = frozenset(day.session_date for day in missing)
        selected: frozenset[date] = frozenset()

        def select(dates: frozenset[date]) -> None:
            """Synchronize the calendar, missing-date shortcuts and download form."""
            nonlocal selected
            for day in selected ^ dates:
                pressed = f"aria-pressed={'true' if day in dates else 'false'}"
                cells[day].props(pressed)
                if day in shortcuts:
                    shortcuts[day].props(pressed)
            selected = dates
            form.select(selected, bool(selected & gap_days))

        def toggle(day: date) -> None:
            """Toggle one trading date without changing other selections."""
            if version == generation and not form.is_busy():
                select(selected ^ {day})

        def prefill(first_day: date, last_day: date) -> None:
            """Replace the current selection with an editable gap range."""
            if version == generation and not form.is_busy():
                select(frozenset())
                form.load_gap(first_day, last_day)

        with ui.element("div").classes("catalog"):
            with ui.element("div").classes("catalog-top"):
                with ui.element("div").classes("catalog-picker"):
                    with ui.column().classes("gap-1"):
                        ui.html(dataset.symbol, tag="h2").classes("catalog-pair")
                        ui.label(f"{dataset.source} {dataset.feed.upper()} · U.S. equities · {dataset.interval_minutes} min · Regular hours ET").classes("catalog-muted")
                    ui.select(
                        {item.symbol: f"{item.symbol} · {item.complete_days:,} complete days" for item in datasets},
                        value=dataset.symbol, on_change=lambda event: redraw(event.value),
                    ).props('outlined dense aria-label="Saved ticker"')
                    ui.button("Add ticker", icon="add", on_click=lambda: redraw(dataset.symbol, page, adding=True)).props(
                        "flat no-caps"
                    )
                    ui.link("SQL workspace", f"/sql?pair={dataset.symbol}")
                with ui.element("div").classes("catalog-pager"):
                    ui.button(icon="chevron_left", on_click=lambda: redraw(symbol, page + 1)).props(
                        'flat round aria-label="Previous year"'
                    ).set_enabled(first_month < start_month)
                    ui.label(f"{start_month:%B %Y} — {end_month:%B %Y}" if start_month != end_month
                             else f"{end_month:%B %Y}").classes("catalog-muted")
                    ui.button(icon="chevron_right", on_click=lambda: redraw(symbol, page - 1)).props(
                        'flat round aria-label="Next year"'
                    ).set_enabled(page > 0)
            with ui.element("div").classes("catalog-layout"):
                with ui.element("div").classes("catalog-stack"):
                    cells = _show_coverage(first, last, days, dataset, toggle)
                    show_gaps(days, prefill)
                with ui.element("aside").classes("catalog-stack"):
                    visible_repair = (
                        Request(dataset.symbol, first, last, dates=frozenset(cells), retry_gaps=True)
                        if gap_days else None
                    )
                    form = show_download(downloads, dataset.symbol, dates=(first, last), on_receipt=finished,
                                         initial=(request, receipt) if request and receipt else None,
                                         draft=draft, on_clear=lambda: select(frozenset()),
                                         visible_repair=visible_repair)
                    shortcuts = show_missing_dates(missing, toggle)
        if selection:
            select(selection.intersection(cells))

    try:
        datasets = await run.io_bound(evaluate)
        container = ui.element("div").classes("w-full")
        first_pair = datasets[0].symbol if datasets else None
        redraw(next((item.symbol for item in datasets if item.symbol == pair), first_pair))
    except sqlite3.Error:
        ui.label(database_error).props("role=alert")


def _show_coverage(first: date, last: date, days: Sequence[Day], dataset: Dataset,
                   toggle: Callable[[date], None]) -> dict[date, ui.element]:
    """Render coverage totals, evaluation time, legend and calendar."""
    stored = sum(day.stored_bars for day in days)
    expected = sum(day.expected_bars for day in days)
    counts = Counter(day.status for day in days)
    with ui.element("section").classes("catalog-card").props('aria-label="Bar coverage"'):
        ui.html("Bar coverage", tag="h2").classes("catalog-heading")
        ui.label(f"{stored:,} of {expected:,} bars · {expected - stored:,} missing bars · {len(days):,} trading days")
        ui.label(f"Evaluated {dataset.evaluated_at_utc.astimezone(EASTERN):%Y-%m-%d %H:%M} ET").classes("catalog-muted coverage-as-of")
        cells = show_map(first, last, {day.session_date: day for day in days}, toggle)
        with ui.element("div").classes("coverage-legend"):
            for state in ("complete", "partial", "missing", "in_progress"):
                state_label(state, f"{DAY_STATES[state]} {counts[state]:,}")
            state_label("closed", DAY_STATES["closed"])
            state_label("pending", DAY_STATES["pending"])
    return cells
