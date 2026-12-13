"""Group adjacent UTC targets into bounded request windows."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from .schedule import BAR_INTERVAL, Slot


@dataclass(frozen=True, slots=True)
class Window:
    """A contiguous set of candle opens and its inclusive UTC request bounds."""
    start: datetime
    end: datetime
    targets: frozenset[datetime]


def plan(slots: Sequence[Slot], targets: set[datetime]) -> list[Window]:
    """Group eligible target opens into contiguous request windows.

    Supply slots in chronological order. A covered slot or a break in the
    15-minute sequence ends the current window.
    """
    windows = []
    run = []
    for slot in slots:
        stamp = slot.timestamp_utc
        if run and (stamp not in targets or stamp - run[-1] != BAR_INTERVAL):
            windows.append(_window(run))
            run = []
        if stamp in targets:
            run.append(stamp)
    if run:
        windows.append(_window(run))
    return windows


def _window(run: list[datetime]) -> Window:
    """End the window at the last millisecond of its final candle."""
    end = run[-1] + BAR_INTERVAL - timedelta(milliseconds=1)
    return Window(run[0], end, frozenset(run))
