# trade-o-matic

## tape-deck

**Choose the history you want. Let tape-deck work out what to fetch.**

A local market data orchestrator for Python research. Named for the ticker tape that recorded trades and the deck that let you play a recording back.

[Roadmap](ROADMAP.md) · [Detailed design](docs/superpowers/specs/2026-12-12-tape-deck-design.md) · **Design preview** with synthetic data

> **Next up** · [Sprint 2](ROADMAP.md#sprint-2) will switch tape-deck to Binance.US Spot crypto pairs and UTC dates. The setup instructions below apply to Sprint 1. The synthetic previews show the original design.

![A year of NVDA prices with three missing days, two partial days and the market calendar](docs/images/tape-deck/catalog.png)

### Run the first download

With Docker and the Compose plugin installed, create the private data directory and secret file.

```sh
mkdir -p .private/tape-deck/data
chmod 700 .private/tape-deck .private/tape-deck/data
touch .private/tape-deck/alpaca-token
chmod 600 .private/tape-deck/alpaca-token
export TAPE_DECK_UID="$(id -u)" TAPE_DECK_GID="$(id -g)"
docker compose up --build
```

Open <http://127.0.0.1:8080>, enter a ticker and inclusive Eastern dates, and click **Download**. The result shows how many bars were added, how many were already saved, and how many are still missing. Submit a wider range to extend the history.

Leave the token file empty to start the app without provider access. For real downloads, confirm that your account supports data-scoped OAuth and permits private local retention, then place the pre-issued token in the file before starting the app. The provider smoke test is pending. [Alpaca OAuth scopes](https://docs.alpaca.markets/us/docs/using-oauth2-and-trading-api)

SQLite lives in `.private/tape-deck/data/prices.sqlite3` and survives container recreation. Set `TAPE_DECK_DATA_DIR` or `TAPE_DECK_TOKEN_FILE` to use other private paths. Set `TAPE_DECK_RATE_LIMIT` to a positive value below 180 to reduce the per-minute request budget. The XNYS calendar accepts dates from 1990 through 2050. Alpaca determines how far back data is available.

### Run the tests

Use Python 3.11 or newer and install the app, test dependencies and Chromium.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e '.[app,test]'
python3 -m playwright install chromium
python3 -m unittest discover -s tests -v
```

With Docker running, set `TAPE_DECK_TEST_DOCKER=1` for the same command to include the container recreation test. CI runs both browser tests. They use synthetic responses and require no Alpaca credential.

### One request from you

![First launch with a ticker, start date, end date and Download](docs/images/tape-deck/first-run.png)

```mermaid
flowchart LR
    A[Ticker and dates] --> B{All saved?}
    B -->|Yes| C[Ready for research]
    B -->|No| D[Batch gaps]
    D --> E[Fetch and save pages]
    E --> C
```

The planner checks regular trading hours, skips saved prices and picks up after interruptions. A fully covered range costs **zero API calls**.

### Five days with gaps

In this sample year, 82 of 6,502 fifteen-minute bars are missing. Three request windows cover all five days. Choose a subset or fill them all. Any gap Alpaca can’t fill stays visible.

![Three consecutive days and one separate partial day selected for repair](docs/images/tape-deck/selection.png)

### One local copy

```mermaid
flowchart LR
    A[Python app in Docker] --> B[(SQLite)]
    B --> C[Coverage map]
    B --> D[SQL workspace]
    B --> E[JupyterLab]
```

Read the same prices offline in SQL or Python. A notebook gets the rows on disk, even when it asks for a wider range.

```python
from trade_o_matic.market_data import read_bars

prices = read_bars("NVDA", "2026-10-01", "2026-10-31")
```

<details>
<summary>Preview the SQL workspace</summary>

![A read-only SQL query returns the same five days with gaps](docs/images/tape-deck/sql.png)

</details>
