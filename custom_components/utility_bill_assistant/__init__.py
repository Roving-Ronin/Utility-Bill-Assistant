"""Utility Bill Assistant: what your bill would be without solar and a battery, what they saved, and their payback.

Electricity first; bills are kept per utility so gas and water can follow once Utility Tariff Assistant has their
plans.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, SERVICE_RECALCULATE, UTILITY_GAS, UTILITY_WATER
from . import invoices
from .runtime import Runtime
from .strategy import async_register_strategy, async_remove_resource
from .utilities import async_remove_utility

PLATFORMS = [Platform.NUMBER, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type UbaConfigEntry = ConfigEntry[Runtime]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""

    async def recalculate(call: ServiceCall) -> None:
        for entry in hass.config_entries.async_loaded_entries(DOMAIN):
            entry.async_create_background_task(hass, entry.runtime_data.async_rebuild(), f"{DOMAIN} recalculate")

    hass.services.async_register(DOMAIN, SERVICE_RECALCULATE, recalculate)
    invoices.async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: UbaConfigEntry) -> bool:
    """Set up from a config entry: start counting, then the sensors."""
    runtime = Runtime(hass, entry)
    entry.runtime_data = runtime
    await runtime.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    entry.async_on_unload(invoices.async_track_reminders(hass, runtime))
    await async_register_strategy(hass)
    return True


async def _async_reload(hass: HomeAssistant, entry: UbaConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: UbaConfigEntry) -> bool:
    """Unload a config entry, saving where counting got to."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_config_entry_device(hass: HomeAssistant, entry: UbaConfigEntry,
                                           device: dr.DeviceEntry) -> bool:
    """The device page's Delete: the Gas or Water device only (Electricity is the integration itself). Home Assistant's
    dialog can't ask, so its bills and payments are kept (Configure > Remove gas or water can delete them)."""
    utility = next((u for u in (UTILITY_GAS, UTILITY_WATER) if (DOMAIN, f"{entry.entry_id}_{u}") in device.identifiers),
                   None)
    if utility is None:
        return False
    options = await async_remove_utility(hass, entry, utility, keep_entered=True)
    hass.config_entries.async_update_entry(entry, options=options)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: UbaConfigEntry) -> None:
    """Removing the integration takes the dashboard script out of the Lovelace resources."""
    await async_remove_resource(hass)
