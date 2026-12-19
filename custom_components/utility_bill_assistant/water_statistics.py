"""The Water Bill's recorded history, made over when what it includes changes.

The Water Bill totals (today, this bill, lifetime) are usage plus the fixed charges of the kinds *Water bill includes*
names (`water.BILL_INCLUDES`). Choosing another make-up changes every figure they ever showed, so their hourly
statistics are rewritten to match: each row moves by the included fixed charges' change, the state within its own
period (the day, the bill period, all time) and the sum by everything up to it. Five-minute statistics can't be
imported: they age out on their own (about 10 days).

Every recorder call runs in the recorder's executor.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from functools import partial
import logging
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    get_metadata,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from utility_tariff_engine import water

from .const import DOMAIN, UTILITY_WATER

_LOGGER = logging.getLogger(__name__)
PERIODS = ("today", "total", "lifetime")
EARLIEST = datetime(2000, 1, 1, tzinfo=UTC)


def daily_change(by_day: dict[date, dict[str, float]], before: str, after: str) -> dict[date, float]:
    """Each day's change in the Water Bill: the fixed charges of the kinds now included less those included before."""
    was = set(water.BILL_INCLUDES.get(before, ()))
    now = set(water.BILL_INCLUDES.get(after, ()))
    out = {d: sum(v for k, v in kinds.items() if k in now) - sum(v for k, v in kinds.items() if k in was)
           for d, kinds in by_day.items()}
    return {d: v for d, v in out.items() if v}


def shifted(rows: list[dict[str, Any]], change: dict[date, float], period: str,
            start_for: Any) -> list[dict[str, Any]]:  # noqa: ANN401  (BillingCycle.start_for)
    """Hourly rows moved by the change: the state by the change within the row's own period, the sum by all of it up
    to the row's day (a day's fixed charges are in its totals from its first hour)."""
    days = sorted(change)
    out = []
    for row in rows:
        begins = row["start"] if isinstance(row["start"], datetime) else dt_util.utc_from_timestamp(row["start"])
        day = dt_util.as_local(begins).date()
        if period == "today":
            first = day
        elif period == "total":
            first = start_for(day)
        else:
            first = date.min
        within = sum(change[d] for d in days if first <= d <= day)
        upto = sum(change[d] for d in days if d <= day)
        out.append({"start": begins, "state": (row.get("state") or 0.0) + within, "sum": (row.get("sum") or 0.0) + upto})
    return out


async def async_rewrite_bill_statistics(hass: HomeAssistant, entry_id: str, tracker: Any,  # noqa: ANN401
                                        before: str, after: str) -> int:
    """Rewrite the Water Bill sensors' hourly statistics from the make-up `before` to `after`. Returns the rows
    rewritten."""
    if tracker.pricing is None:
        return 0
    change = daily_change(tracker.counter.fixed_by_day(tracker.pricing, tracker.today()), before, after)
    if not change:
        return 0
    registry, instance, count = er.async_get(hass), get_instance(hass), 0
    for period in PERIODS:
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_{UTILITY_WATER}_bill_{period}")
        if entity_id is None:
            continue
        meta = await instance.async_add_executor_job(partial(get_metadata, hass, statistic_ids={entity_id}))
        if entity_id not in meta:
            continue
        rows = await instance.async_add_executor_job(
            statistics_during_period, hass, EARLIEST, dt_util.utcnow(), {entity_id}, "hour", None, {"state", "sum"})
        new = shifted(rows.get(entity_id, []), change, period, tracker.counter.cycle.start_for)
        if new:
            async_import_statistics(hass, meta[entity_id][1], new)
            count += len(new)
    _LOGGER.info("Water Bill: %d hourly statistics rewritten (%s -> %s)", count, before, after)
    return count
