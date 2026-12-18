"""Explore saved prices and coverage with ticker presets or custom SQL."""

import sqlite3
from urllib.parse import urlencode

from nicegui import run, ui

from trade_o_matic.market_data.queries import PRESETS, PUBLIC_SCHEMA, Queries, QueryError, QueryResult
from trade_o_matic.market_data.store import Store

STYLES = """
    .sql-title { justify-content: space-between; align-items: center; }
    .sql-title h2, .sql-title .catalog-heading { margin: 0; }
    .sql-presets { gap: 8px; }
    .sql-presets .q-btn { border-radius: 30px; }
    .sql-editor textarea {
        min-height: 160px; font: 14px/1.65 ui-monospace, monospace; tab-size: 4;
    }
    .sql-schema { margin: 0; }
    .sql-schema dt { margin-top: 16px; font: 700 15px/1.4 ui-monospace, monospace; }
    .sql-schema dd { margin: 4px 0 0; color: #4b6159; overflow-wrap: anywhere; }
    .sql-results .q-table th { background: #edf2ef; font-weight: 680; }
    .sql-results .q-table td { font-family: ui-monospace, monospace; overflow-wrap: anywhere; }
    .sql-results .q-table td, .sql-results .q-table th {
        white-space: pre-wrap; min-width: calc(10ch + 20px); max-width: 34ch; padding-inline: 10px;
    }
"""


async def show_sql_workspace(store: Store, requested_pair: str) -> None:
    """Render a workspace that reads saved snapshots without starting downloads."""
    with ui.element("main").classes("catalog"):
        try:
            datasets = await run.io_bound(store.catalog)
        except sqlite3.Error:
            ui.link("Data catalog", "/")
            ui.label("Could not access the local price database. Check the data directory and reload.").props(
                "role=alert"
            )
            return
        symbols = [item.symbol for item in datasets]
        selected = requested_pair if requested_pair in symbols else next(iter(symbols), None)
        queries = Queries(store.path)

        def update_presets() -> None:
            """Indicate which preset matches the current editor contents."""
            for name, button in preset_buttons.items():
                if editor.value == PRESETS[name]:
                    button.props('aria-pressed=true color=green-1 text-color=green-10', remove="outline")
                else:
                    button.props("aria-pressed=false outline color=primary text-color=primary")

        def load_preset(name: str) -> None:
            """Load a pair-bound query and remove the previous results."""
            editor.set_value(PRESETS[name])
            clear_results()

        def change_pair() -> None:
            """Update the catalog link and remove results for a previous pair."""
            back.props(f'href="/?{urlencode({"pair": pair.value})}"')
            clear_results()

        def clear_results() -> None:
            """Reset displayed results and their status before the next run."""
            result_body.clear()
            status.set_text("")

        async def execute() -> None:
            """Run an immutable submission off the event loop and display its outcome."""
            if not submit.enabled:
                return
            sql = editor.value
            params = {"symbol": pair.value, "pair": pair.value}
            submit.disable()
            editor.disable()
            pair.disable()
            for button in preset_buttons.values():
                button.disable()
            clear_results()
            status.set_text("Running query…")
            try:
                result = await run.io_bound(queries.preview_sql, sql, params)
                with result_body:
                    _show_result(result)
                row_count = len(result.rows)
                suffix = " · truncated" if result.truncated else ""
                status.set_text(f"{row_count} {'row' if row_count == 1 else 'rows'}{suffix}")
            except QueryError as error:
                status.set_text(str(error))
            finally:
                submit.enable()
                editor.enable()
                pair.set_enabled(bool(symbols))
                for button in preset_buttons.values():
                    button.set_enabled(bool(symbols))

        with ui.element("div").classes("catalog-top"):
            back = ui.link("Data catalog", f"/?pair={selected}" if selected else "/")
            ui.label("Read-only · 100-row preview").classes("catalog-muted")

        with ui.element("div").classes("catalog-layout"):
            with ui.element("div").classes("catalog-stack"):
                with ui.element("section").classes("catalog-card").props('aria-label="SQL editor"'):
                    with ui.row().classes("sql-title w-full"):
                        ui.html("SQL query", tag="h2").classes("catalog-heading")
                        pair = ui.select(symbols, value=selected, on_change=change_pair).props(
                            'outlined dense aria-label="SQL ticker"'
                        )
                        pair.set_enabled(bool(symbols))
                    with ui.row().classes("sql-presets q-mt-md"):
                        preset_buttons = {
                            name: ui.button(name, on_click=lambda name=name: load_preset(name)).props(
                                "outline no-caps"
                            ).set_enabled(bool(symbols))
                            for name in PRESETS
                        }
                    editor = ui.textarea(value=PRESETS["Latest prices"] if symbols else "SELECT * FROM catalog",
                                         on_change=update_presets).props(
                        'outlined aria-label="SQL query" spellcheck=false'
                    ).classes("sql-editor w-full q-mt-md")
                    update_presets()
                    submit = ui.button("Run query", icon="play_arrow", on_click=execute).props(
                        "unelevated no-caps"
                    ).classes("q-mt-md")

                with ui.element("section").classes("catalog-card").props('aria-label="Results"'):
                    with ui.row().classes("sql-title w-full"):
                        ui.html("Results", tag="h2").classes("catalog-heading")
                        status = ui.label().props('role=status aria-label="Query result"').classes("catalog-muted")
                    result_body = ui.element("div").classes("w-full")

            with ui.element("aside").classes("catalog-card self-start").props('aria-label="SQLite schema"'):
                ui.html("SQLite schema", tag="h2").classes("catalog-heading")
                with ui.element("dl").classes("sql-schema"):
                    for relation, columns in PUBLIC_SCHEMA.items():
                        ui.html(relation, tag="dt")
                        ui.html(", ".join(columns), tag="dd")


def _show_result(result: QueryResult) -> None:
    """Render SQL cells as text and keep duplicate column labels in order."""
    keys = [f"column_{index}" for index in range(len(result.columns))]
    columns = [{"name": key, "label": label, "field": key, "align": "left"}
               for key, label in zip(keys, result.columns)]
    rows = [
        {"row_id": index, **dict(zip(keys, map(_cell_text, row)))}
        for index, row in enumerate(result.rows)
    ]
    ui.table(columns=columns, rows=rows, row_key="row_id", pagination=0).props(
        'flat bordered dense hide-bottom no-data-label="No matching rows"'
    ).classes("sql-results w-full q-mt-md")


def _cell_text(value) -> str:
    """Preserve exact prices and distinguish SQL NULL and binary data in the preview."""
    if value is None:
        return "NULL"
    if isinstance(value, bytes):
        return f"X'{value.hex()}'"
    return str(value)
