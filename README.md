# trade-o-matic

[Proposed AWS research workflow](ROADMAP.md#proposed-milestone--research-with-dot-on-aws) · [Design and clickable preview](docs/superpowers/specs/2026-12-28-dot-research-design.md)

## tape-deck

**Choose the history you want. Let tape-deck work out what to fetch.**

A local market data orchestrator for Python research. Download 15-minute U.S. equity bars from Alpaca and keep a private copy for local research.

[Roadmap](ROADMAP.md) · [Detailed design](docs/superpowers/specs/2026-12-17-alpaca-equity-history-design.md) · Screenshots use synthetic data

Download bars, repair coverage gaps and explore the saved history with SQL or JupyterLab.

Regular U.S. equity sessions run from 9:30 a.m. to 4 p.m. Eastern Time, with 26 fifteen-minute bars on a normal day and 14 on a 1 p.m. early close. Closed dates are gray, complete sessions green, partial sessions striped amber, and missing sessions coral. [NYSE trading hours](https://www.nyse.com/trade/hours-calendars)

![Synthetic AAPL session coverage](docs/images/tape-deck/equity-catalog.png)

### Configure Alpaca API keys

In the directory containing `compose.yaml` that you use to run tape-deck, create a local environment file.

```sh
touch .env
chmod 600 .env
```

Open `.env` in your editor and set both values using the API key ID and secret from your Alpaca account dashboard.

```dotenv
APCA_API_KEY_ID=your_api_key_id
APCA_API_SECRET_KEY=your_api_secret_key
```

Docker Compose reads `.env` automatically. The file is covered by `.gitignore` and excluded from the Docker build context. Only the tape-deck downloader receives the keys, and it uses them for historical stock data requests. Jupyter receives no Alpaca credentials. [Alpaca market data authentication](https://docs.alpaca.markets/us/docs/market-data-faq)

### Run the first download

With Docker and the Compose plugin installed, create the private data directory and the optional OAuth token's file. Leave the token file empty when using API keys.

```sh
mkdir -p .private/tape-deck/data
chmod 700 .private/tape-deck .private/tape-deck/data
touch .private/tape-deck/alpaca-token
chmod 600 .private/tape-deck/alpaca-token
export TAPE_DECK_UID="$(id -u)" TAPE_DECK_GID="$(id -g)"
docker compose up --build
```

Open <http://127.0.0.1:8080>, enter a U.S. equity ticker such as `AAPL`, adjust the inclusive New York session dates if needed, and click **Download**. Both dates default to today in Eastern Time. The result shows bars added, already saved and still missing. A bar becomes eligible 15 minutes after its interval closes. Weekends and market holidays have no due bars.

After the first bar is saved, tape-deck opens the coverage catalog. Choose a saved ticker, move between twelve-month windows, or select trading dates to download just those dates. Click a gap row to load its bounds into the date inputs. The earliest ten gap dates are available as shortcuts. **Add ticker** opens the download form. Browsing saved coverage uses the local database.

Open **SQL workspace** from the catalog to run **Latest prices**, **Gap days**, **Missing intervals** or **Bars per day** for the selected ticker. Edit the preset or query any of the four relations listed under **SQLite schema**. The workspace binds `:symbol` to the selected ticker. Queries run offline against saved data, with a two-second limit and a preview of up to 100 rows. Custom queries support a set of built-in SQLite functions. SQL statements, individual values and rows have a 64 KiB limit.

The complete API key pair takes precedence over an existing OAuth token. If both environment variables are empty, tape-deck uses the pre-issued OAuth token granted the `data` scope from the private token file. With neither credential configured, local browsing works. After updating `.env`, recreate the downloader from the same directory.

```sh
export TAPE_DECK_UID="$(id -u)" TAPE_DECK_GID="$(id -g)"
docker compose up --build --detach tape-deck
```

Confirm your account permits consolidated SIP historical access and private retention. Provider verification is pending. [Alpaca OAuth scopes](https://docs.alpaca.markets/us/docs/using-oauth2-and-trading-api) · [Alpaca market data FAQ](https://docs.alpaca.markets/us/docs/market-data-faq)

SQLite lives in `.private/tape-deck/data/equity-history.sqlite3` and survives container recreation. Earlier databases remain in their original files. Set `TAPE_DECK_DATA_DIR` or `TAPE_DECK_TOKEN_FILE` to use other private paths. Set `TAPE_DECK_RATE_LIMIT` below 180 to reduce the per-minute request budget. The local calendar covers 1990–2050, while actual history depends on the ticker and Alpaca's data availability. The catalog records Alpaca SIP, raw adjustment and the interval.

### Run a historical simulation in JupyterLab

The [teaching notebook](apps/jupyter/simulation.ipynb) uses two synthetic XYZ sessions included in the image. You can run it without Alpaca keys, downloads or a running tape-deck. Build the optional profile and keep your working copy private.

```sh
mkdir -p .private/tape-deck/data .private/tape-deck/notebooks
chmod 700 .private/tape-deck .private/tape-deck/data .private/tape-deck/notebooks
export TAPE_DECK_UID="$(id -u)" TAPE_DECK_GID="$(id -g)"
docker compose --profile research up --build --no-deps --detach jupyter
docker compose --profile research logs --follow jupyter
```

When the generated token appears, press Ctrl+C to stop following the logs. The containers keep running. Open <http://127.0.0.1:8888> and enter the token. Keep the token private. Copy the example once. Use a fresh filename if you already have a notebook there.

```sh
docker compose --profile research cp jupyter:/opt/tape-deck/simulation.ipynb \
  "${TAPE_DECK_NOTEBOOK_DIR:-.private/tape-deck/notebooks}/simulation.ipynb"
```

Open **simulation.ipynb** and choose **Run → Run All Cells**. The first output shows net P&L and return for the whole run. The example buys ten shares at 10:30 New York time and sells them at 11:15. Two charges totaling $2.10 leave $97.90 net. The second session is idle.

For your own history, set `symbol` to a saved ticker in the price cell and enter inclusive dates. Leaving `symbol = None` selects the synthetic example. Each symbol needs every scheduled 15-minute raw SIP bar. A corrected history can produce a different snapshot ID.

### Report a strategy in a notebook

Every completed simulation can use the same report. Keep the rule in executable cells and describe its entry, sizing and exit alongside it. After the replay finishes, display the report directly or update the first cell as the teaching notebook does.

```python
from trade_o_matic.simulation.reporting import performance_report

report = performance_report(
    sim,
    title="Morning momentum",
    entry="At 10:15, buy if the second close exceeds the first.",
    size="Request 10 shares when cash covers the cost.",
    exit="Request a full sale at 11:00.",
)
display(report)
```

The solid line tracks equity less starting cash at every scheduled open. The dashed line adds back cumulative costs on those same fills. Select a trade with the mouse or use the arrow keys on its radio button. The chart shows the full session. Dashed B and S guides mark decisions, triangles mark fills and the lower line tracks shares held. Highlighted execution rows identify the pair that produced the selected match. Charges and net dollars in a row apply only to the matched shares.

Use **Run All Cells** in JupyterLab to refresh interactive output from a saved notebook. The optional `report.to_html()` returns the same report as a self-contained HTML string. Keep saved results and exports private.

- Keep the iterator from `clock = sim.replay()` to pause and resume. Exhaust it for final results or use `sim.close()` to cancel pending requests and keep partial results.
- Orders use whole shares and fill in submission order at the next open. Buys need cash including costs. Sales release proceeds immediately and match the oldest shares first. Any remainder sells at the last scheduled open. The model assumes full liquidity and ignores settlement.
- Inspect `show_orders()` for rejected requests and `show_fills()` for executions. Table methods return independent pandas DataFrames with run metadata in `.attrs`. Use `.to_csv(index=False)` for private exports. Net return and drawdown are fractions. Charts display inline without a remote service.

### Compare saved prices with SQL

Save a range in tape-deck, then copy the [reader notebook](apps/jupyter/getting_started.ipynb).

```sh
docker compose --profile research cp jupyter:/opt/tape-deck/getting_started.ipynb \
  "${TAPE_DECK_NOTEBOOK_DIR:-.private/tape-deck/notebooks}/getting_started.ipynb"
```

Open the copy in JupyterLab and edit its ticker and dates. The notebook demonstrates `read_bars`, `read_coverage`, `read_daily_coverage` and direct SQLite. The Python readers return ordered DataFrames for inclusive New York session dates. A range beyond the saved history returns the available rows, and a disjoint range returns an empty DataFrame with the same columns. Prices are exact decimal strings, share volume is integer, and timestamps are UTC. Coverage shows the saved snapshot.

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

![First launch with a ticker, two session dates and Download](docs/images/tape-deck/equity-first-run.png)

```mermaid
flowchart LR
    A[Ticker and session dates] --> B{All saved?}
    B -->|Yes| C[Ready for research]
    B -->|No| D[Batch gaps]
    D --> E[Fetch and save pages]
    E --> C
```

The planner checks for eligible session bars, skips saved prices and picks up after interruptions. A fully covered range costs **zero API calls**.

### Five days with gaps

In this sample year, 82 of 6,502 fifteen-minute bars are missing. Three request windows cover all five days. Choose a subset or fill them all. Any gap Alpaca can’t fill stays visible.

![Three consecutive days and one separate partial day selected for repair](docs/images/tape-deck/equity-selection.png)

### One local copy

```mermaid
flowchart LR
    A[Python app in Docker] --> B[(SQLite)]
    B --> C[Coverage map]
    B --> D[SQL workspace]
    B --> E[JupyterLab]
```

SQL and JupyterLab read the same saved prices offline.

### SQLite database schema

![A read-only SQL query returns the same five days with gaps](docs/images/tape-deck/equity-sql.png)

The canonical schema is defined in [schema.sql](src/trade_o_matic/market_data/schema.sql). The downloader initializes schema version 3 in `.private/tape-deck/data/equity-history.sqlite3` relative to the directory from which you run Compose. Both containers see the database at `/data/equity-history.sqlite3`.

#### Stored tables

| Table | Row identity | Columns and purpose |
| --- | --- | --- |
| `requested_ranges` | `symbol` | `symbol`, `requested_start`, `requested_end`, `evaluated_at_utc`, `source`, `market`, `feed`, `adjustment`. Tracks the inclusive history bounds, evaluation time and data provenance for each ticker. |
| `expected_slots` | `symbol`, `timestamp_utc` | `symbol`, `timestamp_utc`, `session_date`, `time_utc`, `day_bars`, `checked_at_utc`. Tracks each eligible 15-minute trading interval and when it was checked. |
| `bars` | `symbol`, `timestamp_utc` | `symbol`, `timestamp_utc`, `session_date`, `time_utc`, `open`, `high`, `low`, `close`, `volume`, `fetched_at_utc`. Contains the downloaded OHLCV prices. Each bar references its expected slot. |

#### Coverage and research views

| View | One row per | Columns and purpose |
| --- | --- | --- |
| `coverage` | Ticker and due interval | `symbol`, `timestamp_utc`, `session_date`, `time_utc`, `status`, `checked_at_utc`. Interval status is `stored`, `no_bar` (checked but absent), or `unchecked`. |
| `daily_coverage` | Ticker and eligible trading session | `symbol`, `session_date`, `stored_bars`, `expected_bars`, `status`, `day_bars`, `evaluated_at_utc`. Counts saved and due bars. `day_bars` is the full scheduled session count. Status is `complete`, `partial`, `missing`, or `in_progress` when all currently due bars are saved and more can become due. |
| `catalog` | Ticker with saved prices | `symbol`, `source`, `market`, `interval_minutes`, `requested_start`, `requested_end`, `first_bar_utc`, `last_bar_utc`, `stored_bars`, `complete_days`, `partial_days`, `missing_days`, `in_progress_days`, `last_checked_at_utc`, `evaluated_at_utc`, `feed`, `adjustment`. Summarizes history, coverage and provenance. |

The SQL workspace exposes `bars`, `coverage`, `daily_coverage` and `catalog` for read-only queries. `requested_ranges` and `expected_slots` support internal download and coverage bookkeeping.

Prices are SQLite `TEXT` to preserve exact decimal values, and `volume` and bar counts are `INTEGER`. The UTC timestamp identifies the start of each 15-minute bar, in ISO 8601 text ending in `Z`. The `session_date` is the New York trading date (`YYYY-MM-DD`). The dataset metadata records `Alpaca` as the source, `us_equity` as the market, `sip` as the feed, `raw` as the price adjustment and 15 as the interval in minutes. `checked_at_utc` is null until an eligible interval is checked.

For example, retrieve the saved bars for a ticker in the SQL workspace.

```sql
SELECT timestamp_utc, session_date, open, high, low, close, volume
FROM bars
WHERE symbol = 'AAPL'
  AND session_date BETWEEN '2026-10-05' AND '2026-10-09'
ORDER BY timestamp_utc;
```

You can inspect the schema of the local SQLite database from the Compose project directory using the SQLite command-line client.

```sh
sqlite3 -readonly .private/tape-deck/data/equity-history.sqlite3 ".schema"
```
