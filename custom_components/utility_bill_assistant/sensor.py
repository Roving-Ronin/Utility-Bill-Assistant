"""Sensors: the bill three ways and what solar and the battery saved (today, this month, since counting began), and
how far each installation has paid for itself."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    UTILITIES,
    UTILITY_ELECTRICITY,
)
from .entity import UbaSensor, device_identifier, main_device_info
from . import bill_view
from .plan_sensors import in_use_title, plan_sensors
from .utility_sensors import utility_sensors
from .invoices import check, next_payment, unpaid, utility_of
from .engine.savings import Day
from .runtime import Runtime

#: key: (name, icon, how to read it from a Day)
FIGURES: dict[str, tuple[str, str, str]] = {
    "bill_actual": ("Bill", "mdi:receipt-text", "bill_actual"),
    "bill_without_battery": ("Bill Without Battery", "mdi:receipt-text-outline", "bill_no_battery"),
    "bill_without_solar_battery": ("Bill Without Solar or Battery", "mdi:receipt-text-outline", "bill_no_solar"),
    "saving_solar": ("Savings Solar", "mdi:solar-power", "saving_solar"),
    "saving_battery": ("Savings Battery", "mdi:home-battery", "saving_battery"),
    "saving_total": ("Savings Total", "mdi:piggy-bank", "saving_total"),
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
PAYBACKS = {"solar": "Payback Solar", "battery": "Payback Battery", "total": "Payback Solar and Battery"}
#: Each figure's device (`entity.GROUPS`; None = the utility's main device)
FIGURE_GROUPS = {"bill_actual": "bill", "bill_without_battery": "bill", "bill_without_solar_battery": "bill",
                 "saving_solar": "savings", "saving_battery": "savings", "saving_total": "savings", "export_earned": None}
#: Entity IDs that differ from the unique ID's key (maintainer 2026-12-20: sensor.uba_electricity_bill_today); older
#: installs' entities are moved (`_move_entity_ids`), so history follows
OBJECT_IDS = {"bill_actual": "bill"}
#: Whole entity IDs for one period (maintainer 2026-12-20: This Bill's is sensor.uba_electricity_bill, not _bill_bill)
OBJECT_ID_PERIODS = {("bill_actual", "bill"): "bill"}


def object_id(key: str, period: str) -> str | None:
    """A figure's entity ID less `sensor.uba_electricity_`, when it differs from the unique ID's key."""
    if (key, period) in OBJECT_ID_PERIODS:
        return OBJECT_ID_PERIODS[key, period]
    return f"{OBJECT_IDS[key]}_{period}" if key in OBJECT_IDS else None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime: Runtime = entry.runtime_data
    entities: list[SensorEntity] = [
        FigureSensor(runtime, key, period) for key in FIGURES for period in PERIODS
    ]
    entities += [PaybackSensor(runtime, which) for which in PAYBACKS]
    entities += [EstimateSensor(runtime), YearForecastSensor(runtime), EfficiencySensor(runtime)]
    entities.append(SaveMoneySensor(runtime))
    _move_next_instalment(hass, entry)
    _move_entity_ids(hass, entry)
    _remove_retired(hass, entry)
    for utility in utilities_shown(hass, runtime):
        entities += [LastInvoiceSensor(runtime, utility), NextPaymentSensor(runtime, utility)]
    entities += [InvestmentSensor(runtime, inv) for inv in runtime.settings.investments]
    entities += utility_sensors(runtime)
    entities += plan_sensors(runtime)
    _remove_unshown(hass, entry, entities)
    async_add_entities(entities)


def utilities_shown(hass: HomeAssistant, runtime: Runtime) -> list[str]:
    """Electricity, and gas and water when they're set up here or a bill or payment was entered for them: each is a
    device with its last bill entered and next payment (and, set up, what's counted)."""
    entered = {utility_of(i) for i in [*runtime.invoices, *runtime.payments]} - runtime.removed
    configured = {u for u, t in (("gas", runtime.gas), ("water", runtime.water)) if t.configured}
    return [u for u in UTILITIES if u == UTILITY_ELECTRICITY or u in entered or u in configured]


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


def _move_entity_ids(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Entity IDs shortened after v0.1.0b11 (`OBJECT_IDS`): move each one still on its old default ID (one renamed by
    hand stays). The unique ID doesn't change, and the recorder carries history and statistics to the new ID."""
    registry = er.async_get(hass)
    prefix = f"sensor.uba_{UTILITY_ELECTRICITY}_"
    for key, short in OBJECT_IDS.items():
        for period in PERIODS:
            new_id = prefix + object_id(key, period)
            # every default it has had: the key's, then v0.1.0b12's
            old_ids = {prefix + f"{key}_{period}", prefix + f"{short}_{period}"} - {new_id}
            current = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{UTILITY_ELECTRICITY}_{key}_{period}")
            if current in old_ids and not registry.async_get(new_id):
                registry.async_update_entity(current, new_entity_id=new_id)


#: Sensors this version no longer makes (left, they'd show as unavailable for good)
RETIRED = ("best_time",)  # removed after v0.1.0b9: scheduling loads is EMHASS's, HAEO's, Energy Manager's


def _remove_retired(hass: HomeAssistant, entry: ConfigEntry) -> None:
    registry = er.async_get(hass)
    for key in RETIRED:
        if entity_id := registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{UTILITY_ELECTRICITY}_{key}"):
            registry.async_remove(entity_id)


def _remove_unshown(hass: HomeAssistant, entry: ConfigEntry, entities: list[SensorEntity]) -> None:
    """Drop a gas or water device's sensors once it isn't shown (left, they'd show as unavailable for good), and any
    device with nothing left on it: a utility not shown (its Meter Reading goes with it), a group that has no sensors
    (Plans with no plan entries). Each shown utility's main device is made first, so its groups can link to it."""
    made = {e.unique_id for e in entities}
    registry = er.async_get(hass)
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if item.domain == "sensor" and item.unique_id not in made and (any(
            item.unique_id.startswith(f"{entry.entry_id}_{u}_") for u in UTILITIES if u != UTILITY_ELECTRICITY
        ) or item.unique_id.startswith(f"{entry.entry_id}_{UTILITY_ELECTRICITY}_plan_")):  # a plan entry gone
            registry.async_remove(item.entity_id)
    devices = dr.async_get(hass)
    runtime = entry.runtime_data
    shown = utilities_shown(hass, runtime)
    for utility in shown:
        devices.async_get_or_create(config_entry_id=entry.entry_id, **main_device_info(runtime, utility))
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if not any(device_identifier(entry.entry_id, u) in device.identifiers for u in shown):
            devices.async_remove_device(device.id)  # its groups go with it
    groups = {device_identifier(entry.entry_id, e.utility, e.group) for e in entities
              if isinstance(e, UbaSensor) and e.group}
    for child in dr.async_child_entries_for_config_entry(devices, entry.entry_id):
        if not child.identifiers & groups:
            devices.async_remove_device(child.id)


class FigureSensor(UbaSensor):
    """One of the bills or savings over a period."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    #: The This bill page's figures (bill_view): shown, not kept in the recorder's history
    _unrecorded_attributes = frozenset({
        "rows", "lines", "days", "bills", "bills_per_day", "days_left", "days_priced", "days_in_period",
        "period_start", "next_period_start", "projected_bill",
    })

    def __init__(self, runtime: Runtime, key: str, period: str) -> None:
        super().__init__(runtime, f"{key}_{period}", group=FIGURE_GROUPS[key],
                         object_id=object_id(key, period))
        name, icon, self._read = FIGURES[key]
        self.key = key
        self.period = period
        # On the Electricity Bill device the Bill itself is just its period ("Today"; maintainer 2026-12-20)
        self._attr_name = (f"Electricity Bill {PERIODS[period]}" if key == "bill_actual"
                           else f"Electricity {name} - {PERIODS[period]}")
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
        if self.period == "bill":
            attrs |= bill_view.this_bill(self.runtime)
        elif self.period == "last_bill":
            attrs |= bill_view.last_bill(self.runtime)
        return attrs


class PaybackSensor(UbaSensor):
    """How much of an installation's cost its savings have covered."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:cash-check"

    def __init__(self, runtime: Runtime, which: str) -> None:
        super().__init__(runtime, f"payback_{which}", group="savings")
        self.which = which
        self._attr_name = f"Electricity Savings {PAYBACKS[which]}"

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


def _dollars(amount: float) -> str:
    """An amount in a tip's words: $0.68 (Australian dollars: the sensors' unit stays the currency code)."""
    return f"-${-amount:,.2f}" if amount < 0 else f"${amount:,.2f}"


class SaveMoneySensor(UbaSensor):
    """Ways to pay less, each with what it's worth, from what's been counted. The state is how many there are."""

    _attr_icon = "mdi:lightbulb-on"

    def __init__(self, runtime: Runtime) -> None:
        super().__init__(runtime, "save_money")
        self._attr_name = "Electricity Ways to Save"

    def _tips(self) -> list[dict[str, Any]]:
        tips: list[dict[str, Any]] = []
        # A cheaper plan: the plans you've added in Utility Tariff Assistant, priced here on your own usage
        rows = self.runtime.comparison.ranking(dt_util.now().date())
        current = in_use_title(self.runtime)
        mine = next((r for r in rows if r["title"] == current), None)
        if rows and mine and (saving := mine["this_bill"] - rows[0]["this_bill"]) > 1:
            tips.append({"tip": f"{rows[0]['title']} would have cost {_dollars(saving)} less this bill so far.",
                         "worth": round(saving, 2), "per": "this bill"})
        today = dt_util.now().date()
        recent = self.runtime.ledger.total(start=today - timedelta(days=30), end=today - timedelta(days=1))
        # A battery losing money: charged dear, used cheap
        if recent.charge > 1 and recent.saving_battery < -0.5:
            tips.append({"tip": "Your battery cost more than it saved over the last 30 days: it charged when power "
                         "was dearer than when it gave it back. Check its charging schedule.",
                         "worth": round(-recent.saving_battery, 2), "per": "30 days"})
        # Always-on use, valued at what a kWh was worth over the last 30 days: one less bought, or one more exported,
        # whichever paid more (maintainer 2026-12-20: export can beat a cheap import price). The bill over all use is
        # no measure: solar and a battery make it tiny, or a credit.
        always_on = self.runtime.ledger.always_on(today - timedelta(days=1))
        bought = (recent.cost_actual + recent.export_earned) / recent.grid_in if recent.grid_in > 1 else 0.0
        sold = recent.export_earned / recent.grid_out if recent.grid_out > 1 else 0.0
        rate = max(bought, sold)
        if always_on is not None and always_on > 0.2 and rate > 0:
            tips.append({"tip": f"Your home never uses less than {always_on * 1000:.0f} W, day or night. Each 100 W "
                         f"less is worth about {_dollars(0.1 * 24 * 30 * rate)} a month.",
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
    _attr_icon = "mdi:calendar"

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
        super().__init__(runtime, f"investment_{investment['id']}", group="savings")
        from homeassistant.util import slugify  # noqa: PLC0415

        self.investment = investment
        self.entity_id = f"sensor.uba_{slugify(investment['name'])}_payback"
        self._attr_name = f"Electricity Savings Payback {investment['name']}"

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
