"""Where the sensors come from: Home Assistant's Energy dashboard and Energy Tariff Assistant.

Energy Tariff Assistant is read only through its entities (found by unique ID, so renamed entities still match); no
code of it is used here (it is GPL-3.0, this integration MIT).
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import CONF_CHARGE, CONF_DISCHARGE, CONF_GRID_IN, CONF_GRID_OUT, CONF_SOLAR, ETA_DOMAIN

_LOGGER = logging.getLogger(__name__)

# Energy Tariff Assistant's unique IDs (its CLAUDE.md lists them; renaming one there breaks users' dashboards, so
# they stay put).
ETA_ACTIVE = "active_tariff"


def _sensor_ids(values: list[Any]) -> list[str]:
    """Entity statistics only (an external statistic, `domain:name`, has no entity to pick)."""
    out: list[str] = []
    for value in values:
        if isinstance(value, str) and value.startswith("sensor.") and value not in out:
            out.append(value)
    return out


async def async_energy_suggestions(hass: HomeAssistant) -> dict[str, list[str]]:
    """The Energy dashboard's grid, solar and battery sensors, by our keys. Empty when it isn't set up."""
    found: dict[str, list[Any]] = {k: [] for k in (CONF_GRID_IN, CONF_GRID_OUT, CONF_SOLAR, CONF_CHARGE, CONF_DISCHARGE)}
    try:
        from homeassistant.components.energy.data import async_get_manager  # noqa: PLC0415

        manager = await async_get_manager(hass)
        sources = (manager.data or {}).get("energy_sources", [])
    except Exception:  # noqa: BLE001 - no Energy dashboard is not an error
        _LOGGER.debug("No Energy dashboard preferences to suggest sensors from", exc_info=True)
        return {k: [] for k in found}
    for source in sources:
        kind = source.get("type")
        if kind == "grid":
            # Older layout: lists of flows; newer: one meter per grid source
            found[CONF_GRID_IN] += [f.get("stat_energy_from") for f in source.get("flow_from", [])]
            found[CONF_GRID_OUT] += [f.get("stat_energy_to") for f in source.get("flow_to", [])]
            found[CONF_GRID_IN].append(source.get("stat_energy_from"))
            found[CONF_GRID_OUT].append(source.get("stat_energy_to"))
        elif kind == "solar":
            found[CONF_SOLAR].append(source.get("stat_energy_from"))
        elif kind == "battery":
            found[CONF_DISCHARGE].append(source.get("stat_energy_from"))
            found[CONF_CHARGE].append(source.get("stat_energy_to"))
    return {k: _sensor_ids(v) for k, v in found.items()}


def _by_unique_id(hass: HomeAssistant, unique_id: str) -> str | None:
    return er.async_get(hass).async_get_entity_id("sensor", ETA_DOMAIN, unique_id)


def eta_active_prices(hass: HomeAssistant) -> dict[str, str | None]:
    """Energy Tariff Assistant's Active Tariff: the grid prices (following the plan in use) and its running supply
    charge total. None for any it doesn't have (not installed, or no plan yet)."""
    return {
        "import_price": _by_unique_id(hass, f"{ETA_ACTIVE}_import_price"),
        "export_price": _by_unique_id(hass, f"{ETA_ACTIVE}_export_price"),
        "supply": _by_unique_id(hass, f"{ETA_ACTIVE}_supply_charge_lifetime"),
    }


def eta_plans(hass: HomeAssistant) -> dict[str, str]:
    """Energy Tariff Assistant's plan entries: entry id → title."""
    return {
        entry.entry_id: entry.title
        for entry in hass.config_entries.async_entries(ETA_DOMAIN)
        if entry.data.get("kind") == "plan"
    }


def eta_plan_sensors(hass: HomeAssistant, entry_id: str) -> dict[str, str | None]:
    """One plan entry's import price and daily supply charge sensors."""
    return {
        "import_price": _by_unique_id(hass, f"{entry_id}_import_price"),
        "supply": _by_unique_id(hass, f"{entry_id}_supply_charge"),
    }
