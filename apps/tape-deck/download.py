"""The first-run download form and its local receipt."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import date
import sqlite3

from nicegui import ui

from trade_o_matic.market_data.downloads import Downloads, Receipt, Request


def _receipt_text(receipt: Receipt) -> str:
    """Format the user-facing download result and any recovery instructions."""
    if not receipt.eligible:
        return "No closed candles are due for these dates."

    lines = []
    if receipt.error:
        lines.append(receipt.error)
        if receipt.unchecked_days:
            days = receipt.unchecked_days
            span = str(days[0]) if len(days) == 1 else f"{days[0]} to {days[-1]}"
            lines.append(f"Unfinished dates within {span}. Download again to resume.")
    elif receipt.unresolved == receipt.eligible:
        lines.append("Binance.US returned no candles for these dates. You can retry the empty range.")

    lines.append(
        f"{receipt.added:,} candles added · {receipt.already_stored:,} already saved · "
        f"{receipt.unresolved:,} missing"
    )
    lines.append(f"{receipt.windows:,} request windows · {receipt.attempts:,} HTTP attempts")
    return "\n".join(lines)


def show_download(
    downloads: Downloads, symbol: str | None = None, *, dates: tuple[date, date] | None = None,
    on_receipt: Callable[[Request, Receipt], Awaitable[bool]] | None = None,
    initial: tuple[Request, Receipt] | None = None,
) -> None:
    """Show a pair entry form or a range form bound to a saved pair."""
    busy = False
    empty_range = None

    def show_receipt(request: Request, receipt: Receipt) -> None:
        """Show the outcome and permit an explicit retry of completed empty checks."""
        nonlocal empty_range
        status.set_text(_receipt_text(receipt))
        status.set_visibility(True)
        if not receipt.error and receipt.eligible and receipt.unresolved == receipt.eligible:
            empty_range = replace(request, retry_gaps=False)
            retry.set_visibility(True)

    async def submit(retry_gaps=False):
        """Validate the dates, wait for the download and publish its receipt."""
        nonlocal busy, empty_range
        if busy:
            return
        try:
            if retry_gaps and empty_range is None:
                return
            if not start.value or not end.value:
                raise ValueError("Enter a start date and an end date.")
            request = Request(symbol or pair.value or "", date.fromisoformat(start.value), date.fromisoformat(end.value))
            if retry_gaps:
                if request != empty_range:
                    return
                request = replace(request, retry_gaps=True)
        except ValueError as error:
            status.set_text(str(error))
            status.set_visibility(True)
            return

        busy = True
        empty_range = None
        retry.set_visibility(False)
        for control in [*fields, download]:
            control.disable()
        status.set_text(f"Checking {request.symbol}…")
        status.set_visibility(True)
        try:
            receipt = await asyncio.shield(asyncio.wrap_future(downloads.submit(request)))
            if not on_receipt or not await on_receipt(request, receipt):
                show_receipt(request, receipt)
        except sqlite3.Error:
            status.set_text("Could not access the local price database. Check the data directory and try again.")
        finally:
            if not download.is_deleted:
                for control in [*fields, download]:
                    control.enable()
            busy = False

    fields = []
    pair = None
    if initial:
        dates = initial[0].start, initial[0].end
    classes = "download-card catalog-card" if symbol else "download-card"
    with ui.element("section").classes(classes).props('aria-label="Download historical prices"'):
        if symbol:
            ui.html("Date range", tag="h2").classes("catalog-heading")
        with ui.element("div").classes("download-fields"):
            if not symbol:
                with ui.column().classes("gap-1"):
                    ui.label("Pair").classes("field-caption")
                    pair = ui.input().props('outlined dense aria-label="Pair" maxlength=32')
                    pair.classes("w-full").on("keydown.enter", lambda: submit())
                    fields.append(pair)
            for index, label in enumerate(("Start date (UTC)", "End date (UTC)")):
                with ui.column().classes("gap-1"):
                    ui.label(label).classes("field-caption")
                    field = ui.input(value=str(dates[index]) if dates else None)
                    field.props(f'type=date outlined dense aria-label="{label}"').classes("w-full")
                    fields.append(field)
            start, end = fields[-2:]
            download = ui.button("Download range" if symbol else "Download", on_click=lambda: submit(), icon="south")
            download.props("no-caps unelevated").classes("download-action")
        status = ui.label().props('role=status aria-label="Download result" aria-live=polite').classes("download-status")
        status.set_visibility(False)
        retry = ui.button("Retry empty range", on_click=lambda: submit(True)).props("no-caps flat")
        retry.set_visibility(False)
        for field in fields:
            field.on_value_change(lambda _: retry.set_visibility(False))
        if initial:
            show_receipt(*initial)
