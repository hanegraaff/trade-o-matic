"""Group adjacent trading-session targets into bounded request windows."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from .schedule import Slot


@dataclass(frozen=True, slots=True)
class Window:
    """A consecutive set of due bar opens and its inclusive UTC request bounds."""
    start: datetime
    end: datetime
    targets: frozenset[datetime]


def plan(slots: Sequence[Slot], targets: set[datetime]) -> list[Window]:
    """Group consecutive eligible target opens into request windows.

    Supply slots in chronological order. Covered or unselected slots split
    windows. Scheduled market closures can be crossed without adding targets."""
    windows = []
    run = []
    for slot in slots:
        stamp = slot.timestamp_utc
        if run and stamp not in targets:
            windows.append(_window(run))
            run = []
        if stamp in targets:
            run.append(stamp)
    if run:
        windows.append(_window(run))
    return windows


def _window(run: list[datetime]) -> Window:
    """Bound the inclusive historical query by the first and last bar opens."""
    return Window(run[0], run[-1], frozenset(run))
