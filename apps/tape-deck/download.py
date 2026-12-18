"""The first-run download form and its local receipt."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import date
import sqlite3

from nicegui import events, ui

from trade_o_matic.market_data.downloads import Downloads, Receipt, Request
from trade_o_matic.market_data.schedule import EASTERN


@dataclass(frozen=True, slots=True)
class RangeDraft:
    """Save the editable dates and whether a gap row set their exact bounds."""

    values: tuple[str | None, str | None]
    gap: tuple[date, date] | None


@dataclass(frozen=True, slots=True)
class RangeForm:
    """Controls the calendar and gap rows can use on the visible download form."""

    select: Callable[[frozenset[date], bool], None]
    load_gap: Callable[[date, date], None]
    is_busy: Callable[[], bool]
    draft: Callable[[], RangeDraft]


def _receipt_text(receipt: Receipt) -> str:
    """Format the user-facing download result and any recovery instructions."""
    if not receipt.eligible:
        return "No eligible bars are due for these dates."

    lines = []
    if receipt.error:
        lines.append(receipt.error)
        if receipt.unchecked_days:
            days = receipt.unchecked_days
            span = str(days[0]) if len(days) == 1 else f"{days[0]} to {days[-1]}"
            lines.append(f"Unfinished dates within {span}. Download again to resume.")
    elif receipt.unresolved == receipt.eligible:
        lines.append("Alpaca returned no bars for these dates.")

    added_unit = "bar" if receipt.added == 1 else "bars"
    lines.append(
        f"{receipt.added:,} {added_unit} added · {receipt.already_stored:,} already saved · "
        f"{receipt.unresolved:,} missing"
    )
    lines.append(f"{receipt.windows:,} request windows · {receipt.attempts:,} HTTP attempts")
    return "\n".join(lines)


def show_download(
    downloads: Downloads, symbol: str | None = None, *, dates: tuple[date, date] | None = None,
    on_receipt: Callable[[Request, Receipt, frozenset[date]], Awaitable[bool]] | None = None,
    initial: tuple[Request, Receipt] | None = None,
    draft: RangeDraft | None = None,
    on_clear: Callable[[], None] | None = None,
    visible_repair: Request | None = None,
) -> RangeForm:
    """Show a ticker entry form or a range form bound to a saved ticker."""
    busy = False
    empty_range = None
    selected = frozenset()
    can_download = True
    gap_range = draft.gap if draft else None
    default_action = "Download range" if symbol else "Download"

    def update_controls() -> None:
        """Keep the range inputs and action in sync with selection and job state."""
        for control in fields:
            control.set_enabled(not busy and not selected)
        download.set_enabled(not busy and can_download)
        if fill_gaps is not None:
            fill_gaps.set_enabled(not busy and visible_repair is not None)
        count = len(selected)
        download.set_text(f"Download {count} {'day' if count == 1 else 'days'}" if count else default_action)
        if clear is not None:
            clear.set_visibility(bool(selected))
            clear.set_enabled(not busy)

    def select(days: frozenset[date], has_gaps: bool) -> None:
        """Use exactly the checked dates while keeping the draft range intact."""
        nonlocal selected, can_download
        selected = days
        can_download = not days or has_gaps
        retry.set_visibility(not days and empty_range is not None)
        update_controls()

    def load_gap(first: date, last: date) -> None:
        """Copy the gap bounds into the editable inputs and allow checked slots to retry."""
        nonlocal gap_range
        edited(None)
        start.set_value(str(first))
        end.set_value(str(last))
        gap_range = first, last

    def edited(_) -> None:
        """Treat later edits as an ordinary range request."""
        nonlocal gap_range, empty_range
        gap_range = None
        empty_range = None
        retry.set_visibility(False)

    def is_busy() -> bool:
        """Return whether the form is waiting on a download."""
        return busy

    def save_draft() -> RangeDraft:
        """Keep the editable range and its retry intent when selected days run."""
        return RangeDraft((start.value, end.value), gap_range)

    def show_receipt(request: Request, receipt: Receipt) -> None:
        """Show the outcome and permit an explicit retry of completed empty checks."""
        nonlocal empty_range
        status.set_text(_receipt_text(receipt))
        status.set_visibility(True)
        if request.dates is None and not receipt.error and receipt.eligible and receipt.unresolved == receipt.eligible:
            empty_range = replace(request, retry_gaps=False)
            retry.set_visibility(True)

    async def submit(retry_gaps: bool = False, *, request: Request | None = None,
                     input_values: list[str] | None = None) -> None:
        """Synchronize the submitted fields, validate dates and publish the download receipt."""
        nonlocal busy, empty_range
        if busy or download.is_deleted or (request is None and not can_download):
            return
        submitted_selection = selected if request is None else frozenset()
        try:
            if request is None and selected:
                request = Request(symbol, min(selected), max(selected), dates=selected, retry_gaps=True)
            elif request is None:
                # The browser can display a restored or edited native input value
                # before Quasar emits a model update. Submit the values as displayed.
                if input_values is not None:
                    for field, value in zip(fields, input_values, strict=True):
                        if (field.value or "") != value:
                            field.set_value(value)
                if not start.value or not end.value:
                    raise ValueError("Enter a start date and an end date.")
                bounds = date.fromisoformat(start.value), date.fromisoformat(end.value)
                request = Request(symbol or pair.value or "", *bounds)
                if retry_gaps and request != empty_range:
                    return
                if retry_gaps or bounds == gap_range:
                    request = replace(request, retry_gaps=True)
        except ValueError as error:
            status.set_text(str(error))
            status.set_visibility(True)
            return

        busy = True
        empty_range = None
        retry.set_visibility(False)
        update_controls()
        status.set_text(f"Checking {request.symbol}…")
        status.set_visibility(True)
        try:
            receipt = await asyncio.shield(asyncio.wrap_future(downloads.submit(request)))
            if not on_receipt or not await on_receipt(request, receipt, submitted_selection):
                show_receipt(request, receipt)
        except sqlite3.Error:
            status.set_text("Could not access the local price database. Check the data directory and try again.")
        finally:
            busy = False
            if not download.is_deleted:
                update_controls()

    async def submit_fields(event: events.GenericEventArguments) -> None:
        """Submit the native form values captured by the browser's action event."""
        await submit(input_values=event.args)

    async def retry_fields(event: events.GenericEventArguments) -> None:
        """Retry an empty range only if its displayed fields still match."""
        await submit(True, input_values=event.args)

    fields = []
    pair = None
    if initial and initial[0].dates is None:
        dates = initial[0].start, initial[0].end
    if dates is None:
        today = downloads.now().astimezone(EASTERN).date()
        dates = (today, today)
    values = tuple(map(str, dates))
    if draft:
        values = draft.values
    classes = "download-card catalog-card" if symbol else "download-card"
    with ui.element("section").classes(classes).props('aria-label="Download historical prices"'):
        if symbol:
            ui.html("Date range", tag="h2").classes("catalog-heading")
        else:
            ui.label("Alpaca SIP · U.S. equities · Regular trading sessions").classes("catalog-muted q-mb-md")
        with ui.element("div").classes("download-fields"):
            if not symbol:
                with ui.column().classes("gap-1"):
                    ui.label("Ticker").classes("field-caption")
                    pair = ui.input().props('outlined dense aria-label="Ticker" maxlength=16')
                    pair.classes("w-full")
                    fields.append(pair)
            for index, label in enumerate(("Start date (ET)", "End date (ET)")):
                with ui.column().classes("gap-1"):
                    ui.label(label).classes("field-caption")
                    field = ui.input(value=values[index])
                    field.props(f'type=date outlined dense aria-label="{label}"').classes("w-full")
                    fields.append(field)
            start, end = fields[-2:]
            download = ui.button(default_action, icon="south")
            download.props("no-caps unelevated").classes("download-action")
        clear = ui.button("Clear selection", on_click=on_clear).props("no-caps flat") if on_clear else None
        fill_gaps = None
        if symbol:
            fill_gaps = ui.button(
                "Fill all gaps", on_click=(lambda: submit(request=visible_repair)) if visible_repair else None,
            ).props("no-caps flat")
        status = ui.label().props('role=status aria-label="Download result" aria-live=polite').classes("download-status")
        status.set_visibility(False)
        retry = ui.button("Retry empty range").props("no-caps flat")
        retry.set_visibility(False)
        native_values = ", ".join(f"document.getElementById('{field.html_id}').value" for field in fields)
        capture_fields = f"() => emit([{native_values}])"
        download.on("click", submit_fields, js_handler=capture_fields)
        retry.on("click", retry_fields, js_handler=capture_fields)
        if pair is not None:
            pair.on("keydown.enter", submit_fields, js_handler=capture_fields)
        for field in fields:
            field.on_value_change(edited)
        if initial:
            request, receipt = initial
            if request.dates is None and request.retry_gaps and receipt.error:
                gap_range = request.start, request.end
            show_receipt(request, receipt)
        update_controls()
    return RangeForm(select, load_gap, is_busy, save_draft)
