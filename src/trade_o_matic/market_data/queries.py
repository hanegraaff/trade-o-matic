"""Preview read-only SQLite queries against the local market data schema."""

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3
from time import monotonic

PUBLIC_SCHEMA = {
    "bars": ("symbol", "timestamp_utc", "session_date", "time_utc", "open", "high", "low", "close",
             "volume", "fetched_at_utc"),
    "coverage": ("symbol", "timestamp_utc", "session_date", "time_utc", "status", "checked_at_utc"),
    "daily_coverage": ("symbol", "session_date", "stored_bars", "expected_bars", "status", "day_bars",
                       "evaluated_at_utc"),
    "catalog": ("symbol", "source", "market", "interval_minutes", "requested_start", "requested_end",
                "first_bar_utc", "last_bar_utc", "stored_bars", "complete_days", "partial_days",
                "missing_days", "in_progress_days", "last_checked_at_utc", "evaluated_at_utc", "feed", "adjustment"),
}

PRESETS = {
    "Latest prices": (
        "SELECT timestamp_utc, open, high, low, close, volume\n"
        "FROM bars\nWHERE symbol = :symbol\nORDER BY timestamp_utc DESC"
    ),
    "Gap days": (
        "SELECT session_date, status, stored_bars, expected_bars\n"
        "FROM daily_coverage\nWHERE symbol = :symbol AND status IN ('missing', 'partial')\nORDER BY session_date"
    ),
    "Missing intervals": (
        "SELECT timestamp_utc, status, checked_at_utc\n"
        "FROM coverage\nWHERE symbol = :symbol AND status IN ('unchecked', 'no_bar')\nORDER BY timestamp_utc"
    ),
    "Bars per day": (
        "SELECT session_date, stored_bars, expected_bars, status\n"
        "FROM daily_coverage\nWHERE symbol = :symbol\nORDER BY session_date DESC"
    ),
}

_PREVIEW_ROWS = 100
_QUERY_SECONDS = 2.0
_QUERY_BYTES = 65_536
_ALLOWED_FUNCTIONS = frozenset("""
    abs avg cast ceil ceiling char coalesce concat concat_ws count cume_dist date datetime dense_rank
    first_value floor glob group_concat hex ifnull iif instr json json_array json_array_length json_extract
    json_group_array json_group_object json_object json_quote json_type json_valid julianday lag last_value
    lead length like lower ltrim max min mod nth_value ntile nullif percent_rank pow power quote rank
    replace round row_number rtrim sign sqrt strftime string_agg substr substring sum time timediff total
    trim typeof unicode unixepoch upper
""".split())

# The authorizer sees source names inside the stored view definitions, including CTEs.
_VIEW_READS = {
    "expected_slots": {"coverage", "counts", "checks"},
    "requested_ranges": {"catalog", "daily_coverage"},
}
_PUBLIC_DDL = "\n".join(
    f"CREATE TABLE {relation} ({', '.join(columns)});" for relation, columns in PUBLIC_SCHEMA.items()
)


@dataclass(frozen=True, slots=True)
class QueryResult:
    """An ordered preview with column names and an indication of additional rows."""

    columns: tuple[str, ...]
    rows: tuple[tuple, ...]
    truncated: bool


class QueryError(ValueError):
    """A preview failed validation or could not finish reading the database."""


def _authorize(action, relation, detail, database, source, *, stored_views=False):
    """Allow read operations on the public schema and its trusted view dependencies."""
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and detail in _ALLOWED_FUNCTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and database in ("main", None):
        if relation in PUBLIC_SCHEMA or (stored_views and source in _VIEW_READS.get(relation, ())):
            return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _authorize_views(action, relation, detail, database, source):
    """Allow the real database's public views to resolve their backing tables."""
    return _authorize(action, relation, detail, database, source, stored_views=True)


class Queries:
    """Run one budgeted SQL preview at a time on a fresh read-only connection."""

    def __init__(self, path: Path):
        """Keep a URI for the tape-deck database without opening or creating it."""
        self._uri = path.resolve().as_uri() + "?mode=ro"

    def preview_sql(self, sql: str, params: tuple | dict[str, object] = ()) -> QueryResult:
        """Return up to 100 rows, or raise QueryError on invalid or interrupted reads."""
        deadline = monotonic() + _QUERY_SECONDS

        def expired():
            """Tell SQLite to stop once the preview deadline is reached."""
            return monotonic() >= deadline

        try:
            # Compile against names visible to the caller before resolving any view.
            # SQLite's authorizer also reports caller-defined CTE names as sources,
            # so source names alone cannot establish that a read comes from a stored view.
            with closing(sqlite3.connect(":memory:")) as public:
                public.executescript(_PUBLIC_DDL)
                public.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, _QUERY_BYTES + len("EXPLAIN "))
                public.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _QUERY_BYTES)
                public.set_progress_handler(expired, 1000)
                public.set_authorizer(_authorize)
                with closing(public.execute("EXPLAIN " + sql, params)):
                    pass

            with closing(sqlite3.connect(self._uri, uri=True, timeout=0.1)) as db:
                db.execute("PRAGMA query_only = ON").close()
                db.execute("PRAGMA trusted_schema = OFF").close()
                db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, _QUERY_BYTES)
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _QUERY_BYTES)
                db.set_progress_handler(expired, 1000)
                # Extension loading stays disabled on each new connection.
                db.set_authorizer(_authorize_views)
                with closing(db.execute(sql, params)) as cursor:
                    columns = tuple(column[0] for column in cursor.description)
                    rows = cursor.fetchmany(_PREVIEW_ROWS + 1)
        except sqlite3.Error as error:
            if expired() or getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_INTERRUPT:
                raise QueryError("Query exceeded the two-second time limit.") from error
            if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_AUTH:
                raise QueryError("Use read-only SQL over the four public relations.") from error
            raise QueryError(str(error)) from error

        if expired():
            raise QueryError("Query exceeded the two-second time limit.")
        return QueryResult(columns, tuple(rows[:_PREVIEW_ROWS]), len(rows) > _PREVIEW_ROWS)
