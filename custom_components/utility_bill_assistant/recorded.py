"""Reading what Home Assistant's recorder kept: statistics for energy and prices, state history for daily rates.

Every call runs in the recorder's executor (never file or database work on the event loop).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from functools import partial
from typing import Any

from homeassistant.components.recorder import get_instance, history
from homeassistant.components.recorder.statistics import get_metadata, statistics_during_period
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

PERIOD_LENGTH = {"5minute": timedelta(minutes=5), "hour": timedelta(hours=1)}


async def async_statistics(
    hass: HomeAssistant, start: datetime, end: datetime, ids: Iterable[str], period: str
) -> dict[str, dict[float, dict[str, Any]]]:
    """Rows for each statistic from `start` to `end`, keyed by the row's start (a UTC timestamp). Energy in kWh."""
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        end,
        wanted,
        period,
        {"energy": UnitOfEnergy.KILO_WATT_HOUR},
        {"change", "mean"},
    )
    return {sid: {_ts(row["start"]): row for row in sid_rows} for sid, sid_rows in rows.items()}


async def async_first_energy_day(hass: HomeAssistant, ids: Iterable[str], first: date) -> date | None:
    """The first local day from `first` on with energy in any of these statistics (daily rows' `change` above 0);
    None when they have none."""
    start = dt_util.as_utc(dt_util.start_of_local_day(first))
    rows = await async_statistics(hass, start, dt_util.utcnow(), ids, "day")
    days = [dt_util.as_local(dt_util.utc_from_timestamp(ts)).date()
            for sid_rows in rows.values() for ts, row in sid_rows.items() if (row.get("change") or 0) > 0]
    return min(days) if days else None


async def async_meter_days(hass: HomeAssistant, entity_id: str, first: date) -> tuple[dict[date, float], str | None]:
    """A meter sensor's use each local day from `first` to now, from its statistics' `change`, in the unit the
    recorder keeps it in (none: no statistics): hourly rows, then 5-minute ones past the last hour. Only the few
    minutes since the last 5-minute row are missing; the live count carries on from the sensor's reading now."""
    instance = get_instance(hass)
    meta = await instance.async_add_executor_job(partial(get_metadata, hass, statistic_ids={entity_id}))
    if entity_id not in meta:
        return {}, None
    unit = meta[entity_id][1].get("unit_of_measurement")
    days: dict[date, float] = {}
    start, now = dt_util.as_utc(dt_util.start_of_local_day(first)), dt_util.utcnow()
    for period in ("hour", "5minute"):
        rows = await instance.async_add_executor_job(
            statistics_during_period, hass, start, now, {entity_id}, period, None, {"change"})
        for row in rows.get(entity_id, []):
            if (change := _number(row.get("change"))) is None:
                continue
            begins = dt_util.utc_from_timestamp(_ts(row["start"]))
            day = dt_util.as_local(begins).date()
            days[day] = days.get(day, 0.0) + change
            start = max(start, begins + PERIOD_LENGTH[period])  # 5-minute rows only past the hours
    return days, unit


def _ts(value: float | datetime) -> float:
    return value.timestamp() if isinstance(value, datetime) else float(value)


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # NaN


async def async_daily_values(hass: HomeAssistant, entity_id: str, first: date, last: date) -> dict[date, float]:
    """A daily rate sensor's value at the start of each local day from `first` to `last` (the first reading of the
    day when none came before it). Days the recorder no longer has (it keeps states for about 10 days) are missing:
    the caller uses the sensor's value now for those."""
    start = dt_util.start_of_local_day(first)
    end = dt_util.start_of_local_day(last + timedelta(days=1))
    changes = await get_instance(hass).async_add_executor_job(
        lambda: history.state_changes_during_period(hass, start, end, entity_id, include_start_time_state=True)
    )
    states = [(s.last_updated, _number(s.state)) for s in changes.get(entity_id, [])]
    states = [(t, v) for t, v in states if v is not None]
    out: dict[date, float] = {}
    day = first
    while day <= last:
        midnight = dt_util.start_of_local_day(day)
        before = [v for t, v in states if t <= midnight]
        during = [v for t, v in states if midnight < t < midnight + timedelta(days=1)]
        if before:
            out[day] = before[-1]
        elif during:
            out[day] = during[0]
        day += timedelta(days=1)
    return out


POWER_TO_KW = {"W": 0.001, "kW": 1.0, "MW": 1000.0}
#: A limit shown as text (Huawei's active power control): "Unlimited", "Limited to 5000W", "Zero Power". A
#: percentage of the inverter's rating can't be turned into kW here.
LIMITED_TO = re.compile(r"limited to\s*([\d.]+)\s*(w|kw)\b", re.IGNORECASE)


def _kw(state: Any) -> float | None:
    """A power reading in kW. A text limit: 'Unlimited' is no limit (infinite), 'Zero Power' 0."""
    value = _number(state.state)
    if value is None:
        text = str(state.state).strip().lower()
        if text == "unlimited":
            return math.inf
        if text == "zero power":
            return 0.0
        if match := LIMITED_TO.search(text):
            return float(match.group(1)) * (0.001 if match.group(2) == "w" else 1.0)
        return None
    factor = POWER_TO_KW.get(state.attributes.get("unit_of_measurement", "kW"))
    return None if factor is None else value * factor


async def async_power_history(
    hass: HomeAssistant, entity_id: str, start: datetime, end: datetime
) -> list[tuple[datetime, float]]:
    """A power sensor's or number's values (kW) from `start` to `end`, with the one in force at `start` first. The
    recorder keeps states for about 10 days: further back there are none."""
    changes = await get_instance(hass).async_add_executor_job(
        lambda: history.state_changes_during_period(hass, start, end, entity_id, include_start_time_state=True)
    )
    out = [(s.last_updated, kw) for s in changes.get(entity_id, []) if (kw := _kw(s)) is not None]
    return sorted(out)


def power_now(hass: HomeAssistant, entity_id: str | None) -> float | None:
    """An entity's power now, in kW."""
    if not entity_id or (state := hass.states.get(entity_id)) is None:
        return None
    return _kw(state)


def state_number(hass: HomeAssistant, entity_id: str | None) -> float | None:
    """An entity's current numeric state."""
    if not entity_id or (state := hass.states.get(entity_id)) is None:
        return None
    return _number(state.state)


def is_running_total(hass: HomeAssistant, entity_id: str | None) -> bool:
    """A supply charge sensor that counts up ($ so far) rather than showing a rate ($ a day)."""
    if not entity_id or (state := hass.states.get(entity_id)) is None:
        return False
    return state.attributes.get("state_class") in ("total", "total_increasing")
