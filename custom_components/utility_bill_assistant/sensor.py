"""Sensors: the bill three ways and what solar and the battery saved (today, this month, since counting began), and
how far each installation has paid for itself."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from .const import (
    CONF_LOAD_KWH,
    CONF_WINDOW_HOURS,
    DEFAULT_LOAD_KWH,
    DEFAULT_WINDOW_HOURS,
    DOMAIN,
    NAME,
    UTILITIES,
    UTILITY_ELECTRICITY,
)
from .engine.windows import cheapest, now_window
from .invoices import check, next_payment, unpaid, utility_of
from .sources import forecast_points, uta_device, uta_entity, uta_has
from .engine.savings import Day
from .runtime import Runtime

#: key: (name, icon, how to read it from a Day)
FIGURES: dict[str, tuple[str, str, str]] = {
    "bill_actual": ("Bill", "mdi:receipt-text", "bill_actual"),
    "bill_without_battery": ("Bill Without Battery", "mdi:receipt-text-outline", "bill_no_battery"),
    "bill_without_solar_battery": ("Bill Without Solar or Battery", "mdi:receipt-text-outline", "bill_no_solar"),
    "saving_solar": ("Solar Saving", "mdi:solar-power", "saving_solar"),
    "saving_battery": ("Battery Saving", "mdi:home-battery", "saving_battery"),
    "saving_total": ("Total Saving", "mdi:piggy-bank", "saving_total"),
    "export_earned": ("Feed-in Earned", "mdi:transmission-tower-import", "export_earned"),
}
PERIODS = {
    "today": "Today",
    "bill": "This Bill",
    "last_bill": "Last Bill",
    "month": "This Month",
    "year": "This Year",
    "lifetime": "Lifetime",
}
PAYBACKS = {"solar": "Solar Payback", "battery": "Battery Payback", "total": "Solar and Battery Payback"}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime: Runtime = entry.runtime_data
    entities: list[SensorEntity] = [
        FigureSensor(runtime, key, period) for key in FIGURES for period in PERIODS
    ]
    entities += [PaybackSensor(runtime, which) for which in PAYBACKS]
    entities += [EstimateSensor(runtime), YearForecastSensor(runtime), EfficiencySensor(runtime)]
    best = BestTimeSensor(runtime)
    entities += [best, SaveMoneySensor(runtime, best)]
    _move_next_instalment(hass, entry)
    for utility in utilities_shown(hass, runtime):
        entities += [LastInvoiceSensor(runtime, utility), NextPaymentSensor(runtime, utility)]
    entities += [InvestmentSensor(runtime, inv) for inv in runtime.settings.investments]
    _remove_unshown(hass, entry, {e.unique_id for e in entities})
    async_add_entities(entities)


def utilities_shown(hass: HomeAssistant, runtime: Runtime) -> list[str]:
    """Electricity, and gas and water when Utility Tariff Assistant prices them or a bill or payment was entered for
    them: each is a device with its last bill entered and next payment."""
    entered = {utility_of(i) for i in [*runtime.invoices, *runtime.payments]}
    return [u for u in UTILITIES if u == UTILITY_ELECTRICITY or u in entered or uta_has(hass, u)]


def _move_next_instalment(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Next Instalment became Next Payment (v0.1.0b7): move its registry entry, keeping a renamed entity ID."""
    registry = er.async_get(hass)
    old = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{UTILITY_ELECTRICITY}_next_instalment")
    if not old:
        return
    changes: dict[str, Any] = {"new_unique_id": f"{entry.entry_id}_{UTILITY_ELECTRICITY}_next_payment"}
    if old == f"sensor.uba_{UTILITY_ELECTRICITY}_next_instalment":
        changes["new_entity_id"] = f"sensor.uba_{UTILITY_ELECTRICITY}_next_payment"
    registry.async_update_entity(old, **changes)


def _remove_unshown(hass: HomeAssistant, entry: ConfigEntry, made: set[str | None]) -> None:
    """Drop a gas or water device's sensors once it isn't shown (left, they'd show as unavailable for good)."""
    registry = er.async_get(hass)
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if item.domain == "sensor" and item.unique_id not in made and any(
            item.unique_id.startswith(f"{entry.entry_id}_{u}_") for u in UTILITIES if u != UTILITY_ELECTRICITY
        ):
            registry.async_remove(item.entity_id)


class UbaSensor(SensorEntity):
    """A utility's figure (electricity unless said), updated whenever the count moves on. Each utility is a device,
    linked to Utility Tariff Assistant's device for it (its Electricity, Gas or Water Tariff) when there is one."""

    _attr_should_poll = False
    _attr_has_entity_name = False

    def __init__(self, runtime: Runtime, key: str, utility: str = UTILITY_ELECTRICITY) -> None:
        self.runtime = runtime
        self.utility = utility
        entry = runtime.entry
        self._attr_unique_id = f"{entry.entry_id}_{utility}_{key}"
        self.entity_id = f"sensor.uba_{utility}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{utility}")},
            name=f"{NAME} - {utility.capitalize()}",
            manufacturer="Roving-Ronin",
            entry_type=DeviceEntryType.SERVICE,
        )
        if via := uta_device(runtime.hass, utility):
            self._attr_device_info["via_device"] = via

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.runtime.async_add_listener(self.async_write_ha_state))


class FigureSensor(UbaSensor):
    """One of the bills or savings over a period."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    def __init__(self, runtime: Runtime, key: str, period: str) -> None:
        super().__init__(runtime, f"{key}_{period}")
        name, icon, self._read = FIGURES[key]
        self.key = key
        self.period = period
        self._attr_name = f"Electricity {name} - {PERIODS[period]}"
        self._attr_icon = icon
        self._attr_native_unit_of_measurement = runtime.hass.config.currency

    def _start(self) -> date | None:
        return self.runtime.period(self.period)[0]

    def _day(self) -> Day:
        return self.runtime.total(self.period)

    @property
    def native_value(self) -> float:
        return round(getattr(self._day(), self._read), 4)

    @property
    def last_reset(self) -> datetime | None:
        start = self._start()
        return dt_util.start_of_local_day(start) if start else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if self.key != "bill_actual":
            return {}
        d = self._day()
        start, end = self.runtime.period(self.period)
        attrs: dict[str, Any] = {
            "start": start.isoformat() if start else None,
            "end": end.isoformat(),
            "home_kwh": round(d.home, 3),
            "grid_import_kwh": round(d.grid_in, 3),
            "grid_export_kwh": round(d.grid_out, 3),
            "solar_kwh": round(d.solar, 3),
            "battery_charge_kwh": round(d.charge, 3),
            "battery_discharge_kwh": round(d.discharge, 3),
            "energy_cost": round(d.cost_actual, 4),
            "supply_charge": round(d.supply_actual, 4),
            "counting_from": self.runtime.started.isoformat() if self.runtime.started else None,
            "backfilling": self.runtime.backfilling,
        }
        if d.unpriced > 0.0005:
            attrs["unpriced_kwh"] = round(d.unpriced, 3)
        if d.mismatch > 0.0005:
            attrs["meter_mismatch_kwh"] = round(d.mismatch, 3)
        return attrs


class PaybackSensor(UbaSensor):
    """How much of an installation's cost its savings have covered."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:cash-check"

    def __init__(self, runtime: Runtime, which: str) -> None:
        super().__init__(runtime, f"payback_{which}")
        self.which = which
        self._attr_name = f"Electricity {PAYBACKS[which]}"

    @property
    def native_value(self) -> float | None:
        pct = self.runtime.paybacks()[self.which].percent
        return None if pct is None else round(pct, 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        pb = self.runtime.paybacks()[self.which]
        return {
            "cost": round(pb.cost, 2),
            "saved": round(pb.saved, 2),
            "remaining": round(pb.remaining, 2),
            "average_daily_saving": None if pb.per_day is None else round(pb.per_day, 2),
            "paid_off_date": pb.paid_on.isoformat() if pb.paid_on else None,
        }


class _Money(UbaSensor):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2

    def __init__(self, runtime: Runtime, key: str, name: str, icon: str, utility: str = UTILITY_ELECTRICITY) -> None:
        super().__init__(runtime, key, utility)
        self._attr_name = f"{utility.capitalize()} {name}"
        self._attr_icon = icon
        self._attr_native_unit_of_measurement = runtime.hass.config.currency


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


class EstimateSensor(_Money):
    """This bill when it ends, at the rate so far."""

    def __init__(self, runtime: Runtime) -> None:
        super().__init__(runtime, "bill_estimate", "Bill Estimate", "mdi:receipt-text-clock")

    @property
    def native_value(self) -> float | None:
        value = self.runtime.estimate()["estimate"]
        return None if value is None else round(value, 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        e = self.runtime.estimate()
        return {k: _iso(round(v, 2) if isinstance(v, float) else v) for k, v in e.items() if k != "estimate"}


class YearForecastSensor(_Money):
    """This calendar year: so far plus the rest at the last year's average a day."""

    def __init__(self, runtime: Runtime) -> None:
        super().__init__(runtime, "year_forecast", "Year Forecast", "mdi:calendar-clock")

    @property
    def native_value(self) -> float | None:
        value = self.runtime.year_forecast()["forecast"]
        return None if value is None else round(value, 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        f = self.runtime.year_forecast()
        return {k: round(v, 2) if isinstance(v, float) else v for k, v in f.items() if k != "forecast"}


class EfficiencySensor(UbaSensor):
    """What a kWh the home used really cost this bill (supply charge and feed-in included), where it came from, and
    what's always on."""

    _attr_suggested_display_precision = 3
    _attr_icon = "mdi:scale-balance"

    def __init__(self, runtime: Runtime) -> None:
        super().__init__(runtime, "average_rate")
        self._attr_name = "Electricity Average Cost per kWh"
        self._attr_native_unit_of_measurement = f"{runtime.hass.config.currency}/kWh"

    @property
    def native_value(self) -> float | None:
        d = self.runtime.total("bill")
        return round(d.bill_actual / d.home, 4) if d.home > 0.01 else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        d = self.runtime.total("bill")
        attrs: dict[str, Any] = {}
        if d.home > 0.01:
            from_grid = min(d.grid_in, d.home)
            from_battery = min(d.discharge, d.home - from_grid)
            attrs |= {
                "from_grid_percent": round(100 * from_grid / d.home, 1),
                "from_battery_percent": round(100 * from_battery / d.home, 1),
                "from_solar_percent": round(100 * (d.home - from_grid - from_battery) / d.home, 1),
                "home_kwh": round(d.home, 2),
            }
        always_on = self.runtime.ledger.always_on(dt_util.now().date() - timedelta(days=1))
        attrs["always_on_kw"] = None if always_on is None else round(always_on, 3)
        attrs["always_on_cost_a_year"] = (
            None if always_on is None or not attrs.get("home_kwh") else round(always_on * 24 * 365 * self.native_value, 0)
        )
        return attrs


class BestTimeSensor(UbaSensor):
    """The cheapest time to run a load in the price forecast, and what it saves against starting now."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-check"

    def __init__(self, runtime: Runtime) -> None:
        super().__init__(runtime, "best_time")
        self._attr_name = "Electricity Best Time"
        o = runtime.entry.options
        self.hours = float(o.get(CONF_WINDOW_HOURS) or DEFAULT_WINDOW_HOURS)
        self.load = float(o.get(CONF_LOAD_KWH) or DEFAULT_LOAD_KWH)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if price := self.runtime.settings.import_price:
            self.async_on_remove(
                async_track_state_change_event(self.hass, [price], lambda _e: self.async_write_ha_state())
            )

    def _figures(self) -> dict[str, Any] | None:
        entity = self.runtime.settings.import_price
        state = self.hass.states.get(entity) if entity and self.hass else None
        if state is None or not (points := forecast_points(state)):
            return None
        now = dt_util.utcnow()
        length = timedelta(hours=self.hours)
        window = cheapest(points, now, length)
        if window is None:
            return None
        now_price = now_window(points, now, length)
        out: dict[str, Any] = {
            "start": window.start,
            "end": window.end.isoformat(),
            "average_price": round(window.price, 4),
            "load_kwh": self.load,
            "hours": self.hours,
            "cost_then": round(window.price * self.load, 2),
        }
        if now_price is not None:
            out |= {"price_now": round(now_price, 4), "cost_now": round(now_price * self.load, 2),
                    "saving": round((now_price - window.price) * self.load, 2)}
        return out

    @property
    def native_value(self) -> datetime | None:
        f = self._figures()
        return f["start"] if f else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        f = self._figures()
        return {k: v for k, v in f.items() if k != "start"} if f else {}


class SaveMoneySensor(UbaSensor):
    """Ways to pay less, each with what it's worth, from what's been counted. The state is how many there are."""

    _attr_icon = "mdi:lightbulb-on"

    def __init__(self, runtime: Runtime, best: BestTimeSensor) -> None:
        super().__init__(runtime, "save_money")
        self._attr_name = "Electricity Ways to Save"
        self.best = best

    def _tips(self) -> list[dict[str, Any]]:
        tips: list[dict[str, Any]] = []
        money = self.hass.config.currency if self.hass else "AUD"
        # A cheaper plan (Utility Tariff Assistant ranks the plans you've added on your own usage)
        if (cheapest_id := uta_entity(self.hass, "cheapest_plan")) and (st := self.hass.states.get(cheapest_id)):
            saving = st.attributes.get("saving_this_bill")
            if isinstance(saving, int | float) and saving > 1:
                tips.append({"tip": f"{st.state} would have cost {saving:.2f} {money} less this bill so far.",
                             "worth": round(saving, 2), "per": "this bill"})
        today = dt_util.now().date()
        recent = self.runtime.ledger.total(start=today - timedelta(days=30), end=today - timedelta(days=1))
        # A battery losing money: charged dear, used cheap
        if recent.charge > 1 and recent.saving_battery < -0.5:
            tips.append({"tip": "Your battery cost more than it saved over the last 30 days: it charged when power "
                         "was dearer than when it gave it back. Check its charging schedule.",
                         "worth": round(-recent.saving_battery, 2), "per": "30 days"})
        # Always-on use
        always_on = self.runtime.ledger.always_on(today - timedelta(days=1))
        bill = self.runtime.total("bill")
        rate = bill.bill_actual / bill.home if bill.home > 1 else None
        if always_on is not None and always_on > 0.2 and rate:
            tips.append({"tip": f"Your home never uses less than {always_on * 1000:.0f} W, day or night. Each 100 W "
                         f"less is worth about {0.1 * 24 * 30 * rate:.2f} {money} a month.",
                         "worth": round(0.1 * 24 * 30 * rate, 2), "per": "month for each 100 W"})
        # Exporting cheaply what the home buys back dearer
        if recent.grid_out > 20 and recent.grid_in > 20 and recent.cost_actual > 0:
            fit = recent.export_earned / recent.grid_out
            bought = (recent.cost_actual + recent.export_earned) / recent.grid_in
            if bought - fit > 0.1:
                kwh = min(recent.grid_out, recent.grid_in)
                tips.append({"tip": f"You exported {recent.grid_out:.0f} kWh in the last 30 days at {fit * 100:.1f}c and "
                             f"bought {recent.grid_in:.0f} kWh at {bought * 100:.1f}c. Moving use into the sunny hours "
                             "(or a battery) is worth up to the difference.",
                             "worth": round(kwh * (bought - fit), 2), "per": "30 days"})
        # The best time today
        if (f := self.best._figures()) and (saving := f.get("saving")) and saving > 0.1:
            start = dt_util.as_local(f["start"]).strftime("%H:%M")
            tips.append({"tip": f"Run a {f['load_kwh']:g} kWh load at {start} rather than now: {saving:.2f} {money} less.",
                         "worth": saving, "per": "load"})
        return tips

    @property
    def native_value(self) -> int:
        return len(self._tips())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"tips": self._tips()}


class LastInvoiceSensor(_Money):
    """A utility's latest bill entered (the add_invoice action); electricity's beside what the meters recorded for its
    days."""

    def __init__(self, runtime: Runtime, utility: str = UTILITY_ELECTRICITY) -> None:
        super().__init__(runtime, "last_invoice", "Last Bill Entered", "mdi:file-document-check", utility)

    def _checked(self) -> list[dict[str, Any]]:
        mine = (i for i in self.runtime.invoices if utility_of(i) == self.utility)
        ordered = sorted(mine, key=lambda i: i["end"], reverse=True)
        return [check(self.runtime, i) for i in ordered]

    @property
    def native_value(self) -> float | None:
        checked = self._checked()
        return checked[0]["amount"] if checked else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        checked = self._checked()
        attrs = dict(checked[0]) if checked else {}
        attrs["invoices"] = checked[:24]
        return attrs


class NextPaymentSensor(UbaSensor):
    """A utility's next unpaid payment (the add_payment action): its due date, with the amount and kind."""

    _attr_device_class = SensorDeviceClass.DATE
    _attr_icon = "mdi:calendar-cash"

    def __init__(self, runtime: Runtime, utility: str = UTILITY_ELECTRICITY) -> None:
        super().__init__(runtime, "next_payment", utility)
        self._attr_name = f"{utility.capitalize()} Next Payment"

    @property
    def native_value(self) -> date | None:
        item = next_payment(self.runtime, self.utility)
        return date.fromisoformat(item["due"]) if item else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        item = next_payment(self.runtime, self.utility)
        return {**({k: v for k, v in item.items() if k != "reminded"} if item else {}),
                "unpaid": unpaid(self.runtime, self.utility)[:12]}


class InvestmentSensor(UbaSensor):
    """An investment that replaces something (an EV for petrol, a heat pump for gas): how far it's paid for itself."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:cash-check"

    def __init__(self, runtime: Runtime, investment: dict[str, Any]) -> None:
        super().__init__(runtime, f"investment_{investment['id']}")
        from homeassistant.util import slugify  # noqa: PLC0415

        self.investment = investment
        self.entity_id = f"sensor.uba_{slugify(investment['name'])}_payback"
        self._attr_name = f"{investment['name']} Payback"

    @property
    def native_value(self) -> float | None:
        pct = self.runtime.investment_paybacks()[self.investment["id"]].percent
        return None if pct is None else round(pct, 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        pb = self.runtime.investment_paybacks()[self.investment["id"]]
        kwh, saving = self.runtime.ledger.total().extras.get(self.investment["id"], [0.0, 0.0])
        return {
            "cost": round(pb.cost, 2),
            "saved": round(pb.saved, 2),
            "remaining": round(pb.remaining, 2),
            "average_daily_saving": None if pb.per_day is None else round(pb.per_day, 2),
            "paid_off_date": pb.paid_on.isoformat() if pb.paid_on else None,
            "kwh": round(kwh, 2),
            "replaced_per_kwh": self.investment.get("replaced_per_kwh"),
        }
