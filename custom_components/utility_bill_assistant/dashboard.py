"""The Utility Bill Assistant dashboard: standard Home Assistant cards built from this install's own entities.

A dashboard whose whole configuration is

    strategy:
      type: custom:utility-bill-assistant

asks for its cards each time it opens (`strategy.py` serves the script that asks). Entities are found by unique ID,
so a renamed entity still shows. Every card is a standard one, or this integration's own (served by it, nothing to
install).
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, NAME, UTILITY_ELECTRICITY

PERIODS = (("today", "Today"), ("month", "This month"), ("lifetime", "Since counting began"))
SAVINGS = (("saving_total", "Total"), ("saving_solar", "Solar"), ("saving_battery", "Battery"))
BILLS = (
    ("bill_actual", "Bill"),
    ("bill_without_battery", "Without battery"),
    ("bill_without_solar_battery", "Without solar or battery"),
)
PAYBACKS = (("payback_solar", "Solar"), ("payback_battery", "Battery"), ("payback_total", "Solar and battery"))


class _Ids:
    """Entity IDs by our key, from the registry (renamed entities still match)."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._registry = er.async_get(hass)
        self._entry_id = entry_id

    def __call__(self, key: str) -> str | None:
        return self._registry.async_get_entity_id("sensor", DOMAIN, f"{self._entry_id}_{UTILITY_ELECTRICITY}_{key}")


def _tile(entity: str | None, name: str, icon: str | None = None) -> dict[str, Any] | None:
    if not entity:
        return None
    card: dict[str, Any] = {"type": "tile", "entity": entity, "name": name, "vertical": True}
    if icon:
        card["icon"] = icon
    return card


def _cards(cards: list[dict[str, Any] | None]) -> list[dict[str, Any]]:
    return [c for c in cards if c]


def _savings_section(ids: _Ids) -> dict[str, Any]:
    cards: list[dict[str, Any] | None] = [
        {"type": "heading", "heading": "What solar and the battery saved"},
        {"type": "custom:uba-savings-card", "period": "month", "grid_options": {"columns": "full"}},
    ]
    for period, label in PERIODS:
        cards.append({"type": "heading", "heading": label, "heading_style": "subtitle"})
        cards += [_tile(ids(f"{key}_{period}"), name) for key, name in SAVINGS]
    return {"type": "grid", "cards": _cards(cards)}


def _bills_section(ids: _Ids) -> dict[str, Any]:
    cards: list[dict[str, Any] | None] = [{"type": "heading", "heading": "The bill three ways"}]
    for period, label in PERIODS[:2]:
        cards.append({"type": "heading", "heading": label, "heading_style": "subtitle"})
        cards += [_tile(ids(f"{key}_{period}"), name) for key, name in BILLS]
    lifetime = [e for e in (ids(f"{key}_lifetime") for key, _ in BILLS) if e]
    if lifetime:
        cards.append(
            {
                "type": "statistics-graph",
                "title": "Each day",
                "entities": lifetime,
                "stat_types": ["change"],
                "period": "day",
                "days_to_show": 30,
                "chart_type": "bar",
                "grid_options": {"columns": "full"},
            }
        )
    return {"type": "grid", "cards": _cards(cards)}


def _payback_section(ids: _Ids) -> dict[str, Any]:
    cards: list[dict[str, Any] | None] = [{"type": "heading", "heading": "Payback"}]
    for key, name in PAYBACKS:
        if entity := ids(key):
            cards.append(
                {
                    "type": "gauge",
                    "entity": entity,
                    "name": name,
                    "min": 0,
                    "max": 100,
                    "needle": True,
                    "severity": {"red": 0, "yellow": 50, "green": 100},
                }
            )
    rows = [(entity, name) for key, name in PAYBACKS if (entity := ids(key))]
    if rows:
        lines = ["| | Saved | Cost | Paid off |", "|---|---:|---:|---|"]
        for entity, name in rows:
            a = f"state_attr('{entity}', "
            lines.append(
                f"| {name} | {{{{ {a}'saved') | default('-') }}}} | {{{{ {a}'cost') | default('-') }}}} "
                f"| {{{{ {a}'paid_off_date') or 'not yet known' }}}} |"
            )
        lines += [
            "",
            "Paid off: the day savings reached the cost, or the projected day at the last year's average saving "
            "(a week of history needed). Set costs and install dates in the integration's options.",
        ]
        cards.append({"type": "markdown", "content": "\n".join(lines), "grid_options": {"columns": "full"}})
    month = [e for e in (ids(f"{key}_lifetime") for key, _ in SAVINGS[1:]) if e]
    if month:
        cards.append(
            {
                "type": "statistics-graph",
                "title": "Savings each month",
                "entities": month,
                "stat_types": ["change"],
                "period": "month",
                "days_to_show": 365,
                "chart_type": "bar",
                "grid_options": {"columns": "full"},
            }
        )
    return {"type": "grid", "cards": _cards(cards)}


def entity_ids(hass: HomeAssistant) -> dict[str, str]:
    """The first loaded entry's entity IDs by key (`saving_solar_month`), as the registry has them now."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        return {}
    prefix = f"{entries[0].entry_id}_{UTILITY_ELECTRICITY}_"
    return {
        entry.unique_id[len(prefix):]: entry.entity_id
        for entry in er.async_entries_for_config_entry(er.async_get(hass), entries[0].entry_id)
        if entry.unique_id.startswith(prefix)
    }


def build_dashboard(hass: HomeAssistant) -> dict[str, Any] | None:
    """The dashboard for the first loaded entry, or None when there's none."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        return None
    ids = _Ids(hass, entries[0].entry_id)
    if not ids("bill_actual_today"):
        return None
    return {
        "title": NAME,
        "views": [
            {
                "title": "Electricity",
                "path": "electricity",
                "icon": "mdi:flash",
                "type": "sections",
                "max_columns": 3,
                "sections": [_savings_section(ids), _bills_section(ids), _payback_section(ids)],
            }
        ],
    }
