"""Unsigned Binance.US Spot candle downloads, pacing, and wire validation."""

from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
import re
import time

import httpx

from .planner import Window
from .schedule import BAR_INTERVAL
from .store import Bar

KLINES_URL = "https://api.binance.us/api/v3/klines"
PAGE_SIZE = 1000
MAX_PER_MINUTE = 180
WEIGHT_PER_MINUTE = 6000
KLINE_WEIGHT = 1
RETRY_DELAYS = (1, 2, 4)
MILLISECOND = timedelta(milliseconds=1)
INTERVAL_MS = BAR_INTERVAL // MILLISECOND
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
DECIMAL_TEXT = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")


class ProviderError(Exception):
    """An actionable provider failure whose message is safe to display."""


@dataclass(frozen=True, slots=True)
class Page:
    """The distinct target candles and raw response row count for one page."""
    bars: tuple[Bar, ...]
    returned_rows: int


class RateBudget:
    """Pace HTTP attempts using a local rolling cap and the exchange's IP weight."""

    def __init__(self, limit, monotonic, sleep):
        """Set the local cap and use the supplied monotonic clock and sleep function."""
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ValueError("The Binance.US request budget must be a positive integer.")
        self.limit = min(limit if limit is not None else MAX_PER_MINUTE, MAX_PER_MINUTE)
        self.monotonic = monotonic
        self.sleep = sleep
        self.attempts = deque()
        self.total_attempts = 0
        self.resume_at = 0
        self.weight_used = 0
        self.weight_resets_at = 0

    def defer(self, seconds):
        """Pause requests for at least the supplied number of seconds."""
        self.resume_at = max(self.resume_at, self.monotonic() + seconds)

    def observe_weight(self, used: int) -> None:
        """Record the exchange-reported weight and allow a minute for it to reset."""
        self.weight_used = used
        self.weight_resets_at = self.monotonic() + 60

    def acquire(self):
        """Wait for capacity, then count the attempt and reserve its exchange weight.

        Reserve weight before sending so a timeout still consumes the local budget.
        """
        while True:
            now = self.monotonic()
            while self.attempts and self.attempts[0] <= now - 60:
                self.attempts.popleft()
            if now >= self.weight_resets_at:
                self.weight_used = 0
                self.weight_resets_at = now + 60
            wait_until = self.resume_at
            if self.weight_used + KLINE_WEIGHT > WEIGHT_PER_MINUTE:
                wait_until = max(wait_until, self.weight_resets_at)
            if len(self.attempts) >= self.limit:
                wait_until = max(wait_until, self.attempts[-self.limit] + 60)
            if wait_until <= now:
                self.attempts.append(now)
                self.total_attempts += 1
                self.weight_used += KLINE_WEIGHT
                return
            self.sleep(wait_until - now)


class BinanceUS:
    """Fetch public 15-minute Spot candles without credentials."""

    def __init__(self, *, limit=None, transport=None,
                 now=lambda: datetime.now(timezone.utc), monotonic=time.monotonic, sleep=time.sleep):
        """Create the HTTP client and budget with optional test transport and clocks."""
        self.now = now
        self.budget = RateBudget(limit, monotonic, sleep)
        self.banned_until = 0
        self.client = httpx.Client(
            timeout=httpx.Timeout(30, connect=5), transport=transport, trust_env=False,
        )

    @property
    def attempts(self) -> int:
        """Return the total number of HTTP attempts, including retries."""
        return self.budget.total_attempts

    def close(self) -> None:
        """Release the HTTP client and its connections."""
        self.client.close()

    def pages(self, symbol: str, window: Window) -> Iterator[Page]:
        """Yield validated pages for one pair within the given UTC request window.

        Request at most 1,000 consecutive slots at a time. Advance by the
        requested span even if the exchange returns a short or empty page.
        """
        start = (window.start - EPOCH) // MILLISECOND
        end = (window.end - EPOCH) // MILLISECOND
        for first in range(start, end + 1, PAGE_SIZE * INTERVAL_MS):
            last = min(end, first + PAGE_SIZE * INTERVAL_MS - 1)
            params = {"symbol": symbol, "interval": "15m", "limit": PAGE_SIZE,
                      "startTime": first, "endTime": last}
            yield _decode(self._get(params), first, last, window.targets)

    def _get(self, params) -> httpx.Response:
        """Fetch a candle page with bounded retries and exchange-directed pauses.

        Raise ProviderError for bans, rejected requests, or exhausted retries so
        the caller can report the failure without exposing the response body.
        """
        for retry in range(len(RETRY_DELAYS) + 1):
            if self.budget.monotonic() < self.banned_until:
                raise ProviderError("Binance.US temporarily blocked requests. Download again after the ban expires.")
            self.budget.acquire()
            try:
                response = self.client.get(KLINES_URL, params=params)
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                message = "Binance.US connection failed. Download again to resume."
            except httpx.HTTPError:
                raise ProviderError("Binance.US request failed. Check the connection and try again.") from None
            else:
                code = response.status_code
                used_weight = _nonnegative_int(response.headers.get("X-MBX-USED-WEIGHT-1M"))
                if used_weight is not None:
                    self.budget.observe_weight(used_weight)
                if code == 200:
                    return response
                if code in (418, 429):
                    delay = _retry_delay(response.headers.get("Retry-After"), self.now())
                    if code == 418:
                        self.banned_until = self.budget.monotonic() + (120 if delay is None else delay)
                        raise ProviderError("Binance.US temporarily blocked requests. Download again after the ban expires.")
                    self.budget.defer(60 if delay is None else delay)
                    message = "Binance.US is rate limiting requests. Download again after the reset."
                    continue
                if not 500 <= code <= 599:
                    raise _rejection(response)
                message = "Binance.US is temporarily unavailable. Download again to resume."
            if retry < len(RETRY_DELAYS):
                self.budget.defer(RETRY_DELAYS[retry])
        raise ProviderError(message)


def _rejection(response: httpx.Response) -> ProviderError:
    """Convert an HTTP rejection into a safe, actionable message."""
    code = response.status_code
    if code in (401, 403, 451):
        return ProviderError("Binance.US denied access. Check access to Binance.US and try again.")
    if code == 400:
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict) and body.get("code") == -1121:
            return ProviderError("Binance.US did not recognize this pair. Enter a Binance.US Spot pair.")
    return ProviderError(f"Binance.US rejected the request (HTTP {code}). Check the pair and dates.")


def _nonnegative_int(value: str | None) -> int | None:
    """Parse a nonnegative integer header or return None if it is invalid."""
    try:
        number = int(value)
    except (ValueError, TypeError):
        return None
    return number if number >= 0 else None


def _retry_delay(value: str | None, now: datetime) -> float | None:
    """Return seconds to wait from a numeric or HTTP-date Retry-After header."""
    if value is None:
        return None
    seconds = _nonnegative_int(value)
    if seconds is not None:
        return seconds
    try:
        date = parsedate_to_datetime(value)
        return max(0.0, (date - now).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _decode(response: httpx.Response, first: int, last: int, targets: frozenset[datetime]) -> Page:
    """Validate a candle page and retain the first row for each target open.

    A nonempty page without a matching open is an error so a stale page cannot
    mark a window as complete.
    """
    try:
        rows = response.json()
        if not isinstance(rows, list) or len(rows) > PAGE_SIZE:
            raise ValueError
        bars = {}
        for row in rows:
            if not isinstance(row, list) or len(row) != 12:
                raise ValueError
            opened, close_time = row[0], row[6]
            if (type(opened) is not int or opened % INTERVAL_MS
                    or type(close_time) is not int or close_time != opened + INTERVAL_MS - 1):
                raise ValueError
            candle = _bar(row)
            if first <= opened <= last and candle.timestamp_utc in targets:
                bars.setdefault(candle.timestamp_utc, candle)
        if rows and not bars:
            raise ValueError
        return Page(tuple(bars.values()), len(rows))
    except (ValueError, TypeError, OverflowError):
        raise ProviderError("Binance.US returned an invalid candle page. Download again to resume.") from None


def _bar(row: list) -> Bar:
    """Validate candle values and preserve their original decimal text."""
    opened, high, low, closed, volume = map(_decimal, row[1:6])
    if low <= 0 or low > min(opened, closed) or high < max(opened, closed) or volume < 0:
        raise ValueError
    if type(row[8]) is not int or row[8] < 0 or any(_decimal(row[index]) < 0 for index in (7, 9, 10)):
        raise ValueError
    stamp = EPOCH + row[0] * MILLISECOND
    return Bar(stamp, *row[1:6])


def _decimal(value: str) -> Decimal:
    """Parse plain decimal text for validation, rejecting other number formats."""
    if not isinstance(value, str) or not DECIMAL_TEXT.fullmatch(value):
        raise ValueError
    return Decimal(value)
