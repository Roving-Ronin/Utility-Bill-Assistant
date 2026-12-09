"""Sensors: the bill three ways and what solar and the battery saved (today, this month, since counting began), and
how far each installation has paid for itself."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, NAME, UTILITY_ELECTRICITY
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
PERIODS = {"today": "Today", "month": "This Month", "lifetime": "Lifetime"}
PAYBACKS = {"solar": "Solar Payback", "battery": "Battery Payback", "total": "Solar and Battery Payback"}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime: Runtime = entry.runtime_data
    entities: list[SensorEntity] = [
        FigureSensor(runtime, key, period) for key in FIGURES for period in PERIODS
    ]
    entities += [PaybackSensor(runtime, which) for which in PAYBACKS]
    async_add_entities(entities)


class UbaSensor(SensorEntity):
    """An electricity figure, updated whenever the count moves on."""

    _attr_should_poll = False
    _attr_has_entity_name = False

    def __init__(self, runtime: Runtime, key: str) -> None:
        self.runtime = runtime
        entry = runtime.entry
        self._attr_unique_id = f"{entry.entry_id}_{UTILITY_ELECTRICITY}_{key}"
        self.entity_id = f"sensor.uba_{UTILITY_ELECTRICITY}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{UTILITY_ELECTRICITY}")},
            name=f"{NAME} - Electricity",
            manufacturer="Roving-Ronin",
            entry_type=DeviceEntryType.SERVICE,
        )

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
        today = dt_util.now().date()
        if self.period == "today":
            return today
        if self.period == "month":
            return today.replace(day=1)
        return self.runtime.started

    def _day(self) -> Day:
        return self.runtime.ledger.total(start=self._start())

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
        attrs: dict[str, Any] = {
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
