"""The base of every Utility Bill Assistant sensor: a utility's device, updated whenever the count moves on."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import ChildDeviceInfo, DeviceEntryType, DeviceInfo

from .const import DOMAIN, UTILITY_ELECTRICITY
from .sources import uta_device

#: A utility's sensors are grouped: its main device, and these child devices of it (Home Assistant 2026.9+;
#: maintainer 2026-12-20: too many sensors on one device page). Only the device moves: entity IDs, unique IDs and
#: history never follow a group.
GROUPS = {"bill": "Bill", "savings": "Savings", "plans": "Plans"}


def device_name(utility: str, group: str | None = None) -> str:
    """Electricity, Electricity Bill, Electricity Savings...: each entity's name is what follows its device's name
    (`has_entity_name`), so Home Assistant shows the two together as the full name ("Electricity Bill Today")."""
    return utility.capitalize() + (f" {GROUPS[group]}" if group else "")


def own_name(full: str, device: str) -> str:
    """The part of a full name after its device's name ("Without Battery - Today" of "Electricity Bill Without Battery - Today" on Electricity Bill):
    every full name starts with its device's (a test checks)."""
    if not full.startswith(f"{device} "):
        raise ValueError(f"{full!r} doesn't start with its device's name {device!r}")
    return full[len(device) + 1:]


def device_identifier(entry_id: str, utility: str, group: str | None = None) -> tuple[str, str]:
    """A utility's main device (group None), or one of its groups."""
    return (DOMAIN, f"{entry_id}_{utility}" if group is None else f"{entry_id}_{utility}_{group}")


def main_device_info(runtime: Any, utility: str) -> DeviceInfo:  # noqa: ANN401  (Runtime)
    """A utility's main device, linked to Utility Tariff Assistant's device for it when there is one."""
    info = DeviceInfo(
        identifiers={device_identifier(runtime.entry.entry_id, utility)},
        name=device_name(utility),
        manufacturer="Roving-Ronin",
        entry_type=DeviceEntryType.SERVICE,
    )
    if via := uta_device(runtime.hass, utility):
        info["via_device_id"] = via
    return info


def device_info(runtime: Any, utility: str, group: str | None = None) -> DeviceInfo | ChildDeviceInfo | None:  # noqa: ANN401
    """The device an entity sits on: the main one, or a group (a child of the main one, which sensor setup makes
    first: `sensor.ensure_devices`)."""
    if group is None:
        return main_device_info(runtime, utility)
    entry_id = runtime.entry.entry_id
    parent = dr.async_get(runtime.hass).async_get_device_by_identifier(device_identifier(entry_id, utility), entry_id)
    if parent is None:  # not made yet: the entity goes on without a device rather than failing
        return None
    return ChildDeviceInfo(identifiers={device_identifier(entry_id, utility, group)},
                           name=device_name(utility, group), parent_device_id=parent.id)


class UbaSensor(SensorEntity):
    """A utility's figure (electricity unless said), updated whenever the count moves on. Each utility is a device
    with its groups (`GROUPS`), linked to Utility Tariff Assistant's device for it (its Electricity, Gas or Water
    Tariff) when there is one."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, runtime,  # noqa: ANN001  (Runtime)
                 key: str, utility: str = UTILITY_ELECTRICITY, group: str | None = None,
                 object_id: str | None = None) -> None:
        """`key` makes the unique ID (never changes); `object_id` the entity ID when it differs from the key."""
        self.runtime = runtime
        self.utility = utility
        self.group = group
        entry = runtime.entry
        self._attr_unique_id = f"{entry.entry_id}_{utility}_{key}"
        self.entity_id = f"sensor.uba_{utility}_{object_id or key}"

    @property
    def full_name(self) -> str:
        """The name as Home Assistant shows it: device name + entity name. Subclasses set `_attr_name` to this."""
        return self._attr_name

    @property
    def name(self) -> str:
        return own_name(self.full_name, device_name(self.utility, self.group))

    @property
    def device_info(self) -> DeviceInfo | ChildDeviceInfo | None:
        """Read when the entity is added, after sensor setup has made the main devices."""
        return device_info(self.runtime, self.utility, self.group)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.runtime.async_add_listener(self.async_write_ha_state))
