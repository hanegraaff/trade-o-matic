"""Serialize downloads and plan against the latest committed pages."""

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timezone
import re
from threading import Lock

from .binance_us import BinanceUS, ProviderError
from .planner import plan
from .schedule import eligible_slots, validate_range
from .store import Store


@dataclass(frozen=True, slots=True)
class Request:
    """One pair and inclusive UTC dates, with an optional subset and gap retry."""
    symbol: str
    start: date
    end: date
    dates: frozenset[date] | None = None
    retry_gaps: bool = False

    def __post_init__(self):
        """Normalize the pair and selected dates, rejecting invalid request inputs."""
        symbol = self.symbol.strip()
        if not re.fullmatch(r"[A-Za-z0-9]{1,32}", symbol):
            raise ValueError("Enter one Binance.US Spot pair, such as BTCUSD.")
        object.__setattr__(self, "symbol", symbol.upper())
        validate_range(self.start, self.end)
        if self.dates is not None:
            dates = frozenset(self.dates)
            if any(type(day) is not date or not self.start <= day <= self.end for day in dates):
                raise ValueError("Selected dates must be within the requested range.")
            object.__setattr__(self, "dates", dates)


@dataclass(frozen=True, slots=True)
class Receipt:
    """Report candle counts, HTTP attempts, and any error or unchecked dates."""
    eligible: int
    windows: int
    attempts: int
    returned_rows: int
    added: int
    already_stored: int
    unresolved: int
    unchecked_days: tuple[date, ...]
    error: str | None = None


class Downloads:
    """Use one worker to plan and checkpoint downloads against the latest stored data."""

    def __init__(self, store: Store, provider: BinanceUS, *, now=lambda: datetime.now(timezone.utc)):
        """Set up the queue with a store, an exchange client, and an evaluation clock."""
        self.store = store
        self.provider = provider
        self.now = now
        self._queue = ThreadPoolExecutor(max_workers=1, thread_name_prefix="downloads")
        self._lock = Lock()
        self._active: dict[Request, Future[Receipt]] = {}

    def submit(self, request: Request) -> Future[Receipt]:
        """Queue the request at the current time or share an identical active future.

        The worker uses the captured time to decide which candles have closed and
        checks stored coverage when it starts.
        """
        with self._lock:
            active = self._active.get(request)
            if active is not None and not active.done():
                return active
            job = self._queue.submit(self._download, request, self.now())
            self._active[request] = job
        job.add_done_callback(lambda finished: self._forget(request, finished))
        return job

    def _forget(self, request: Request, job: Future[Receipt]) -> None:
        """Clear the active entry if it still points to the completed job."""
        with self._lock:
            if self._active.get(request) is job:
                del self._active[request]

    def close(self) -> None:
        """Cancel queued jobs and wait for the running job to finish."""
        self._queue.shutdown(wait=True, cancel_futures=True)

    def _download(self, request: Request, now: datetime) -> Receipt:
        """Fetch missing candles and save each page before requesting the next one.

        Mark empty slots only after the full window succeeds. On a provider error,
        return a receipt that preserves the progress already committed.
        """
        symbol, start, end = request.symbol, request.start, request.end
        slots = eligible_slots(start, end, now)
        selected = {
            slot.timestamp_utc: slot for slot in slots
            if request.dates is None or slot.date_utc in request.dates
        }
        self.store.register(symbol, start, end, slots, now)
        coverage = [
            row for row in self.store.coverage(symbol, start, end)
            if row.slot.timestamp_utc in selected
        ]
        already_stored = sum(row.status == "stored" for row in coverage)
        targets = {
            row.slot.timestamp_utc for row in coverage
            if row.status == "unchecked" or (row.status == "no_bar" and request.retry_gaps)
        }
        attempts_before = self.provider.attempts
        downloaded = returned = windows = 0
        error = None
        try:
            for window in plan(slots, targets):
                windows += 1
                for page in self.provider.pages(symbol, window):
                    returned += page.returned_rows
                    downloaded += self.store.save_page(symbol, page.bars, selected, self.now())
                self.store.finish_window(symbol, window.targets, self.now())
        except ProviderError as failure:
            error = str(failure)

        unchecked_days = tuple(sorted({
            row.slot.date_utc for row in self.store.coverage(symbol, start, end)
            if row.slot.timestamp_utc in selected and row.status == "unchecked"
        })) if error else ()
        return Receipt(len(selected), windows, self.provider.attempts - attempts_before, returned, downloaded,
                       already_stored, len(selected) - already_stored - downloaded, unchecked_days, error)
