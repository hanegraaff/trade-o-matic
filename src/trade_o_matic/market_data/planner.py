"""Group adjacent UTC targets into bounded request windows."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from .schedule import BAR_INTERVAL, Slot


@dataclass(frozen=True, slots=True)
class Window:
    start: datetime
    end: datetime
    targets: frozenset[datetime]


def plan(slots: Sequence[Slot], targets: set[datetime]) -> list[Window]:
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
    end = run[-1] + BAR_INTERVAL - timedelta(milliseconds=1)
    return Window(run[0], end, frozenset(run))
