"""The cheapest stretch of a given length in a price forecast. Pure.

A forecast is a list of (moment, price) points, each price holding until the next point; the last holds to the
forecast's end (the last point plus the step before it, else 30 minutes). Windows start on the half hour.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

STEP = timedelta(minutes=30)


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    price: float  # average over the window, per kWh


def _price_at(points: Sequence[tuple[datetime, float]], moment: datetime) -> float:
    price = points[0][1]
    for t, p in points:
        if t > moment:
            break
        price = p
    return price


def _average(points: Sequence[tuple[datetime, float]], start: datetime, end: datetime) -> float:
    """Time-weighted average price from `start` to `end`."""
    edges = sorted({start, end, *(t for t, _ in points if start < t < end)})
    total = sum(_price_at(points, a) * (b - a).total_seconds() for a, b in zip(edges, edges[1:], strict=False))
    return total / (end - start).total_seconds()


def cheapest(points: Sequence[tuple[datetime, float]], now: datetime, length: timedelta) -> Window | None:
    """The cheapest window of `length` starting from now (rounded up to the half hour) inside the forecast."""
    points = sorted(points)
    if not points or length <= timedelta(0):
        return None
    last_step = points[-1][0] - points[-2][0] if len(points) > 1 else STEP
    horizon = points[-1][0] + last_step
    start = max(now, points[0][0])
    minute = (start.minute // 30 + (1 if start.minute % 30 or start.second or start.microsecond else 0)) * 30
    start = start.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=minute)
    best: Window | None = None
    while start + length <= horizon:
        price = _average(points, start, start + length)
        if best is None or price < best.price - 1e-12:
            best = Window(start, start + length, price)
        start += STEP
    return best


def now_window(points: Sequence[tuple[datetime, float]], now: datetime, length: timedelta) -> float | None:
    """The average price of starting right now."""
    points = sorted(points)
    if not points or now < points[0][0]:
        return None
    return _average(points, now, now + length)
