# trade-o-matic

## tape-deck

**Choose the history you want. Let tape-deck work out what to fetch.**

A local market data orchestrator for Python research. Download closed 15-minute candles for Binance.US Spot pairs and keep a private copy for local research.

[Roadmap](ROADMAP.md) · [Detailed design](docs/superpowers/specs/2026-12-12-tape-deck-design.md) · Screenshots use synthetic data

Download candles, repair coverage gaps and explore the saved history with SQL or JupyterLab.

Binance.US Spot trades around the clock, so every full UTC day in the sample expects 96 candles, including weekends and holidays. Green marks complete data, striped amber marks partial data, and coral marks dates with zero saved candles. [Binance.US trading hours](https://www.binance.us/trading-rules)

![A 24/7 BTCUSD coverage calendar with three missing days and two partial days](docs/images/tape-deck/catalog.png)

### Run the first download

With Docker and the Compose plugin installed, create the private data directory.

```sh
mkdir -p .private/tape-deck/data
chmod 700 .private/tape-deck .private/tape-deck/data
export TAPE_DECK_UID="$(id -u)" TAPE_DECK_GID="$(id -g)"
docker compose up --build
```

Open <http://127.0.0.1:8080>, enter a Binance.US Spot pair such as `BTCUSD` and inclusive UTC dates, and click **Download**. The result shows the candles added, already saved and still missing. Weekends count. A candle becomes eligible when its 15-minute interval closes.

After the first candle is saved, tape-deck opens the coverage catalog. Choose a saved pair, move between twelve-month windows, or select UTC days to download just those dates. Click a gap row to load its bounds into the date inputs. The earliest ten gap dates are available as shortcuts. **Add pair** opens the download form. Browsing saved coverage uses the local database.

Open **SQL workspace** from the catalog to run **Latest prices**, **Gap days**, **Missing intervals** or **Bars per day** for the selected pair. Edit the preset or query any of the four relations listed under **SQLite schema**. The workspace binds `:pair` to the selected pair. Queries run offline against saved data, with a two-second limit and a preview of up to 100 rows. Custom queries support a set of built-in SQLite functions. SQL statements, individual values and rows have a 64 KiB limit.

The app uses Binance.US public market data without exchange credentials. Confirm your access and permission to retain data privately before downloading real candles. Private exchange verification is pending. [Binance.US candlestick endpoint](https://docs.binance.us/#get-candlestick-data)

SQLite lives in `.private/tape-deck/data/binance-us-spot.sqlite3` and survives container recreation. Existing databases from Sprint 1 are preserved in their original files. Set `TAPE_DECK_DATA_DIR` to use another private directory. Set `TAPE_DECK_RATE_LIMIT` to a positive value below 180 to reduce the per-minute request budget. Dates begin on January 1, 2017. Actual history varies by pair.

### Open the saved history in JupyterLab

Create both private directories and start the optional research profile.

```sh
mkdir -p .private/tape-deck/data .private/tape-deck/notebooks
chmod 700 .private/tape-deck .private/tape-deck/data .private/tape-deck/notebooks
export TAPE_DECK_UID="$(id -u)" TAPE_DECK_GID="$(id -g)"
docker compose --profile research up --build --detach
docker compose --profile research logs --follow jupyter
```

When the generated token appears, press Ctrl+C to stop following the logs. The containers keep running. Open <http://127.0.0.1:8888> and enter the token. Keep the token private. Save a range in tape-deck, then copy the [example notebook](research/getting_started.ipynb) into your notebook directory.

```sh
docker compose --profile research cp jupyter:/opt/tape-deck/getting_started.ipynb \
  "${TAPE_DECK_NOTEBOOK_DIR:-.private/tape-deck/notebooks}/getting_started.ipynb"
```

Open the copy in JupyterLab and edit its pair and dates. The notebook demonstrates `read_bars`, `read_coverage`, `read_daily_coverage` and direct SQLite. The Python readers return ordered DataFrames for inclusive UTC dates. A range beyond the saved history returns the available rows, and a disjoint range returns an empty DataFrame with the same columns. Prices and volumes are exact decimal strings. Coverage shows the saved snapshot.

After saving data, run `docker compose stop tape-deck` to keep working with JupyterLab offline. Compose mounts the data directory read-only and keeps notebook edits in a separate writable directory. Set `TAPE_DECK_NOTEBOOK_DIR` or `TAPE_DECK_JUPYTER_PORT` to change the notebook directory or loopback port. Create custom directories before starting Compose. For Python outside Docker, install `.[research]` and set `TAPE_DECK_DATABASE` to the saved SQLite file.

### Run the tests

Use Python 3.11 or newer and install the app, test dependencies and Chromium.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e '.[app,research,test]'
python3 -m playwright install chromium
python3 -m unittest discover -s tests -v
```

With Docker running, set `TAPE_DECK_TEST_DOCKER=1` for the same command to include the app and JupyterLab container checks. CI runs the browser and container tests with synthetic responses.

### One request from you

![First launch with a pair, two UTC dates and Download](docs/images/tape-deck/first-run.png)

```mermaid
flowchart LR
    A[Pair and UTC dates] --> B{All saved?}
    B -->|Yes| C[Ready for research]
    B -->|No| D[Batch gaps]
    D --> E[Fetch and save pages]
    E --> C
```

The planner checks for closed UTC candles, skips saved prices and picks up after interruptions. A fully covered range costs **zero API calls**.

### Five days with gaps

In this sample year, 292 of 35,040 fifteen-minute candles are missing. Three request windows cover all five days. Choose a subset or fill them all. Any gap Binance.US can’t fill stays visible.

![Three consecutive days and one separate partial day selected for repair](docs/images/tape-deck/selection.png)

### One local copy

```mermaid
flowchart LR
    A[Python app in Docker] --> B[(SQLite)]
    B --> C[Coverage map]
    B --> D[SQL workspace]
    B --> E[JupyterLab]
```

SQL and JupyterLab read the same saved prices offline.

<details>
<summary>Preview the SQL workspace</summary>

![A read-only SQL query returns the same five days with gaps](docs/images/tape-deck/sql.png)

</details>
