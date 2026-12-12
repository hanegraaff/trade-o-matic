# trade-o-matic

## tape-deck

**Choose the history you want. Let tape-deck work out what to fetch.**

A local market data orchestrator for Python research. Named for the ticker tape that recorded trades and the deck that let you play a recording back.

[Five-sprint roadmap](ROADMAP.md) · [Detailed design](docs/superpowers/specs/2026-12-12-tape-deck-design.md) · **Design preview** with synthetic data

![A year of NVDA prices with three missing days, two partial days and the market calendar](docs/images/tape-deck/catalog.png)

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
