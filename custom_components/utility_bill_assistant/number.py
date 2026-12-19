"""The gas and water Meter Reading: what the meter should read now; typing in what the dial reads records a reading
(no meter sensor) or lines a meter sensor's figure up with the dial (usage unchanged)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, NAME, UTILITY_GAS, UTILITY_WATER
from .sources import uta_device


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    async_add_entities(
        MeterReading(runtime, utility) for utility, tracker in ((UTILITY_GAS, runtime.gas), (UTILITY_WATER, runtime.water))
        if tracker.configured
    )


class MeterReading(NumberEntity):
    """A gas (m³) or water (kL) meter's reading."""

    _attr_should_poll = False
    _attr_has_entity_name = False
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 0
    _attr_native_max_value = 99_999_999
    _attr_native_step = 0.001
    _attr_icon = "mdi:counter"

    def __init__(self, runtime: Any, utility: str) -> None:  # noqa: ANN401  (Runtime)
        self.runtime, self.utility = runtime, utility
        self.tracker = runtime.gas if utility == UTILITY_GAS else runtime.water
        entry = runtime.entry
        self._attr_unique_id = f"{entry.entry_id}_{utility}_meter_reading"
        self.entity_id = f"number.uba_{utility}_meter_reading"
        self._attr_name = f"{utility.capitalize()} Meter Reading"
        # kL has no device class (Home Assistant's water class has no kL); m³ is gas's
        self._attr_native_unit_of_measurement = UnitOfVolume.CUBIC_METERS if utility == UTILITY_GAS else "kL"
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

    @property
    def native_value(self) -> float | None:
        value = self.tracker.meter_now()
        return None if value is None else round(value, 3)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self.tracker.counter
        return {"read_date": c.read_date.isoformat() if c.read_date else None, "meter_sensor": self.tracker.sensor,
                "offset": round(c.meter_offset, 3), "calibrations": c.calibrations}

    async def async_set_native_value(self, value: float) -> None:
        try:
            self.tracker.set_meter(value, self.tracker.today())
        except ValueError as err:
            raise ServiceValidationError(f"The reading can't be recorded: {err}") from err
