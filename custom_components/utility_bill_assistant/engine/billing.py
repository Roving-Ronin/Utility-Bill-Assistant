"""When a bill period starts. Pure.

Three schedules: monthly on a day (clamped to short months: the 31st is the last day of February), every N days
from an anchor date (GloBird bills every 28), or meter reads (only the starts given by hand). A start given by hand
wins over the schedule from that day on, until the schedule's next start.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

MONTHLY, DAYS, READS = "monthly", "days", "reads"
#: A meter-read period with no next read known is assumed to run this long (a quarter)
READS_LENGTH = 91


def _on(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _month_before(d: date) -> tuple[int, int]:
    return (d.year - 1, 12) if d.month == 1 else (d.year, d.month - 1)


def _month_after(d: date) -> tuple[int, int]:
    return (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)


@dataclass(frozen=True)
class BillCycle:
    mode: str = MONTHLY
    day: int = 1
    every: int = 30
    anchor: date | None = None
    starts: tuple[date, ...] = field(default_factory=tuple)

    def _scheduled(self, today: date) -> date | None:
        """The schedule's latest start on or before `today` (None: meter reads, which have no schedule)."""
        if self.mode == DAYS and self.anchor and self.every > 0:
            periods = (today - self.anchor).days // self.every
            return self.anchor + timedelta(days=periods * self.every)
        if self.mode == READS:
            return None
        this_month = _on(today.year, today.month, self.day)
        return this_month if this_month <= today else _on(*_month_before(today), self.day)

    def _next_scheduled(self, start: date) -> date | None:
        if self.mode == DAYS and self.anchor and self.every > 0:
            return self._scheduled(start) + timedelta(days=self.every)  # type: ignore[operator]
        if self.mode == READS:
            return None
        nxt = _on(start.year, start.month, self.day)
        return nxt if nxt > start else _on(*_month_after(start), self.day)

    def start(self, today: date) -> date:
        """The first day of the bill period `today` is in."""
        hand = max((s for s in self.starts if s <= today), default=None)
        scheduled = self._scheduled(today)
        if scheduled is None:
            return hand or date(today.year, today.month, 1)
        return max(hand, scheduled) if hand else scheduled

    def next_start(self, start: date) -> date:
        """The first day of the next period (a known hand start, else the schedule, else an estimate)."""
        candidates = [s for s in self.starts if s > start]
        scheduled = self._next_scheduled(start)
        if scheduled:
            candidates.append(scheduled)
        if candidates:
            return min(candidates)
        if self.mode == READS and len(self.starts) >= 2:
            ordered = sorted(self.starts)
            return start + (ordered[-1] - ordered[-2])
        if self.mode == READS:
            return start + timedelta(days=READS_LENGTH)
        return _on(*_month_after(start), 1)

    def previous_start(self, start: date) -> date:
        """The first day of the period before the one starting on `start`."""
        return self.start(start - timedelta(days=1))
