"""Read-only Alpaca historical bars with shared pacing and sanitized errors."""

from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import math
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
    bars: tuple[Bar, ...]
    returned_rows: int


class RateBudget:
    def __init__(self, limit, monotonic, sleep):
        if limit is not None and (type(limit) is not int or limit < 1):
            raise ValueError("The Alpaca request budget must be a positive integer.")
        self.configured_limit = min(limit if limit is not None else MAX_PER_MINUTE, MAX_PER_MINUTE)
        self.limit = self.configured_limit
        self.monotonic = monotonic
        self.sleep = sleep
        self.attempts = deque()
        self.total_attempts = 0
        self.resume_at = 0

    def defer(self, seconds):
        self.resume_at = max(self.resume_at, self.monotonic() + seconds)

    def acquire(self):
        while True:
            now = self.monotonic()
            while self.attempts and self.attempts[0] <= now - 60:
                self.attempts.popleft()
            wait_until = self.resume_at
            if len(self.attempts) >= self.limit:
                wait_until = max(wait_until, self.attempts[-self.limit] + 60)
            if wait_until <= now:
                self.attempts.append(now)
                self.total_attempts += 1
                return
            self.sleep(wait_until - now)


class Alpaca:
    def __init__(self, token: str, *, limit=None, transport=None,
                 now=lambda: datetime.now(timezone.utc), monotonic=time.monotonic, sleep=time.sleep):
        self.token = token.strip()
        self.now = now
        self.budget = RateBudget(limit, monotonic, sleep)
        self.client = httpx.Client(
            timeout=httpx.Timeout(30, connect=5), transport=transport, trust_env=False,
        )

    @property
    def attempts(self) -> int:
        return self.budget.total_attempts

    def close(self) -> None:
        self.client.close()

    def pages(self, symbol: str, window: Window) -> Iterator[Page]:
        if not self.token:
            raise ProviderError("Configure an Alpaca data credential before downloading.")
        params = {
            "symbols": symbol, "timeframe": "15Min", "feed": "sip", "adjustment": "raw",
            "asof": "-", "sort": "asc", "limit": "10000", "start": utc_text(window.start), "end": utc_text(window.end),
        }
        seen = set()
        while True:
            response = self._get(params)
            page, token = _decode(response, symbol, window)
            if token in seen:
                raise ProviderError("Alpaca repeated a page token. Download again to resume.")
            yield page
            if token is None:
                return
            seen.add(token)
            params["page_token"] = token

    def _get(self, params) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.token}"}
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
        limit = _nonnegative_int(headers.get("X-RateLimit-Limit"))
        if limit:
            self.budget.limit = min(self.budget.configured_limit, limit)
        if throttled or headers.get("X-RateLimit-Remaining") == "0":
            now = self.now()
            delays = []
            reset = _nonnegative_int(headers.get("X-RateLimit-Reset"))
            if reset is not None:
                delays.append(max(0.0, reset - now.timestamp()))
            retry_after = _retry_delay(headers.get("Retry-After"), now)
            if retry_after is not None:
                delays.append(retry_after)
            self.budget.defer(max(delays, default=60))


def _nonnegative_int(value: str | None) -> int | None:
    try:
        number = int(value)
    except (ValueError, TypeError):
        return None
    return number if number >= 0 else None


def _retry_delay(value: str | None, now: datetime) -> float | None:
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


def _decode(response: httpx.Response, symbol: str, window: Window) -> tuple[Page, str | None]:
    try:
        payload = response.json()
        groups = payload["bars"]
        if groups is None:
            groups = {}
        if not isinstance(groups, dict) or not all(isinstance(rows, list) for rows in groups.values()):
            raise ValueError
        token = payload.get("next_page_token")
        if token is not None and (not isinstance(token, str) or not token.strip()):
            raise ValueError
        bars = []
        for row in groups.get(symbol, ()):
            stamp = _parse_timestamp(row["t"])
            if stamp in window.targets:
                bars.append(_bar(row, stamp))
        return Page(tuple(bars), sum(map(len, groups.values()))), token
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ProviderError("Alpaca returned an invalid bars page. Download again to resume.") from None


def _parse_timestamp(value: str) -> datetime:
    match = _TIMESTAMP.fullmatch(value)
    if not match:
        raise ValueError
    fraction = match[1] or ""
    if any(digit != "0" for digit in fraction[6:]):
        raise ValueError
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def _bar(row: dict, stamp: datetime) -> Bar:
    prices = [row[key] for key in ("o", "h", "l", "c")]
    if any(type(price) not in (int, float) or not math.isfinite(price) for price in prices):
        raise ValueError
    opened, high, low, closed = prices
    volume = row["v"]
    if low > min(opened, closed) or high < max(opened, closed) or low > high:
        raise ValueError
    if type(volume) is not int or not 0 <= volume < 2**63:
        raise ValueError
    return Bar(stamp, opened, high, low, closed, volume)
