"""Read-only Alpaca historical bars with shared pacing and sanitized errors."""

from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from decimal import Decimal, InvalidOperation
import re
import time

import httpx

from .planner import Window
from .store import Bar, utc_text

BARS_URL = "https://data.alpaca.markets/v2/stocks/bars"
MAX_PER_MINUTE = 180
RETRY_DELAYS = (1, 2, 4)
_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.(\d{1,9}))?"
    r"(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)",
    re.ASCII,
)


class ProviderError(Exception):
    """An actionable provider failure whose message is safe to display."""


@dataclass(frozen=True, slots=True)
class Page:
    """Validated target bars and the number of raw rows in one response."""
    bars: tuple[Bar, ...]
    returned_rows: int


class RateBudget:
    """Pace HTTP attempts with a rolling local cap and reported limits."""
    def __init__(self, limit, monotonic, sleep):
        """Use a positive capped limit and an injectable monotonic clock."""
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ValueError("The Alpaca request budget must be a positive integer.")
        self.configured_limit = min(limit if limit is not None else MAX_PER_MINUTE, MAX_PER_MINUTE)
        self.limit = self.configured_limit
        self.monotonic = monotonic
        self.sleep = sleep
        self.attempts = deque()
        self.total_attempts = 0
        self.resume_at = 0
        self.remaining: int | None = None
        self.remaining_resets_at = 0.0

    def defer(self, seconds):
        """Delay subsequent attempts until at least this interval has elapsed."""
        self.resume_at = max(self.resume_at, self.monotonic() + seconds)

    def observe_remaining(self, remaining: int, delay: float) -> None:
        """Record the provider's remaining request allowance until the next reset."""
        self.remaining = remaining
        self.remaining_resets_at = self.monotonic() + delay

    def acquire(self):
        """Wait for capacity, then count the attempt even if no response arrives."""
        while True:
            now = self.monotonic()
            while self.attempts and self.attempts[0] <= now - 60:
                self.attempts.popleft()
            if now >= self.remaining_resets_at:
                self.remaining = None
            wait_until = self.resume_at
            if self.remaining == 0:
                wait_until = max(wait_until, self.remaining_resets_at)
            if len(self.attempts) >= self.limit:
                wait_until = max(wait_until, self.attempts[-self.limit] + 60)
            if wait_until <= now:
                self.attempts.append(now)
                self.total_attempts += 1
                if self.remaining is not None:
                    self.remaining -= 1
                return
            self.sleep(wait_until - now)


class Alpaca:
    """Download consolidated historical stock bars with a data credential."""
    def __init__(self, token: str, *, api_key_id: str = "", api_secret_key: str = "",
                 limit=None, transport=None,
                 now=lambda: datetime.now(timezone.utc), monotonic=time.monotonic, sleep=time.sleep):
        """Configure API key or bearer authentication, an isolated HTTPS client and pacing."""
        self.token = token.strip()
        self.api_key_id = api_key_id.strip()
        self.api_secret_key = api_secret_key.strip()
        self.now = now
        self.budget = RateBudget(limit, monotonic, sleep)
        self.client = httpx.Client(
            timeout=httpx.Timeout(30, connect=5), transport=transport, trust_env=False,
        )

    @property
    def attempts(self) -> int:
        """Return all HTTP attempts, including retries."""
        return self.budget.total_attempts

    def close(self) -> None:
        """Close the HTTP client and its connections."""
        self.client.close()

    def pages(self, symbol: str, window: Window) -> Iterator[Page]:
        """Yield validated pages in ascending order until the continuation ends."""
        if self.api_key_id or self.api_secret_key:
            if not all(re.fullmatch(r"[!-~]+", key) for key in (self.api_key_id, self.api_secret_key)):
                raise ProviderError("Set both APCA_API_KEY_ID and APCA_API_SECRET_KEY to valid Alpaca credentials.")
            headers = {"APCA-API-KEY-ID": self.api_key_id, "APCA-API-SECRET-KEY": self.api_secret_key}
        elif self.token:
            headers = {"Authorization": f"Bearer {self.token}"}
        else:
            raise ProviderError("Configure an Alpaca data credential before downloading.")
        params = {
            "symbols": symbol, "timeframe": "15Min", "feed": "sip", "adjustment": "raw",
            "asof": "-", "sort": "asc", "limit": "10000", "start": utc_text(window.start), "end": utc_text(window.end),
        }
        seen = set()
        last_seen = None
        while True:
            response = self._get(params, headers)
            page, token, last_seen = _decode(response, symbol, window, last_seen)
            if token in seen:
                raise ProviderError("Alpaca repeated a page token. Download again to resume.")
            yield page
            if token is None:
                return
            seen.add(token)
            params["page_token"] = token

    def _get(self, params, headers) -> httpx.Response:
        """Send a read-only request with bounded retries and sanitized errors."""
        for retry in range(len(RETRY_DELAYS) + 1):
            self.budget.acquire()
            try:
                response = self.client.get(BARS_URL, params=params, headers=headers)
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                message = "Alpaca connection failed. Download again to resume."
            except httpx.HTTPError:
                raise ProviderError("Alpaca request failed. Check the connection and credential.") from None
            else:
                code = response.status_code
                self._apply_limits(response.headers, throttled=(code == 429))
                if code == 200:
                    return response
                if code == 429:
                    message = "Alpaca is rate limiting requests. Download again after the reset."
                elif 500 <= code <= 599:
                    message = "Alpaca is temporarily unavailable. Download again to resume."
                elif code == 401:
                    raise ProviderError("Alpaca rejected the data credential. Check or replace it.")
                elif code == 403:
                    raise ProviderError("Alpaca denied access. Check the data credential and SIP access.")
                else:
                    raise ProviderError(f"Alpaca rejected the request (HTTP {code}). Check the ticker and dates.")
                if code == 429:
                    continue
            if retry < len(RETRY_DELAYS):
                self.budget.defer(RETRY_DELAYS[retry])
        raise ProviderError(message)

    def _apply_limits(self, headers: httpx.Headers, *, throttled: bool) -> None:
        """Apply provider-reported request limits and retry delays."""
        limit = _nonnegative_int(headers.get("X-RateLimit-Limit"))
        if limit:
            self.budget.limit = min(self.budget.configured_limit, limit)
        remaining = _nonnegative_int(headers.get("X-RateLimit-Remaining"))
        if throttled or remaining is not None:
            now = self.now()
            delays = []
            reset = _nonnegative_int(headers.get("X-RateLimit-Reset"))
            if reset is not None:
                delays.append(max(0.0, reset - now.timestamp()))
            retry_after = _retry_delay(headers.get("Retry-After"), now)
            if retry_after is not None:
                delays.append(retry_after)
            delay = max(delays, default=60)
            if remaining is not None:
                self.budget.observe_remaining(remaining, delay)
            if throttled or remaining == 0:
                self.budget.defer(delay)


def _nonnegative_int(value: str | None) -> int | None:
    """Parse a nonnegative integer header if present and valid."""
    try:
        number = int(value)
    except (ValueError, TypeError):
        return None
    return number if number >= 0 else None


def _retry_delay(value: str | None, now: datetime) -> float | None:
    """Interpret Retry-After as seconds or a valid HTTP date."""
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


def _decode(response: httpx.Response, symbol: str, window: Window,
            last_seen: datetime | None) -> tuple[Page, str | None, datetime | None]:
    """Validate response shape, bounds and monotonic pagination before saving target bars."""
    try:
        payload = response.json(parse_float=Decimal)
        groups = payload["bars"]
        if groups is None:
            groups = {}
        if not isinstance(groups, dict) or set(groups) - {symbol}:
            raise ValueError
        rows = groups.get(symbol, [])
        if not isinstance(rows, list):
            raise ValueError
        token = payload.get("next_page_token")
        if token is not None and (not isinstance(token, str) or not token.strip()):
            raise ValueError
        bars = []
        for row in rows:
            stamp = _parse_timestamp(row["t"])
            if (not window.start <= stamp <= window.end or stamp.minute % 15
                    or stamp.second or stamp.microsecond or (last_seen is not None and stamp <= last_seen)):
                raise ValueError
            validated = _bar(row, stamp)
            if stamp in window.targets:
                bars.append(validated)
            last_seen = stamp
        return Page(tuple(bars), len(rows)), token, last_seen
    except (KeyError, ValueError, TypeError, OverflowError, InvalidOperation):
        raise ProviderError("Alpaca returned an invalid bars page. Download again to resume.") from None


def _parse_timestamp(value: str) -> datetime:
    """Parse an RFC 3339 timestamp without discarding submicrosecond precision."""
    match = _TIMESTAMP.fullmatch(value)
    if not match:
        raise ValueError
    fraction = match[1] or ""
    if any(digit != "0" for digit in fraction[6:]):
        raise ValueError
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def _bar(row: dict, stamp: datetime) -> Bar:
    """Validate OHLC prices and integer share volume without losing price precision."""
    prices = [row[key] for key in ("o", "h", "l", "c")]
    if any(type(price) not in (int, Decimal) or not Decimal(price).is_finite() or price <= 0 for price in prices):
        raise ValueError
    opened, high, low, closed = prices
    volume = row["v"]
    if low > min(opened, closed) or high < max(opened, closed) or low > high:
        raise ValueError
    if type(volume) is not int or not 0 <= volume < 2**63:
        raise ValueError
    return Bar(stamp, *(str(price) for price in prices), volume)
