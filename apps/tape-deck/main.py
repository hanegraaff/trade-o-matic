"""Local web entry point for tape-deck."""

import logging
import os
from pathlib import Path

from nicegui import app, ui

from catalog import STYLES as CATALOG_STYLES, show_catalog
from sql_workspace import STYLES as SQL_STYLES, show_sql_workspace
from trade_o_matic.market_data.alpaca import Alpaca
from trade_o_matic.market_data.downloads import Downloads
from trade_o_matic.market_data.store import DATABASE_NAME, Store

STYLES = """
    body { background: #f4f5f1; color: #18332e; font-family: system-ui, sans-serif; }
    .nicegui-content { padding: 0; gap: 0; }
    .masthead {
        width: 100%; background: #142f2a; color: #f4faf7;
        display: flex; align-items: center; gap: 14px;
        min-height: 66px; padding: 0 clamp(22px, 4vw, 52px);
    }
    .wordmark { margin: 0; font-size: 20px; font-weight: 720; line-height: 1.2; }
    .brand-mark { display: flex; align-items: end; gap: 3px; height: 24px; }
    .brand-mark span { width: 4px; background: #a7dbc5; border-radius: 3px; }
    .brand-mark span:nth-child(1) { height: 11px; }
    .brand-mark span:nth-child(2) { height: 16px; margin-bottom: 2px; }
    .brand-mark span:nth-child(3) { height: 16px; margin-bottom: 5px; }
    .brand-mark span:nth-child(4) { height: 12px; margin-bottom: 10px; }
    .download-card {
        width: min(830px, calc(100% - 32px)); margin: clamp(26px, 6vw, 70px) auto;
        background: #fff; border: 1px solid #d4dfd8; border-radius: 13px;
        padding: clamp(18px, 3vw, 30px);
    }
    .download-fields {
        display: grid; grid-template-columns: minmax(0, 0.9fr) repeat(2, minmax(0, 1.12fr)) minmax(0, 0.98fr);
        gap: 16px; align-items: end;
    }
    .field-caption { font-size: 13px; font-weight: 650; color: #4b6159; }
    .q-field--outlined .q-field__control { border-radius: 6px; }
    .q-field--dense .q-field__control, .q-field--dense .q-field__marginal { height: 44px; }
    .q-field--outlined .q-field__control::before { border-color: #b8c8bf; }
    .download-action { min-height: 44px; border-radius: 6px; font-weight: 670; }
    .download-action .q-btn__content { flex-direction: row-reverse; justify-content: space-between; }
    .download-action .q-icon { margin: 0; font-size: 17px; }
    .download-status {
        white-space: pre-line; margin-top: 20px; padding-top: 14px;
        border-top: 1px solid #d4dfd8; line-height: 1.65; color: #355047;
    }
    @media (max-width: 660px) {
        .download-fields { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 390px) {
        .download-fields { grid-template-columns: minmax(0, 1fr); gap: 12px; }
    }
"""


def _masthead(styles: str) -> None:
    """Apply the tape-deck palette and render the shared header."""
    ui.colors(primary="#10694f")
    ui.add_css(STYLES + CATALOG_STYLES + styles)
    with ui.element("header").classes("masthead"):
        with ui.element("div").classes("brand-mark").props("aria-hidden=true"):
            for _ in range(4):
                ui.element("span")
        ui.html("tape-deck", tag="h1").classes("wordmark")


def run(downloads: Downloads, *, port: int = 8080) -> None:
    """Serve the tape-deck UI and close its resources on shutdown."""
    @ui.page("/")
    async def index(pair: str = ""):
        """Show the requested saved pair or the empty-store download form."""
        _masthead("")
        await show_catalog(downloads, pair)

    @ui.page("/sql")
    async def sql_workspace(pair: str = ""):
        """Open the offline SQL workspace for the requested saved pair."""
        _masthead(SQL_STYLES)
        await show_sql_workspace(downloads.store, pair)

    def close():
        """Finish queued work and close the data client."""
        downloads.close()
        downloads.provider.close()

    app.on_shutdown(close)
    ui.run(host=os.environ.get("TAPE_DECK_HOST", "127.0.0.1"), port=port, title="tape-deck",
           favicon="📈", show=False, reload=False, prod_js=True)


def main() -> None:
    """Start the local app with its configured database, credentials and request limit."""
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    rate = int(os.environ.get("TAPE_DECK_RATE_LIMIT", "180"))
    store = Store(Path(os.environ.get("TAPE_DECK_DATABASE", f"/data/{DATABASE_NAME}")))
    api_key_id = os.environ.get("APCA_API_KEY_ID", "").strip()
    api_secret_key = os.environ.get("APCA_API_SECRET_KEY", "").strip()
    token = ""
    if not (api_key_id or api_secret_key):
        token_path = Path(os.environ.get("TAPE_DECK_TOKEN_FILE", "/run/secrets/alpaca_token"))
        try:
            token = token_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            pass
    run(Downloads(store, Alpaca(token, api_key_id=api_key_id, api_secret_key=api_secret_key, limit=rate)))


if __name__ == "__main__":
    main()
