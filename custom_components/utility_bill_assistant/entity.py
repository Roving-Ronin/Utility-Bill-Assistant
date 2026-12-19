"""The base of every Utility Bill Assistant sensor: a utility's device, updated whenever the count moves on."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN, NAME, UTILITY_ELECTRICITY
from .sources import uta_device


class UbaSensor(SensorEntity):
    """A utility's figure (electricity unless said), updated whenever the count moves on. Each utility is a device,
    linked to Utility Tariff Assistant's device for it (its Electricity, Gas or Water Tariff) when there is one."""

    _attr_should_poll = False
    _attr_has_entity_name = False

    def __init__(self, runtime,  # noqa: ANN001  (Runtime)
                 key: str, utility: str = UTILITY_ELECTRICITY) -> None:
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
