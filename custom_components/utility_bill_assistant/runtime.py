"""Counting: reads the recorder's statistics interval by interval into the day ledger, live and backfilled.

Live, every 5 minutes, it reads 5-minute statistics up to `SETTLE` before now (they're compiled just after each 5
minutes). Further back than `SHORT_TERM_DAYS` it reads hourly ones (Home Assistant keeps 5-minute statistics for
about 10 days, hourly ones for good). The ledger, where it got to and the last price seen are saved, so a restart
carries on from there; a change of settings recounts from the start, as history allows.
"""

from __future__ import annotations

import asyncio
import hashlib
from bisect import bisect_right
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import recorded
from .const import (
    ALT_SAME,
    ALT_SENSORS,
    BACKFILL_CHUNK,
    CONF_ALT_IMPORT_PRICE,
    CONF_ALT_PLAN,
    CONF_ALT_SUPPLY,
    CONF_ALT_SUPPLY_FIXED,
    CONF_BATTERY_COST,
    CONF_BATTERY_INSTALLED,
    CONF_BATTERY_SAVED_BEFORE,
    CONF_BILL_DAY,
    CONF_CHARGE,
    CONF_COUNT_FROM,
    CONF_DISCHARGE,
    CONF_EXPORT_LIMIT,
    CONF_EXPORT_LIMIT_FIXED,
    CONF_EXPORT_PRICE,
    CONF_GRID_IN,
    CONF_GRID_OUT,
    CONF_INVESTMENTS,
    CONF_IMPORT_PRICE,
    CONF_SOLAR,
    CONF_SOLAR_COST,
    CONF_SOLAR_INCLUDES_BATTERY,
    CONF_SOLAR_INSTALLED,
    CONF_SOLAR_SAVED_BEFORE,
    CONF_SUPPLY,
    CONF_SUPPLY_FIXED,
    DEFAULT_HISTORY_DAYS,
    DOMAIN,
    UTA_DOMAIN,
    SAVE_DELAY,
    SETTLE,
    SHORT_TERM_DAYS,
    STORAGE_VERSION,
    UPDATE_INTERVAL,
)
from .engine.billing import DAYS, MONTHLY, READS, BillCycle
from .engine.savings import Day, Interval, Ledger, Payback, payback
from .comparison import Comparison
from .sources import uta_plan_sensors
from .utilities import GasTracker, WaterTracker

_LOGGER = logging.getLogger(__name__)


def _date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass
class Settings:
    """An entry's options, with Utility Tariff Assistant's plan resolved to its sensors."""

    grid_in: list[str] = field(default_factory=list)
    grid_out: list[str] = field(default_factory=list)
    solar: list[str] = field(default_factory=list)
    #: The solar sensor is the inverter's output (Huawei): solar = it + charge - discharge
    solar_includes_battery: bool = False
    charge: list[str] = field(default_factory=list)
    discharge: list[str] = field(default_factory=list)
    import_price: str | None = None
    export_price: str | None = None
    supply: str | None = None
    supply_fixed: float = 0.0
    #: Grid export limit: an entity (W or kW, from state history), else a fixed kW; None = no limit
    export_limit: str | None = None
    export_limit_fixed: float | None = None
    #: The plan without solar or battery: same as the plan in use, or its own price and supply charge
    alt_same: bool = True
    alt_import_price: str | None = None
    alt_supply: str | None = None
    alt_supply_fixed: float = 0.0
    solar_cost: float = 0.0
    solar_installed: date | None = None
    solar_saved_before: float = 0.0
    battery_cost: float = 0.0
    battery_installed: date | None = None
    battery_saved_before: float = 0.0
    count_from: date | None = None
    #: Investments that replace something (an EV, a heat pump): each with its meter and what a kWh replaced
    investments: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_options(cls, hass: HomeAssistant, options: dict[str, Any]) -> Settings:
        s = cls(
            grid_in=list(options.get(CONF_GRID_IN) or []),
            grid_out=list(options.get(CONF_GRID_OUT) or []),
            solar=list(options.get(CONF_SOLAR) or []),
            solar_includes_battery=bool(options.get(CONF_SOLAR_INCLUDES_BATTERY)),
            charge=list(options.get(CONF_CHARGE) or []),
            discharge=list(options.get(CONF_DISCHARGE) or []),
            import_price=options.get(CONF_IMPORT_PRICE) or None,
            export_price=options.get(CONF_EXPORT_PRICE) or None,
            supply=options.get(CONF_SUPPLY) or None,
            supply_fixed=_float(options.get(CONF_SUPPLY_FIXED)),
            export_limit=options.get(CONF_EXPORT_LIMIT) or None,
            export_limit_fixed=(
                _float(options[CONF_EXPORT_LIMIT_FIXED]) if options.get(CONF_EXPORT_LIMIT_FIXED) not in (None, "") else None
            ),
            solar_cost=_float(options.get(CONF_SOLAR_COST)),
            solar_installed=_date(options.get(CONF_SOLAR_INSTALLED)),
            solar_saved_before=_float(options.get(CONF_SOLAR_SAVED_BEFORE)),
            battery_cost=_float(options.get(CONF_BATTERY_COST)),
            battery_installed=_date(options.get(CONF_BATTERY_INSTALLED)),
            battery_saved_before=_float(options.get(CONF_BATTERY_SAVED_BEFORE)),
            count_from=_date(options.get(CONF_COUNT_FROM)),
            investments=[i for i in options.get(CONF_INVESTMENTS) or [] if i.get("sensor") and i.get("id")],
        )
        alt = options.get(CONF_ALT_PLAN) or ALT_SAME
        if alt == ALT_SENSORS:
            s.alt_same = False
            s.alt_import_price = options.get(CONF_ALT_IMPORT_PRICE) or None
            s.alt_supply = options.get(CONF_ALT_SUPPLY) or None
            s.alt_supply_fixed = _float(options.get(CONF_ALT_SUPPLY_FIXED))
        elif alt != ALT_SAME:
            sensors = uta_plan_sensors(hass, alt)
            s.alt_same = False
            s.alt_import_price = sensors["import_price"]
            s.alt_supply = sensors["supply"]
        return s

    def start(self, today: date) -> date:
        """The first day counted: the count-from date, else the earliest install date, else a year back."""
        if self.count_from:
            return self.count_from
        installs = [d for d in (self.solar_installed, self.battery_installed) if d]
        return min(installs) if installs else today - timedelta(days=DEFAULT_HISTORY_DAYS)

    def signature(self) -> str:
        """Changes when anything that changes the figures changes (then everything is recounted)."""
        keys = {k: v for k, v in self.__dict__.items() if not k.endswith(("_cost", "_saved_before"))}
        return hashlib.sha256(json.dumps(keys, default=str, sort_keys=True).encode()).hexdigest()[:16]


class Runtime:
    """One Utility Bill Assistant entry's electricity count."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.settings = Settings.from_options(hass, dict(entry.options))
        self.ledger = Ledger()
        #: Where counting got to (UTC); None = not started
        self.pointer: datetime | None = None
        #: The last price each sensor showed, for intervals it recorded none
        self.last_price: dict[str, float] = {}
        #: Days whose daily supply charge (a rate or fixed figure) has been added
        self.supply_days: set[str] = set()
        #: The day counting started
        self.started: date | None = None
        self.backfilling = False
        self._fresh = False
        #: Bills entered by hand and bill payments, each with its utility (kept through a recount)
        self.invoices: list[dict[str, Any]] = []
        self.payments: list[dict[str, Any]] = []
        self.removed: set[str] = set()  # gas or water removed with its bills kept (no device until set up again)
        #: Every Utility Tariff Assistant electricity plan priced on this usage (stage 4)
        self.comparison = Comparison(hass, int(entry.options.get(CONF_BILL_DAY) or 1))
        self._lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []
        self._unsub: CALLBACK_TYPE | None = None
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        #: Gas and water, counted here when set up (each its own store)
        self.gas = GasTracker(hass, entry, self._changed)
        self.water = WaterTracker(hass, entry, self._changed)

    # Lifecycle
    async def async_start(self) -> None:
        saved = await self._store.async_load() or {}
        self.invoices = list(saved.get("invoices", []))
        # "instalments" before v0.1.0b7 (payments of every kind now)
        self.payments = list(saved.get("payments", saved.get("instalments", [])))
        # Gas or water removed, its bills or payments kept: no device until its plan is chosen again
        self.removed = {u for u in saved.get("removed", []) if not getattr(self, u).configured}
        await self.comparison.async_prepare()
        if saved.get("signature") == self.settings.signature():
            self.ledger = Ledger.from_dict(saved.get("ledger", {}))
            self.pointer = dt_util.parse_datetime(saved["pointer"]) if saved.get("pointer") else None
            self.last_price = dict(saved.get("prices", {}))
            self.supply_days = set(saved.get("supply_days", []))
            self.started = _date(saved.get("started"))
            if not self.comparison.restore(saved.get("comparison") or {}):
                # New plans (or new bill periods): priced again from the last bill's start, caught up on their own
                first = self.comparison.last_bill_start(dt_util.now().date())
                if self.started and first < self.started:
                    first = self.started
                self.comparison.reset(_floor(dt_util.as_utc(dt_util.start_of_local_day(first)), timedelta(hours=1)))
        else:
            self._reset()
        await self.gas.async_start()
        await self.water.async_start()
        self._unsub = async_track_time_interval(self.hass, self._async_tick, UPDATE_INTERVAL)
        self.entry.async_create_background_task(self.hass, self.async_run(), f"{DOMAIN} count")

    async def async_stop(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        await self.gas.async_stop()
        await self.water.async_stop()
        await self._store.async_save(self._data())

    def _reset(self) -> None:
        self.ledger = Ledger()
        self.last_price = {}
        self.supply_days = set()
        self.started = self.settings.start(dt_util.now().date())
        # Hour-aligned, as the statistics are
        self.pointer = dt_util.start_of_local_day(self.started).astimezone(dt_util.UTC).replace(minute=0)
        self.comparison.reset(self.pointer)
        self._fresh = True  # the first run moves the start up to the first day with energy

    async def _start_at_first_energy(self) -> None:
        """A new count starts on the first day the energy sensors have statistics for, when that's after the
        settings' start: days before it would only add supply charges (no energy, no prices)."""
        self._fresh = False
        s = self.settings
        ids = [*s.grid_in, *s.grid_out, *s.solar, *s.charge, *s.discharge]
        if not ids or self.started is None:
            return
        today = dt_util.now().date()
        first = await recorded.async_first_energy_day(self.hass, ids, self.started) or today
        if first > self.started:
            self.started = min(first, today)
            self.pointer = dt_util.start_of_local_day(self.started).astimezone(dt_util.UTC).replace(minute=0)
            self.comparison.reset(self.pointer)

    async def async_rebuild(self) -> None:
        """Count everything again from the start (the `recalculate` action)."""
        async with self._lock:
            self._reset()
        await self.async_run()

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    def _gas_plans_changed(self) -> bool:
        """A gas plan added or removed in Utility Tariff Assistant (its sensors come and go with a reload)."""
        if not self.gas.configured or getattr(self.gas, "compare", None) is None:
            return False
        from .sources import uta_fuel_plans  # noqa: PLC0415

        return set(uta_fuel_plans(self.hass, "gas")) != set(self.gas.compare)

    async def _async_tick(self, _now: datetime) -> None:
        if self.comparison.signature != self.comparison.current_signature() or self._gas_plans_changed():
            # A plan added, replaced or removed in Utility Tariff Assistant (or its bill periods): its sensors come
            # and go with a reload, which prices the plans again from the last bill's start
            self.hass.config_entries.async_schedule_reload(self.entry.entry_id)
            return
        await self.async_run()

    # Counting
    async def async_run(self) -> None:
        """Count from the pointer to `SETTLE` before now: hourly statistics while far behind, then 5-minute."""
        if self._lock.locked():
            return
        async with self._lock:
            now = dt_util.utcnow()
            end = _floor(now - SETTLE, timedelta(minutes=5))
            hourly_end = _floor(now - timedelta(days=SHORT_TERM_DAYS), timedelta(hours=1))
            if self.pointer is None:
                self._reset()
            if self._fresh:
                await self._start_at_first_energy()
            assert self.pointer is not None  # noqa: S101 - set by _reset
            self.backfilling = self.pointer < hourly_end
            try:
                await self._catch_up_comparison(hourly_end)
                while self.pointer < hourly_end:
                    chunk_end = min(self.pointer + BACKFILL_CHUNK, hourly_end)
                    await self._count(_floor(self.pointer, timedelta(hours=1)), chunk_end, "hour")
                    self._changed()
                if self.pointer < end:
                    await self._count(self.pointer, end, "5minute")
            finally:
                self.backfilling = False
            self._store.async_delay_save(self._data, SAVE_DELAY)
            self._changed()

    async def _catch_up_comparison(self, hourly_end: datetime) -> None:
        """The plans priced on their own up to where the bills have been counted (after the plans changed)."""
        assert self.pointer is not None  # noqa: S101
        while (cp := self.comparison.pointer) is not None and cp < min(hourly_end, self.pointer):
            await self._count(_floor(cp, timedelta(hours=1)), min(cp + BACKFILL_CHUNK, hourly_end, self.pointer),
                              "hour", compare_only=True)
        if (cp := self.comparison.pointer) is not None and cp < self.pointer:
            await self._count(cp, self.pointer, "5minute", compare_only=True)

    async def _count(self, start: datetime, end: datetime, period: str, compare_only: bool = False) -> None:
        """Count the intervals from `start` to `end` into the bills (and the plans, when they're caught up); with
        `compare_only`, into the plans alone."""
        s = self.settings
        feed = compare_only or (self.comparison.pointer is not None and self.comparison.pointer <= start)
        step = recorded.PERIOD_LENGTH[period]
        supply_total = s.supply if recorded.is_running_total(self.hass, s.supply) else None
        prices = [p for p in (s.import_price, s.export_price, s.alt_import_price) if p]
        ids = [*s.grid_in, *s.grid_out, *s.solar, *s.charge, *s.discharge, *prices]
        ids += [i["sensor"] for i in s.investments]
        if supply_total:
            ids.append(supply_total)
        rows = await recorded.async_statistics(self.hass, start, end, ids, period)
        rates = await self._daily_rates(start, end, actual=supply_total is None)
        limit_at = await self._export_limits(start, end)
        hours = step.total_seconds() / 3600

        def change(keys: list[str], ts: float) -> float:
            return sum(max(0.0, (rows.get(k, {}).get(ts) or {}).get("change") or 0.0) for k in keys)

        def price(key: str | None, ts: float) -> float | None:
            if not key:
                return None
            mean = (rows.get(key, {}).get(ts) or {}).get("mean")
            if mean is not None:
                self.last_price[key] = float(mean)
            return self.last_price.get(key)

        t = start
        while t < end:
            ts = t.timestamp()
            local_day = dt_util.as_local(t).date()
            import_price = price(s.import_price, ts)
            charge, discharge = change(s.charge, ts), change(s.discharge, ts)
            solar = change(s.solar, ts)
            if s.solar_includes_battery:
                solar = max(0.0, solar + charge - discharge)
            iv = Interval(
                grid_in=change(s.grid_in, ts),
                grid_out=change(s.grid_out, ts),
                solar=solar,
                charge=charge,
                discharge=discharge,
                import_price=import_price,
                export_price=price(s.export_price, ts),
                alt_import_price=None if s.alt_same else price(s.alt_import_price, ts),
                export_cap=None if (kw := limit_at(t)) is None else kw * hours,
            )
            if feed:
                self.comparison.add(t, t + step, iv)
            if compare_only:
                t += step
                continue
            day = self.ledger.day(local_day)
            day.add(hour=dt_util.as_local(t).hour, iv=iv)
            self._count_investments(day, change, ts, import_price, price(s.export_price, ts))
            if supply_total:
                running = change([supply_total], ts)
                day.supply_actual += running
                if s.alt_same:
                    day.supply_alt += running
            key = local_day.isoformat()
            if key not in self.supply_days:
                self.supply_days.add(key)
                actual, alt = rates.get(local_day, (0.0, 0.0))
                day.supply_actual += actual
                day.supply_alt += actual if s.alt_same else alt
            t += step
        if feed:
            self.comparison.pointer = end
        if not compare_only:
            self.pointer = end

    def _count_investments(
        self, day: Day, change: Callable[[list[str], float], float], ts: float,
        import_price: float | None, export_price: float | None,
    ) -> None:
        """What each investment's kWh replaced, less what the kWh cost: at the export price in an interval the home
        exported (spare solar ran it), else the import price."""
        if import_price is None:
            return
        exported = change(self.settings.grid_out, ts) > 0
        rate = (export_price or 0.0) if exported else import_price
        for inv in self.settings.investments:
            kwh = change([inv["sensor"]], ts)
            if kwh:
                day.add_extra(inv["id"], kwh, kwh * (float(inv.get("replaced_per_kwh") or 0) - rate))

    async def _export_limits(self, start: datetime, end: datetime) -> Callable[[datetime], float | None]:
        """The export limit (kW) in force at each moment: the entity's recorded value, else the fixed figure, else
        the entity's value now. None: no limit set."""
        s = self.settings
        if not s.export_limit:
            fixed = s.export_limit_fixed
            return lambda _t: fixed
        values = await recorded.async_power_history(self.hass, s.export_limit, start, end)
        # Before its history: the fixed limit when one is given, else its value now
        fallback = s.export_limit_fixed
        if fallback is None:
            fallback = recorded.power_now(self.hass, s.export_limit)
        times = [t for t, _ in values]

        def at(moment: datetime) -> float | None:
            i = bisect_right(times, moment) - 1
            if i >= 0:
                return values[i][1]
            return values[0][1] if values else fallback

        return at

    async def _daily_rates(self, start: datetime, end: datetime, actual: bool) -> dict[date, tuple[float, float]]:
        """Each day's supply charge (plan in use, plan without solar or battery) where it's a rate or a fixed figure:
        the sensor's value at the start of the day, as recorded, else its value now, else the fixed figure."""
        s = self.settings
        first, last = dt_util.as_local(start).date(), dt_util.as_local(end).date()

        async def values(entity: str | None, fixed: float) -> dict[date, float]:
            now = recorded.state_number(self.hass, entity)
            recorded_days = await recorded.async_daily_values(self.hass, entity, first, last) if entity else {}
            out: dict[date, float] = {}
            day = first
            while day <= last:
                out[day] = recorded_days.get(day, now if now is not None else fixed)
                day += timedelta(days=1)
            return out

        actual_days = await values(s.supply, s.supply_fixed) if actual else {}
        alt_days = await values(s.alt_supply, s.alt_supply_fixed) if not s.alt_same else {}
        days = set(actual_days) | set(alt_days)
        return {d: (actual_days.get(d, 0.0), alt_days.get(d, 0.0)) for d in days}

    def _data(self) -> dict[str, Any]:
        return {
            "signature": self.settings.signature(),
            "ledger": self.ledger.as_dict(),
            "pointer": self.pointer.isoformat() if self.pointer else None,
            "prices": self.last_price,
            "supply_days": sorted(self.supply_days),
            "started": self.started.isoformat() if self.started else None,
            "invoices": self.invoices,
            "payments": self.payments,
            "removed": sorted(self.removed),
            "comparison": self.comparison.to_dict(),
        }

    async def async_save(self) -> None:
        """Save now (a utility removed: the entry reloads next)."""
        await self._store.async_save(self._data())

    @callback
    def saved(self) -> None:
        """Something entered by hand changed: save soon and update the sensors."""
        self._store.async_delay_save(self._data, SAVE_DELAY)
        self._changed()

    @callback
    def _changed(self) -> None:
        for update in list(self._listeners):
            update()

    # Figures
    def cycle(self) -> BillCycle:
        """Bill periods: Utility Tariff Assistant's Active Tariff settings (read, not its code), else monthly on
        this entry's bill day. UTA's next scheduled meter read (`billing_next_read`, UTA v1.4.0) is a start on the
        day after it, as UTA takes it, so both repos' periods roll on the same day."""
        for entry in self.hass.config_entries.async_entries(UTA_DOMAIN):
            if entry.data.get("kind") == "active":
                o = entry.options
                mode = o.get("billing_mode") or MONTHLY
                starts = {d for d in (_date(v) for v in o.get("billing_starts") or []) if d}
                if next_read := _date(o.get("billing_next_read")):
                    starts.add(next_read + timedelta(days=1))
                return BillCycle(
                    mode=mode if mode in (MONTHLY, DAYS, READS) else MONTHLY,
                    day=int(o.get("billing_day") or 1),
                    every=int(o.get("billing_every") or 28),  # UTA's default
                    anchor=_date(o.get("billing_anchor")),
                    starts=tuple(sorted(starts)),
                )
        return BillCycle(day=int(self.entry.options.get(CONF_BILL_DAY) or 1))

    def period(self, which: str) -> tuple[date | None, date]:
        """(first day, last day) of today, the bill, the last bill, the month, the year or since counting began."""
        today = dt_util.now().date()
        if which == "today":
            return today, today
        if which == "month":
            return today.replace(day=1), today
        if which == "year":
            return today.replace(month=1, day=1), today
        if which in ("bill", "last_bill"):
            cycle = self.cycle()
            start = cycle.start(today)
            if which == "bill":
                return start, today
            return cycle.previous_start(start), start - timedelta(days=1)
        return self.started, today

    def total(self, which: str) -> Day:
        start, end = self.period(which)
        return self.ledger.total(start=start, end=end)

    def estimate(self) -> dict[str, Any]:
        """This bill when it ends: what it's come to so far, carried on at the same rate a day."""
        cycle = self.cycle()
        now = dt_util.now()
        start = cycle.start(now.date())
        end = cycle.next_start(start) - timedelta(days=1)
        days = (end - start).days + 1
        so_far = self.total("bill").bill_actual
        elapsed = (now.date() - start).days + (now.hour * 60 + now.minute) / 1440
        estimate = so_far / elapsed * days if elapsed >= 1 else None
        return {"estimate": estimate, "so_far": so_far, "start": start, "end": end, "days": days,
                "elapsed": round(elapsed, 2), "last_bill": self.total("last_bill").bill_actual}

    def year_forecast(self) -> dict[str, Any]:
        """This calendar year: so far, plus the rest at the last year's average a day (up to yesterday)."""
        today = dt_util.now().date()
        so_far = self.total("year").bill_actual
        recent = self.ledger.total(start=today - timedelta(days=365), end=today - timedelta(days=1))
        counted = sum(1 for k in self.ledger.days if (today - timedelta(days=365)).isoformat() <= k < today.isoformat())
        per_day = recent.bill_actual / counted if counted >= 7 else None
        remaining = (date(today.year, 12, 31) - today).days + 1
        forecast = None if per_day is None else so_far + per_day * remaining
        return {"forecast": forecast, "so_far": so_far, "per_day": per_day, "days_left": remaining}

    def investment_paybacks(self) -> dict[str, Payback]:
        today = dt_util.now().date()
        return {
            inv["id"]: payback(self.ledger, inv["id"], float(inv.get("cost") or 0), _date(inv.get("installed")), today,
                               float(inv.get("saved_before") or 0))
            for inv in self.settings.investments
        }

    def paybacks(self) -> dict[str, Payback]:
        s = self.settings
        today = dt_util.now().date()
        installs = [d for d in (s.solar_installed, s.battery_installed) if d]
        return {
            "solar": payback(self.ledger, "solar", s.solar_cost, s.solar_installed, today, s.solar_saved_before),
            "battery": payback(
                self.ledger, "battery", s.battery_cost, s.battery_installed, today, s.battery_saved_before
            ),
            "total": payback(
                self.ledger,
                "total",
                s.solar_cost + s.battery_cost,
                min(installs) if installs else None,
                today,
                s.solar_saved_before + s.battery_saved_before,
            ),
        }


def _floor(moment: datetime, step: timedelta) -> datetime:
    """`moment` rounded down to a whole `step` in UTC (statistics are aligned to UTC hours and 5 minutes)."""
    epoch = datetime(2000, 1, 1, tzinfo=dt_util.UTC)
    return epoch + ((moment.astimezone(dt_util.UTC) - epoch) // step) * step
