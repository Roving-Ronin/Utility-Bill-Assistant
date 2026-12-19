"""Gas and water sensors, from what's counted here (`utilities.py`): prices, usage, and the bill (today, this bill,
since counting began). Unique IDs `{entry_id}_{utility}_{key}`, entity IDs `sensor.uba_{utility}_{key}`, on each
utility's device (with its last bill entered and next payment)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfEnergy, UnitOfVolume
from homeassistant.util import dt as dt_util
from utility_tariff_engine import gas

from .const import UTILITY_GAS, UTILITY_WATER
from .entity import UbaSensor

PERIODS = {"today": "Today", "total": "This Bill", "lifetime": "Lifetime"}
#: key -> (name, icon); each comes three ways (PERIODS)
TOTALS = {
    UTILITY_GAS: {
        "import_cost": ("Usage Cost", "mdi:fire"),
        "supply_charge": ("Supply Charge", "mdi:transmission-tower"),
        "bill": ("Bill", "mdi:receipt-text"),
    },
    UTILITY_WATER: {
        "usage_cost": ("Usage Cost", "mdi:water"),
        "fixed_charges": ("Fixed Charges", "mdi:calendar-today"),
        "bill": ("Bill", "mdi:receipt-text"),
    },
}


def utility_sensors(runtime: Any) -> list[UbaSensor]:  # noqa: ANN401  (Runtime)
    """The sensors for each utility set up here."""
    out: list[UbaSensor] = []
    if runtime.gas.configured:
        out += [GasPrice(runtime, "mj"), GasPrice(runtime, "m3"), RateSensor(runtime, UTILITY_GAS),
                GasUsage(runtime, "mj")]
        if runtime.gas.counter.unit is None or gas.is_volume(runtime.gas.counter.unit):
            out.append(GasUsage(runtime, "m3"))
    if runtime.water.configured:
        out += [WaterPrice(runtime), RateSensor(runtime, UTILITY_WATER), WaterUsage(runtime)]
    for utility in (UTILITY_GAS, UTILITY_WATER):
        if (runtime.gas if utility == UTILITY_GAS else runtime.water).configured:
            out += [TotalSensor(runtime, utility, key, period) for key in TOTALS[utility] for period in PERIODS]
    return out


class _UtilitySensor(UbaSensor):
    def __init__(self, runtime: Any, key: str, utility: str) -> None:  # noqa: ANN401
        super().__init__(runtime, key, utility)
        self.tracker = runtime.gas if utility == UTILITY_GAS else runtime.water
        self.currency = runtime.hass.config.currency


class TotalSensor(_UtilitySensor):
    """A gas or water total over today, this bill or all time (monetary, state class total, reset each period)."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    def __init__(self, runtime: Any, utility: str, key: str, period: str) -> None:  # noqa: ANN401
        super().__init__(runtime, f"{key}_{period}", utility)
        self.key, self.period = key, period
        name, self._attr_icon = TOTALS[utility][key]
        self._attr_name = f"{utility.capitalize()} {name} - {PERIODS[period]}"
        self._attr_native_unit_of_measurement = self.currency

    @property
    def native_value(self) -> float | None:
        totals = self.tracker.totals()
        return round(totals[self.key][self.period], 4) if self.key in totals else None

    @property
    def last_reset(self) -> datetime | None:
        if self.period == "lifetime":
            return None
        today = self.tracker.today()
        start = today if self.period == "today" else self.tracker.counter.cycle.start_for(today)
        return dt_util.start_of_local_day(start)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if self.period != "total":
            return {}
        today = self.tracker.today()
        attrs: dict[str, Any] = {"bill_start": self.tracker.counter.cycle.start_for(today).isoformat(),
                                 "plan": self.tracker.plan_title}
        if self.utility == UTILITY_WATER and self.key == "fixed_charges":
            attrs["charges"] = self.tracker.fixed_detail()
        return attrs


class GasPrice(_UtilitySensor):
    """The price of the next MJ (the block this bill has reached), or of a m³ at today's heat value and correction."""

    _attr_suggested_display_precision = 4
    _attr_icon = "mdi:currency-usd"

    def __init__(self, runtime: Any, unit: str) -> None:  # noqa: ANN401
        super().__init__(runtime, f"import_price_{unit}", UTILITY_GAS)
        self.unit = unit
        label = "MJ" if unit == "mj" else "m³"
        self._attr_name = f"Gas Price ({label})"
        self._attr_native_unit_of_measurement = f"{self.currency}/{label}"

    @property
    def native_value(self) -> float | None:
        value = self.tracker.price_now()[0] if self.unit == "mj" else self.tracker.price_m3()
        return None if value is None else round(value, 6)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        hv, corr = self.tracker.counter.factors(self.tracker.today())
        return dict(self.tracker.price_now()[1]) | {"heating_value": hv, "correction": corr,
                                                     "plan": self.tracker.plan_title}


class WaterPrice(_UtilitySensor):
    """The price of the next kL: this bill's usage so far against the plan's steps (sewerage usage included)."""

    _attr_suggested_display_precision = 4
    _attr_icon = "mdi:currency-usd"

    def __init__(self, runtime: Any) -> None:  # noqa: ANN401
        super().__init__(runtime, "import_price", UTILITY_WATER)
        self._attr_name = "Water Price (kL)"
        self._attr_native_unit_of_measurement = f"{self.currency}/kL"

    @property
    def native_value(self) -> float | None:
        value = self.tracker.price_now()[0]
        return None if value is None else round(value, 6)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return dict(self.tracker.price_now()[1]) | {"plan": self.tracker.plan_title}


class RateSensor(_UtilitySensor):
    """Gas's daily supply charge, or water's fixed charges a day, on the plan in use."""

    _attr_suggested_display_precision = 4
    _attr_icon = "mdi:calendar-today"

    def __init__(self, runtime: Any, utility: str) -> None:  # noqa: ANN401
        gas_ = utility == UTILITY_GAS
        super().__init__(runtime, "supply_charge_rate" if gas_ else "fixed_charges_rate", utility)
        self._attr_name = f"{utility.capitalize()} {'Supply Charge' if gas_ else 'Fixed Charges'} Rate"
        self._attr_native_unit_of_measurement = f"{self.currency}/day"

    @property
    def native_value(self) -> float | None:
        value = self.tracker.supply_rate() if self.utility == UTILITY_GAS else self.tracker.fixed_rate()
        return None if value is None else round(value, 4)


class GasUsage(_UtilitySensor):
    """Gas used since counting began: MJ (each day at its heat value and correction; for the Energy dashboard) or the
    meter's m³. Only ever rises."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(self, runtime: Any, unit: str) -> None:  # noqa: ANN401
        super().__init__(runtime, f"usage_{unit}", UTILITY_GAS)
        self.unit = unit
        if unit == "mj":
            self._attr_name = "Gas Usage (MJ)"
            self._attr_device_class = SensorDeviceClass.ENERGY
            self._attr_native_unit_of_measurement = UnitOfEnergy.MEGA_JOULE
            self._attr_suggested_display_precision = 1
        else:
            self._attr_name = "Gas Usage (m³)"
            self._attr_device_class = SensorDeviceClass.GAS
            self._attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS
            self._attr_suggested_display_precision = 3

    @property
    def native_value(self) -> float:
        return round(self.tracker.counter.lifetime[self.unit], 3)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        used = self.tracker.counter.usage(self.unit, self.tracker.today()) or {}
        return {"counter_start_date": self.tracker.started,
                **{f"{period}_{self.unit}": round(value, 3) for period, value in used.items()}}


class WaterUsage(_UtilitySensor):
    """Water used since counting began (m³ = kL; for the Energy dashboard). Only ever rises."""

    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_device_class = SensorDeviceClass.WATER
    _attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS
    _attr_suggested_display_precision = 3

    def __init__(self, runtime: Any) -> None:  # noqa: ANN401
        super().__init__(runtime, "usage", UTILITY_WATER)
        self._attr_name = "Water Usage"

    @property
    def native_value(self) -> float:
        return round(self.tracker.counter.lifetime_kl, 4)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        counter, today = self.tracker.counter, self.tracker.today()
        return {"counter_start_date": self.tracker.started,
                "today_kl": round(counter.kl_between(today, today), 4),
                "this_bill_kl": round(counter.kl_between(counter.cycle.start_for(today), today), 4)}
