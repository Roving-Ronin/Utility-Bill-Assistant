"""Gas and water, counted here (Option 1 stage 3): the meter a day at a time, readings by hand, bills entered, bill
periods, and the bill priced on the plan in use.

The counting and pricing are the Utility Tariff Engine's (`counters`, MIT), the same maths Utility Tariff Assistant
priced gas and water with. The plan in use is one of Utility Tariff Assistant's plan entries: its pinned plan is read
from the entry (data, not its code). The meter, the bill's figures and the bill period schedule are this entry's own
options; what was counted, bills entered, readings and bill periods started are kept in a store per utility.

On its first start a utility's store is seeded once from Utility Tariff Assistant's own store for it (the same
layout: the counters came from there), so the days it counted and the bills and readings entered there carry over.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_point_in_utc_time, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from utility_tariff_engine import Resolver, gas, load_plan, water
from utility_tariff_engine.billing import BillingCycle
from utility_tariff_engine.counters import VOLUME_TO_KL, GasCounter, GasPricing, WaterCounter, WaterPricing

from .const import (
    BILLING_FIELDS,
    CONF_GAS_CORRECTION,
    CONF_GAS_HEATING_VALUE,
    CONF_GAS_HEATING_ZONE,
    CONF_GAS_PLAN,
    CONF_GAS_SENSOR,
    CONF_WATER_BILL_INCLUDES,
    CONF_WATER_FIGURES,
    CONF_WATER_FIXED_BILLING,
    CONF_WATER_METER_MM,
    CONF_WATER_PLAN,
    CONF_WATER_SENSOR,
    CONF_WATER_SEWERED,
    CONF_WATER_SKIP,
    DOMAIN,
    HEATING_VALUES_URL,
    SAVE_DELAY,
    UTA_DOMAIN,
    UTILITY_GAS,
    UTILITY_WATER,
)
from .recorded import async_meter_days
from .sources import uta_pinned_plan

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1
KEEP_STARTS = 6


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def build_resolver(plan: dict[str, Any]) -> Resolver:
    """A plan's resolver, its holiday calendars loaded (time zone and holiday data are read from disk: run it in the
    executor)."""
    resolver = Resolver(load_plan(plan))
    year = date.today().year
    for version in resolver.versions:
        for y in (year, year + 1):
            resolver.is_holiday(version, date(y, 1, 1))
    return resolver


async def async_heating_zones(hass: HomeAssistant) -> dict[str, dict[str, Any]] | None:
    """Victoria's heating value zones from the plan library (AEMO's daily figures: zone number -> name, household,
    values by date), or None when the table can't be read (offline)."""
    try:
        async with async_get_clientsession(hass).get(HEATING_VALUES_URL, timeout=30) as response:
            table = await response.json(content_type=None) if response.status == 200 else {}
    except (OSError, ValueError, TimeoutError):
        _LOGGER.debug("Couldn't fetch the heating values", exc_info=True)
        return None
    zones = (((table or {}).get("states") or {}).get("VIC") or {}).get("zones")
    return zones if isinstance(zones, dict) and zones else None


class Tracker:
    """One utility counted here: its store, meter sensor, bill periods, the plan in use and a midnight tick."""

    utility: str
    plan_key: str
    sensor_key: str
    default_mode = "reads"  # gas and water meters are mostly read by hand, every two or three months

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, changed: Callable[[], None]) -> None:
        self.hass, self.entry, self._changed = hass, entry, changed
        self._store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}.{self.utility}")
        self.starts: list[str] = []  # bill periods started (a bill's end, a meter read), ISO dates
        self.next_read: str | None = None  # the next scheduled meter read a bill printed
        self.started: str | None = None  # the day counting began (ISO): the usage sensors count from it
        self.backfilled: str | None = None  # the meter sensor the recorder's statistics were read for
        self.forgotten = False  # removed (async_forget): nothing is saved any more
        self.plan: dict[str, Any] | None = None
        self.plan_title: str | None = None
        self._unsubs: list[Callable[[], None]] = []

    # ----- settings -----

    @property
    def options(self) -> dict[str, Any]:
        return dict(self.entry.options)

    @property
    def configured(self) -> bool:
        """Set up here: a plan in use chosen."""
        return bool(self.options.get(self.plan_key))

    @property
    def sensor(self) -> str | None:
        return self.options.get(self.sensor_key) or None

    @property
    def metered(self) -> bool:
        return self.sensor is not None

    def cycle(self) -> BillingCycle:
        """Bill periods: the schedule in the options, with the starts entered and the day after the next read."""
        plain = {f: self.options.get(f"{self.utility}_{f}") for f in BILLING_FIELDS}
        plain["billing_mode"] = plain["billing_mode"] or self.default_mode
        plain |= {"billing_starts": self.starts, "billing_next_read": self.next_read}
        try:
            return BillingCycle.from_options(plain)
        except ValueError:
            return BillingCycle(mode="reads", starts=BillingCycle.from_options({"billing_starts": self.starts}).starts)

    def start_period(self, day: date) -> None:
        """A bill period starting on `day` (the day after a bill's end)."""
        if day <= dt_util.now().date():
            self.starts = sorted({*self.starts, day.isoformat()} - {self._after_read()})[-KEEP_STARTS:]

    def _after_read(self) -> str | None:
        read = _day(self.next_read)
        return (read + timedelta(days=1)).isoformat() if read else None

    # ----- lifecycle -----

    async def async_start(self) -> None:
        if not self.configured:
            return
        self.plan = uta_pinned_plan(self.hass, self.options.get(self.plan_key))
        entry = self.hass.config_entries.async_get_entry(self.options[self.plan_key])
        self.plan_title = entry.title if entry else None
        stored = await self._store.async_load()
        if stored is None:
            stored = await self._seed_from_uta()
        self.starts = list(stored.get("starts") or [])
        self.next_read = stored.get("next_read")
        self._load(stored, same_meter=stored.get("sensor") == self.sensor)
        # The day counting began: kept from before, else the earliest day carried over or counted, else today
        self.started = (stored.get("started") if stored.get("sensor") == self.sensor else None) or self._first_day()
        self.backfilled = stored.get("backfilled")
        await self._async_prepare()
        if self.sensor:
            self._unsubs.append(async_track_state_change_event(self.hass, [self.sensor], self._async_meter_changed))
            if (reading := self._reading(self.hass.states.get(self.sensor))) is not None:
                self._baseline(*reading)
        self._close()
        self._save()
        self._schedule_midnight()
        if self.sensor and self.backfilled != self.sensor and "recorder" in self.hass.config.components:
            self.entry.async_create_background_task(self.hass, self.async_backfill(), f"{DOMAIN} {self.utility} backfill")

    async def async_backfill(self) -> dict[str, Any]:
        """This bill period and the last from the meter sensor's statistics (once a meter: a new sensor reads again),
        so the bill so far isn't only what was counted since setup. Days an entered bill covers keep the bill's; the
        lifetime usage isn't touched (it counts live)."""
        if not self.sensor:
            return {"days": 0}
        today, cycle = self.today(), self.cycle()
        first = cycle.start_for(cycle.start_for(today) - timedelta(days=1))
        days, unit = await async_meter_days(self.hass, self.sensor, first)
        # No statistics yet (a new sensor): the days counted live stay
        filled = self.counter.backfill(days, first, today, unit) if days and unit in self.units else 0
        self.backfilled = self.sensor
        self.counter.cycle = self.cycle()
        self._close()
        self.saved()
        _LOGGER.info("%s: %d days from %s filled in from the recorder", self.utility, filled, first)
        return {"days": filled, "from": first.isoformat(), "unit": unit}

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self.configured and not self.forgotten:
            await self._store.async_save(self._data())

    async def async_forget(self) -> None:
        """The utility removed: counting stops and what it counted goes. The store keeps only a marker, so choosing a
        plan again starts fresh rather than carrying Utility Tariff Assistant's counts over again (only a missing
        store is seeded)."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self.forgotten = True
        await self._store.async_save({"removed": dt_util.now().date().isoformat()})

    async def _seed_from_uta(self) -> dict[str, Any]:
        """Utility Tariff Assistant's store for this utility, once (the days it counted, bills and readings entered
        there), and the bill periods started in its options. Its meter's counts carry over only for the same meter."""
        data = await Store(self.hass, 1, f"{UTA_DOMAIN}.{self.utility}").async_load() or {}
        if not data:
            return {"sensor": self.sensor}
        from .sources import uta_active_options  # noqa: PLC0415

        options = uta_active_options(self.hass)
        seeded = dict(data)
        seeded["starts"] = list(options.get(f"{self.utility}_billing_starts") or [])
        seeded["next_read"] = options.get(f"{self.utility}_billing_next_read")
        _LOGGER.info("%s: carried over from Utility Tariff Assistant (%d days, %d bills)", self.utility,
                     len(data.get("days") or {}), len(data.get("bills") or []))
        return seeded

    def _schedule_midnight(self) -> None:
        tomorrow = dt_util.start_of_local_day() + timedelta(days=1)
        self._unsubs.append(async_track_point_in_utc_time(self.hass, self._async_midnight, dt_util.as_utc(tomorrow)))

    async def _async_midnight(self, _now: datetime) -> None:
        # A new day: today's totals restart, a bill period may have ended (whole days of fixed charges)
        await self._async_prepare()
        self._close()
        self.saved()
        self._schedule_midnight()

    @callback
    def _async_meter_changed(self, event: Event[EventStateChangedData]) -> None:
        new = event.data["new_state"]
        if (reading := self._reading(new)) is None:
            return
        self._count(*reading, dt_util.as_local(new.last_updated).date())
        self.saved()

    def _reading(self, state: State | None) -> tuple[float, str] | None:
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        unit = state.attributes.get("unit_of_measurement")
        if unit not in self.units:
            return None
        try:
            return float(state.state), unit
        except ValueError:
            return None

    @callback
    def saved(self) -> None:
        self._save()
        self._changed()

    def _save(self) -> None:
        if not self.forgotten:
            self._store.async_delay_save(self._data, SAVE_DELAY)

    def _data(self) -> dict[str, Any]:
        return self.counter.to_dict() | {"sensor": self.sensor, "starts": self.starts, "next_read": self.next_read,
                                         "started": self.started, "backfilled": self.backfilled}

    def _first_day(self) -> str:
        days = [d for d in self.counter.days if self.counter.days[d]]
        since = getattr(self.counter, "since", None)  # water's first day (fixed charges count from it)
        first = min([*days, *([since] if since else [])], default=None)
        return (first or dt_util.now().date()).isoformat()

    # ----- for the actions -----

    def today(self) -> date:
        return dt_util.now().date()

    def record_reading(self, reading: float, day: date, correct_only: bool = False) -> dict[str, Any]:
        """A meter reading entered by hand (no meter sensor): the usage since the last reading spread over its days."""
        result = self.counter.record_reading(reading, day, self.today(), self.metered, correct_only)
        self._close()
        self.saved()
        return result

    def set_meter(self, reading: float, day: date) -> dict[str, Any]:
        """The dial's figure (the Meter Reading): with a meter sensor it lines the reading up (usage unchanged),
        without one it's a reading."""
        if not self.metered:
            return self.record_reading(reading, day)
        figure = self.sensor_volume()
        if figure is None:
            raise ValueError(f"the {self.utility} meter sensor has no volume figure to line up")
        result = self.counter.calibrate(reading, day, figure)
        self.saved()
        return result

    def meter_now(self) -> float | None:
        return self.counter.meter_now(self.sensor_volume(), self.metered)

    # ----- each utility's -----

    units: dict[str, float]
    counter: Any

    def _load(self, stored: dict[str, Any], same_meter: bool) -> None:
        raise NotImplementedError

    async def _async_prepare(self) -> None:
        """Ready the plan's pricing (and anything fetched) before counting."""

    def _baseline(self, value: float, unit: str) -> None:
        if self.counter.last_reading is None or self.counter.unit != unit:
            self.counter.unit, self.counter.last_reading = unit, value  # counting starts from here

    def _count(self, value: float, unit: str, day: date) -> None:
        self.counter.count(value, unit, day, self.today())

    def _close(self) -> None:
        raise NotImplementedError

    def sensor_volume(self) -> float | None:
        raise NotImplementedError


class GasTracker(Tracker):
    """Gas: counted in the meter's own unit, so a bill's heat value and correction factor reprice its days."""

    utility = UTILITY_GAS
    plan_key = CONF_GAS_PLAN
    sensor_key = CONF_GAS_SENSOR
    units = {**gas.VOLUME_TO_M3, **gas.ENERGY_TO_MJ}

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, changed: Callable[[], None]) -> None:
        super().__init__(hass, entry, changed)
        self.counter = GasCounter()
        self.pricing: GasPricing | None = None
        self.resolver: Resolver | None = None

    def _load(self, stored: dict[str, Any], same_meter: bool) -> None:
        self.counter = GasCounter(
            heating_value=_float(self.options.get(CONF_GAS_HEATING_VALUE)),
            correction=_float(self.options.get(CONF_GAS_CORRECTION)),
        )
        self.counter.load(stored, same_meter=same_meter,
                          same_zone=stored.get("zone") == self.options.get(CONF_GAS_HEATING_ZONE))
        self.counter.cycle = self.cycle()

    async def _async_prepare(self) -> None:
        self.counter.cycle = self.cycle()
        if self.plan is not None and self.pricing is None:
            try:
                resolver = await self.hass.async_add_executor_job(build_resolver, self.plan)
            except (ValueError, KeyError, TypeError) as err:
                _LOGGER.warning("The gas plan %s can't be read: %s", self.plan_title, err)
            else:
                self.resolver = resolver
                self.pricing = GasPricing.from_resolver(resolver)
        await self._async_prepare_comparison()
        await self._async_load_zone()

    async def _async_prepare_comparison(self) -> None:
        """Every gas plan entry in Utility Tariff Assistant, to price on these counts (stage 4): id -> title, slug,
        pricing."""
        if getattr(self, "compare", None) is not None:
            return
        from .sources import uta_fuel_plans  # noqa: PLC0415

        self.compare: dict[str, dict[str, Any]] = {}
        for entry_id, title in uta_fuel_plans(self.hass, UTILITY_GAS).items():
            entry = self.hass.config_entries.async_get_entry(entry_id)
            plan = uta_pinned_plan(self.hass, entry_id)
            if entry is None or plan is None:
                continue
            try:
                resolver = await self.hass.async_add_executor_job(build_resolver, plan)
            except (ValueError, KeyError, TypeError) as err:
                _LOGGER.warning("The gas plan %s can't be priced: %s", title, err)
                continue
            self.compare[entry_id] = {"title": title, "slug": str(entry.data.get("slug") or entry_id),
                                      "pricing": GasPricing.from_resolver(resolver)}

    def plan_bills(self, which: str = "total") -> dict[str, dict[str, Any]]:
        """Each gas plan's bill on these counts: id -> title, slug, bill (None before anything's counted)."""
        today = self.today()
        return {entry_id: {"title": c["title"], "slug": c["slug"],
                           "bill": self.counter.price_bill(c["pricing"], today, which)}
                for entry_id, c in (getattr(self, "compare", None) or {}).items()}

    async def _async_load_zone(self) -> None:
        """A Victorian heating value zone's daily figures from the plan library (AEMO's; kept in the store)."""
        zone = self.options.get(CONF_GAS_HEATING_ZONE)
        if not zone or (zones := await async_heating_zones(self.hass)) is None:  # offline: the values kept stand in
            return
        values = (zones.get(str(zone)) or {}).get("values")
        if isinstance(values, dict):
            self.counter.add_zone_values(values, self.today())

    def _data(self) -> dict[str, Any]:
        return super()._data() | {"zone": self.options.get(CONF_GAS_HEATING_ZONE)}

    def _close(self) -> None:
        if self.pricing:
            self.counter.close_finished(self.pricing, self.today())

    def sensor_volume(self) -> float | None:
        reading = self._reading(self.hass.states.get(self.sensor)) if self.sensor else None
        if reading is None or not gas.is_volume(reading[1]):
            return None
        return reading[0] * gas.VOLUME_TO_M3[reading[1]]

    # ----- figures -----

    def totals(self) -> dict[str, dict[str, float]]:
        return self.counter.totals(self.pricing, self.today()) if self.pricing else {}

    def price_now(self) -> tuple[float | None, dict[str, Any]]:
        if not self.pricing:
            return None, {}
        return self.counter.price_now(self.pricing, self.today())

    def price_m3(self) -> float | None:
        rate, _ = self.price_now()
        return None if rate is None else gas.price_per_m3(rate, *self.counter.factors(self.today()))

    def supply_rate(self) -> float | None:
        return self.pricing.supply_rate(self.today()) if self.pricing else None

    def enter_bill(self, start: date, end: date, heating_value: float, correction: float,
                   start_read: float | None = None, end_read: float | None = None,
                   next_read: date | None = None, usage_mj: float | None = None) -> dict[str, Any]:
        """A gas bill's figures: its days repriced (to its reads, or the MJ it prints when it has no reads); the next
        bill period starts the day after it. Returns what its days come to on the plan in use (usage, supply, bill)
        and its MJ."""
        self.counter.enter_bill(start, end, heating_value, correction, self.today(), start_read, end_read, self.metered,
                                billed_mj=usage_mj if start_read is None or end_read is None else None)
        if next_read is not None:
            self.next_read = next_read.isoformat()
        self.start_period(end + timedelta(days=1))
        self.counter.cycle = self.cycle()
        result: dict[str, Any] = {"mj": round(sum(self.counter.mj_by_day(start, end).values()), 2)}
        if self.pricing:
            priced = self.counter.bill_to(self.pricing, start, end)
            result |= {"usage_cost": round(priced["usage"], 2), "supply": round(priced["supply"], 2),
                       "bill": round(priced["usage"] + priced["supply"], 2)}
        self._close()
        self.saved()
        return result


class WaterTracker(Tracker):
    """Water: kL a day, the home's settings (meter size, sewer, charges) and what the Water bill includes."""

    utility = UTILITY_WATER
    plan_key = CONF_WATER_PLAN
    sensor_key = CONF_WATER_SENSOR
    units = VOLUME_TO_KL

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, changed: Callable[[], None]) -> None:
        super().__init__(hass, entry, changed)
        self.counter = WaterCounter(since=dt_util.now().date())
        self.pricing: WaterPricing | None = None

    def _load(self, stored: dict[str, Any], same_meter: bool) -> None:
        self.counter = WaterCounter(since=dt_util.now().date())
        self.counter.load(stored, same_meter=same_meter)
        self.counter.cycle = self.cycle()
        # The make-up the Water Bill was shown with (kept from the start: at stop the options may already hold a new
        # one), and the one it's shown with from now
        self._shown_before = stored.get("bill_includes")
        self.shown_includes = self.includes

    async def async_start(self) -> None:
        await super().async_start()
        before = getattr(self, "_shown_before", None)
        if self.configured and before and before != self.shown_includes and "recorder" in self.hass.config.components:
            from .water_statistics import async_rewrite_bill_statistics  # noqa: PLC0415

            self.entry.async_create_background_task(
                self.hass, async_rewrite_bill_statistics(self.hass, self.entry.entry_id, self, before,
                                                         self.shown_includes),
                f"{DOMAIN} water bill statistics")

    def _data(self) -> dict[str, Any]:
        return super()._data() | {"bill_includes": getattr(self, "shown_includes", self.includes)}

    async def _async_prepare(self) -> None:
        self.counter.cycle = self.cycle()
        if self.plan is not None:
            o = self.options
            settings = water.home_settings(self.plan, o.get(CONF_WATER_METER_MM), o.get(CONF_WATER_SEWERED, True),
                                           o.get(CONF_WATER_SKIP) or (), o.get(CONF_WATER_FIGURES) or {},
                                           o.get(CONF_WATER_FIXED_BILLING))
            self.pricing = WaterPricing(self.plan, settings, self.plan_title or "")

    @property
    def includes(self) -> str:
        value = self.options.get(CONF_WATER_BILL_INCLUDES)
        return value if value in water.BILL_INCLUDES else water.DEFAULT_BILL_INCLUDES

    def _close(self) -> None:
        if self.pricing:
            self.counter.close_finished(self.pricing, self.today())

    def sensor_volume(self) -> float | None:
        reading = self._reading(self.hass.states.get(self.sensor)) if self.sensor else None
        return None if reading is None else reading[0] * VOLUME_TO_KL[reading[1]]

    # ----- figures -----

    def totals(self) -> dict[str, dict[str, float]]:
        return self.counter.totals(self.pricing, self.today(), self.includes) if self.pricing else {}

    def price_now(self) -> tuple[float | None, dict[str, Any]]:
        if not self.pricing:
            return None, {}
        return self.counter.price_now(self.pricing, self.today())

    def fixed_rate(self) -> float | None:
        return sum(f.per_day for f in self.pricing.fixed()) if self.pricing else None

    def fixed_detail(self) -> dict[str, Any]:
        return self.counter.fixed_detail(self.pricing, self.today()) if self.pricing else {}

    def enter_bill(self, start: date, end: date, kl: float, reads: tuple[float, float] | None = None,
                   next_read: date | None = None) -> dict[str, Any]:
        """A water bill: its kL on its days; the bill and the next one are bill periods. Returns its amounts on the
        plan in use (usage cost, fixed charges, the Water bill) and its kL."""
        self.counter.enter_bill(start, end, kl, self.today(), reads, self.metered)
        if next_read is not None:
            self.next_read = next_read.isoformat()
        self.start_period(start)  # the bill itself is a bill period (meter reads)
        self.start_period(end + timedelta(days=1))
        self.counter.cycle = self.cycle()
        result: dict[str, Any] = {"kl": round(kl, 4)}
        if self.pricing:
            amounts = self.counter.amounts(self.counter.parts(self.pricing, start, end), self.includes, self.pricing)
            result |= {k: round(v, 2) for k, v in amounts.items()}
        self._close()
        self.saved()
        return result


def _float(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


async def async_remove_utility(hass: HomeAssistant, entry: ConfigEntry, utility: str, keep_entered: bool) -> dict[str, Any]:
    """Remove gas or water (maintainer 2026-12-19): its counting and store go, and its bills and payments too unless
    kept. Kept ones stay in the entry's Store but don't bring the device back until its plan is chosen again
    (`Runtime.removed`). Returns the options without the utility's settings (`gas_*` / `water_*`): saving them reloads
    the entry, which drops the device and its entities. Electricity is untouched (its settings aren't these)."""
    from .invoices import utility_of  # noqa: PLC0415

    runtime = entry.runtime_data
    await getattr(runtime, utility).async_forget()
    runtime.removed.add(utility)
    if not keep_entered:
        runtime.invoices = [i for i in runtime.invoices if utility_of(i) != utility]
        runtime.payments = [p for p in runtime.payments if utility_of(p) != utility]
    await runtime.async_save()
    _LOGGER.info("%s removed (bills and payments %s)", utility, "kept" if keep_entered else "deleted")
    return {k: v for k, v in entry.options.items() if not k.startswith(f"{utility}_")}
