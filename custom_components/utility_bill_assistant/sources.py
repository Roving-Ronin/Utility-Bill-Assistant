"""Where the sensors come from: Home Assistant's Energy dashboard and Utility Tariff Assistant.

Utility Tariff Assistant is read only through its entities (found by unique ID, so renamed entities still match), its
config entries' options (its plan entries' pinned plans, Active Tariff's settings) and, once, its gas and water stores;
no code of it is used here (it is GPL-3.0, this integration MIT).
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_CHARGE,
    CONF_DISCHARGE,
    CONF_EXPORT_LIMIT,
    CONF_GRID_IN,
    CONF_GRID_OUT,
    CONF_SOLAR,
    CONF_SOLAR_INCLUDES_BATTERY,
    UTA_DOMAIN,
    UTILITY_ELECTRICITY,
    UTILITY_GAS,
    UTILITY_WATER,
)

_LOGGER = logging.getLogger(__name__)

KNOWN_SYSTEMS = Path(__file__).parent / "data" / "known_systems.json"
ENERGY_UNITS = ("Wh", "kWh", "MWh", "GWh")
POWER_UNITS = ("W", "kW", "MW")
#: Grid meters are one per house: several matches in one system mean it can't tell which is the grid
SINGLE_ROLES = (CONF_GRID_IN, CONF_GRID_OUT)

# Utility Tariff Assistant's unique IDs (its CLAUDE.md lists them; renaming one there breaks users' dashboards, so
# they stay put).
UTA_ACTIVE = "active_tariff"
UTA_GAS = "active_gas_tariff"  # the Gas Tariff device (UTA v1.4.0)
UTA_WATER = "active_water_tariff"  # the Water Tariff device (UTA v1.5.0)
#: Utility Tariff Assistant's device for each utility (UBA's devices link to them)
UTA_DEVICES = {UTILITY_ELECTRICITY: UTA_ACTIVE, UTILITY_GAS: UTA_GAS, UTILITY_WATER: UTA_WATER}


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
    return er.async_get(hass).async_get_entity_id("sensor", UTA_DOMAIN, unique_id)


# Active Tariff's supply charge, best first: every supply charge added up (the house's and each control load's own;
# only made when there are control loads), the house's alone, then the plan in use's daily rate ($/day)
UTA_SUPPLY_KEYS = ("supply_charges_lifetime", "supply_charge_lifetime", "supply_charge_rate")


def uta_active_prices(hass: HomeAssistant) -> dict[str, str | None]:
    """Utility Tariff Assistant's Active Tariff: the grid prices (following the plan in use) and its supply charge
    (a running total, else the daily rate). None for any it doesn't have (not installed, or no plan yet)."""
    supply = next(
        (entity_id for key in UTA_SUPPLY_KEYS if (entity_id := _by_unique_id(hass, f"{UTA_ACTIVE}_{key}"))), None
    )
    return {
        "import_price": _by_unique_id(hass, f"{UTA_ACTIVE}_import_price"),
        "export_price": _by_unique_id(hass, f"{UTA_ACTIVE}_export_price"),
        "supply": supply,
    }


def uta_plans(hass: HomeAssistant) -> dict[str, str]:
    """Utility Tariff Assistant's electricity plan entries: entry id → title. Its gas (UTA v1.4.0) and water (v1.5.0)
    plan entries share the unique ID patterns but price per MJ or kL, so they're left out: a plan's fuel is the pinned
    plan's `fuel` (absent = electricity)."""
    return {
        entry.entry_id: entry.title
        for entry in hass.config_entries.async_entries(UTA_DOMAIN)
        if entry.data.get("kind") == "plan" and _fuel(entry) == "electricity"
    }


def uta_fuel_plans(hass: HomeAssistant, fuel: str) -> dict[str, str]:
    """Utility Tariff Assistant's gas or water plan entries: entry id → title (their pinned plan's `fuel`)."""
    return {
        entry.entry_id: entry.title
        for entry in hass.config_entries.async_entries(UTA_DOMAIN)
        if entry.data.get("kind") == "plan" and _fuel(entry) == fuel
    }


def uta_pinned_plan(hass: HomeAssistant, entry_id: str | None) -> dict[str, Any] | None:
    """A Utility Tariff Assistant plan entry's plan (the copy pinned in its options), and its title."""
    entry = hass.config_entries.async_get_entry(entry_id) if entry_id else None
    if entry is None or entry.domain != UTA_DOMAIN or not isinstance(entry.options.get("plan"), dict):
        return None
    return entry.options["plan"]


def uta_active_options(hass: HomeAssistant) -> dict[str, Any]:
    """Utility Tariff Assistant's Active Tariff options (its gas_* and water_* settings pre-fill ours)."""
    for entry in hass.config_entries.async_entries(UTA_DOMAIN):
        if entry.data.get("kind") == "active":
            return dict(entry.options)
    return {}


def _fuel(entry: Any) -> str:
    plan = entry.options.get("plan")
    return str(plan.get("fuel") or "electricity") if isinstance(plan, dict) else "electricity"


def uta_plan_sensors(hass: HomeAssistant, entry_id: str) -> dict[str, str | None]:
    """One plan entry's import price and daily supply charge sensors."""
    return {
        "import_price": _by_unique_id(hass, f"{entry_id}_import_price"),
        "supply": _by_unique_id(hass, f"{entry_id}_supply_charge"),
    }


def load_known_systems() -> list[dict[str, Any]]:
    """The shipped list of known systems (file I/O: call in the executor)."""
    return json.loads(KNOWN_SYSTEMS.read_text(encoding="utf-8"))["systems"]


def _fits(hass: HomeAssistant, entity_id: str, role: str, text: bool = False) -> bool:
    """An energy role needs a running energy total; the export limit a power (or a text limit, Huawei)."""
    state = hass.states.get(entity_id)
    if state is None:
        return False
    unit = state.attributes.get("unit_of_measurement")
    if role == CONF_EXPORT_LIMIT:
        return text or unit in POWER_UNITS
    return (
        state.attributes.get("device_class") == "energy"
        and state.attributes.get("state_class") in ("total", "total_increasing")
        and unit in ENERGY_UNITS
    )


def _spec(value: str | dict[str, Any]) -> tuple[str, str | None, bool]:
    """A role's pattern; where two domains share a unique ID, the domain to take; whether it's a text state."""
    if isinstance(value, dict):
        return value["unique_id"], value.get("domain"), bool(value.get("text"))
    return value, None, False


def known_system_matches(hass: HomeAssistant, systems: list[dict[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    """Each role's entities from the known systems (first system with a match wins the role), and the systems used.
    `found[SOLAR_IS_INVERTER_OUTPUT]` is set when the solar came from a system whose solar sensor is the inverter's
    output."""
    registry = er.async_get(hass)
    found: dict[str, Any] = {}
    used: list[str] = []
    for system in systems:
        parts = [{"platform": system["platform"], "roles": system.get("roles", {})}, *system.get("also", [])]
        # Each role from the first part that has it (Huawei: the EMMA's limit before an inverter's)
        hits: dict[str, list[str]] = {}
        for part in parts:
            part_hits: dict[str, list[str]] = {}
            for role, value in part["roles"].items():
                pattern, domain, text = _spec(value)
                regex = re.compile(pattern)
                for entry in registry.entities.values():
                    if (
                        entry.platform == part["platform"]
                        and (domain is None or entry.domain == domain)
                        and not entry.disabled_by
                        and regex.fullmatch(entry.unique_id)
                        and _fits(hass, entry.entity_id, role, text)
                    ):
                        part_hits.setdefault(role, []).append(entry.entity_id)
            for role, ids in part_hits.items():
                hits.setdefault(role, ids)
        took = False
        for role, ids in hits.items():
            if role in found:
                continue
            if role in SINGLE_ROLES + (CONF_EXPORT_LIMIT,) and len(ids) > 1:
                continue
            found[role] = sorted(ids)
            took = True
            if role == CONF_SOLAR and system.get("solar_is_inverter_output"):
                found[CONF_SOLAR_INCLUDES_BATTERY] = True
        if took:
            used.append(system["name"])
    return found, used


async def async_known_suggestions(hass: HomeAssistant) -> tuple[dict[str, list[str]], list[str]]:
    try:
        systems = await hass.async_add_executor_job(load_known_systems)
    except (OSError, ValueError, KeyError):
        _LOGGER.warning("Couldn't read the known systems list %s", KNOWN_SYSTEMS, exc_info=True)
        return {}, []
    return known_system_matches(hass, systems)


def uta_plan_bills(hass: HomeAssistant) -> list[dict[str, str | None]]:
    """Each Utility Tariff Assistant plan's bill estimates (this bill so far, the last bill): title and entities."""
    return [
        {
            "title": title,
            "last_bill": _by_unique_id(hass, f"{entry_id}_bill_estimate_last_bill"),
            "this_bill": _by_unique_id(hass, f"{entry_id}_bill_estimate_total"),
        }
        for entry_id, title in uta_plans(hass).items()
    ]


def uta_entity(hass: HomeAssistant, key: str, domain: str = "sensor") -> str | None:
    """One of Active Tariff's entities by its key (`cheapest_plan`, `active_plan`...)."""
    return er.async_get(hass).async_get_entity_id(domain, UTA_DOMAIN, f"{UTA_ACTIVE}_{key}")


def uta_device(hass: HomeAssistant, utility: str) -> tuple[str, str] | None:
    """Utility Tariff Assistant's device for a utility (Electricity, Gas or Water Tariff), when it has one."""
    identifier = (UTA_DOMAIN, UTA_DEVICES[utility])
    # Its entries' own devices, not async_get_device (identifiers aren't unique across config entries any more)
    registry = dr.async_get(hass)
    for entry in hass.config_entries.async_entries(UTA_DOMAIN):
        if any(identifier in d.identifiers for d in dr.async_entries_for_config_entry(registry, entry.entry_id)):
            return identifier
    return None


def utilities_found(hass: HomeAssistant) -> str:
    """Which utilities can be counted here, for setup and Settings: electricity always; gas and water when Utility
    Tariff Assistant has a plan for them (chosen in the Gas and Water steps)."""
    def where(name: str, fuel: str) -> str:
        count = len(uta_fuel_plans(hass, fuel))
        if count:
            return f"{name}: {count} plan{'s' if count > 1 else ''} in Utility Tariff Assistant (choose it in its step)"
        return f"{name}: no plan in Utility Tariff Assistant"

    return " · ".join(["Electricity: set up here", where("Gas", "gas"), where("Water", "water")])


def forecast_points(state: Any) -> list[tuple[Any, float]]:
    """A price sensor's forecast: Utility Tariff Assistant's `forecast` ({time, value}) or Amber's `forecasts`
    ({start_time, per_kwh})."""
    from homeassistant.util import dt as dt_util  # noqa: PLC0415

    out = []
    for item in state.attributes.get("forecast") or []:
        t, v = dt_util.parse_datetime(str(item.get("time", ""))), item.get("value")
        if t is not None and isinstance(v, int | float):
            out.append((t, float(v)))
    if not out:
        for item in state.attributes.get("forecasts") or []:
            t, v = dt_util.parse_datetime(str(item.get("start_time", ""))), item.get("per_kwh")
            if t is not None and isinstance(v, int | float):
                out.append((t, float(v)))
    return out
