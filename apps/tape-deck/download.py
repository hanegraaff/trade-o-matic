"""The first-run download form and its local receipt."""

import asyncio
from dataclasses import replace
from datetime import date
import sqlite3

from nicegui import ui

from trade_o_matic.market_data.downloads import Downloads, Receipt, Request


def _receipt_text(receipt: Receipt) -> str:
    """Summarize the download result, including any dates that can be resumed."""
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


def show_download(downloads: Downloads, symbol: str | None = None) -> None:
    """Build an interactive download form, optionally prefilled with a pair."""
    busy = False
    empty_range = None

    async def submit(retry_gaps=False):
        """Validate the form, queue the request, and display its result.

        An explicit retry applies only to the same range that previously came back
        empty. The download can finish even if the browser stops waiting for it.
        """
        nonlocal busy, empty_range
        if busy:
            return
        try:
            if retry_gaps and empty_range is None:
                return
            if not start.value or not end.value:
                raise ValueError("Enter a start date and an end date.")
            request = Request(pair.value or "", date.fromisoformat(start.value), date.fromisoformat(end.value))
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
        for control in (pair, start, end, download):
            control.disable()
        status.set_text(f"Checking {request.symbol}…")
        status.set_visibility(True)
        try:
            receipt = await asyncio.shield(asyncio.wrap_future(downloads.submit(request)))
        except sqlite3.Error:
            status.set_text("Could not access the local price database. Check the data directory and try again.")
        else:
            status.set_text(_receipt_text(receipt))
            if not receipt.error and receipt.eligible and receipt.unresolved == receipt.eligible:
                empty_range = replace(request, retry_gaps=False)
                retry.set_visibility(True)
        finally:
            for control in (pair, start, end, download):
                control.enable()
            busy = False

    with ui.element("section").classes("download-card").props('aria-label="Download historical prices"'):
        with ui.element("div").classes("download-fields"):
            with ui.column().classes("gap-1"):
                ui.label("Pair").classes("field-caption")
                pair = ui.input(value=symbol or "").props('outlined dense aria-label="Pair" maxlength=32')
                pair.classes("w-full").on("keydown.enter", lambda: submit())
            with ui.column().classes("gap-1"):
                ui.label("Start date (UTC)").classes("field-caption")
                start = ui.input().props('type=date outlined dense aria-label="Start date (UTC)"').classes("w-full")
            with ui.column().classes("gap-1"):
                ui.label("End date (UTC)").classes("field-caption")
                end = ui.input().props('type=date outlined dense aria-label="End date (UTC)"').classes("w-full")
            download = ui.button("Download", on_click=lambda: submit(), icon="south").props("no-caps unelevated")
            download.classes("download-action")
        status = ui.label().props('role=status aria-live=polite').classes("download-status")
        status.set_visibility(False)
        retry = ui.button("Retry empty range", on_click=lambda: submit(True)).props("no-caps flat")
        retry.set_visibility(False)
        for control in (pair, start, end):
            control.on_value_change(lambda _: retry.set_visibility(False))
