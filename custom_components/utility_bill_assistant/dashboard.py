"""The Utility Bill Assistant dashboard: standard Home Assistant cards built from this install's own entities.

A dashboard whose whole configuration is

    strategy:
      type: custom:utility-bill-assistant

asks for its cards each time it opens (`strategy.py` serves the script that asks). Entities are found by unique ID,
so a renamed entity still shows. The electricity pages are a copy of Utility Tariffs' bill dashboard
(`dashboard_bill.yaml`, from macuistin/ha-utility-tariffs, MIT): standard cards, its pictures drawn by markdown
templates. Water follows when Utility Tariff Assistant has it.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, NAME, UTILITY_ELECTRICITY
from .sources import uta_entity, uta_gas_entity, uta_water_entity

TEMPLATE = Path(__file__).with_name("dashboard_bill.yaml")
TEMPLATE_KEY = f"{DOMAIN}_dashboard_template"
TOKEN = re.compile(r"@@(uba|uta|none)\.([a-z0-9_]+)@@")
NO_DATA = "uba_no_data_"


class _Ids:
    """Entity IDs by our key, from the registry (renamed entities still match)."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._registry = er.async_get(hass)
        self._entry_id = entry_id

    def __call__(self, key: str) -> str | None:
        return self._registry.async_get_entity_id("sensor", DOMAIN, f"{self._entry_id}_{UTILITY_ELECTRICITY}_{key}")


def _uba(hass: HomeAssistant, utility: str, key: str) -> str | None:
    """One of this integration's gas or water sensors (its device's last bill entered and next payment)."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        return None
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entries[0].entry_id}_{utility}_{key}")


def _tile(entity: str | None, name: str, icon: str | None = None) -> dict[str, Any] | None:
    if not entity:
        return None
    card: dict[str, Any] = {"type": "tile", "entity": entity, "name": name, "vertical": True}
    if icon:
        card["icon"] = icon
    return card


def _cards(cards: list[dict[str, Any] | None]) -> list[dict[str, Any]]:
    return [c for c in cards if c]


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


def _markdown(content: str) -> dict[str, Any]:
    return {"type": "markdown", "content": content, "grid_options": {"columns": "full"}}


def _section(heading: str, cards: list[dict[str, Any] | None]) -> dict[str, Any]:
    return {"type": "grid", "cards": _cards([{"type": "heading", "heading": heading}, *cards])}


def _view(title: str, path: str, icon: str, sections: list[dict[str, Any]]) -> dict[str, Any]:
    return {"title": title, "path": path, "icon": icon, "type": "sections", "max_columns": 3, "sections": sections}


def _money(entity: str, attr: str | None = None) -> str:
    value = f"state_attr('{entity}', '{attr}')" if attr else f"states('{entity}')"
    return f"{{{{ '%.2f' | format({value} | float(0)) }}}}"


def _chart(title: str, entities: list[str | None], period: str, days: int) -> dict[str, Any] | None:
    entities = [e for e in entities if e]
    if not entities:
        return None
    return {"type": "statistics-graph", "title": title, "entities": entities, "stat_types": ["change"],
            "period": period, "days_to_show": days, "chart_type": "bar", "grid_options": {"columns": "full"}}


def _gas_view(hass: HomeAssistant) -> dict[str, Any] | None:
    """Utility Tariff Assistant's Gas Tariff (v1.4.0): the gas bill so far (gas used + supply charge), prices and the
    gas used. UTA prices gas (blocks, heating values), so UBA shows its figures rather than counting its own."""
    def gas(key: str, domain: str = "sensor") -> str | None:
        return uta_gas_entity(hass, key, domain)

    cost, supply = gas("import_cost_total"), gas("supply_charge_total")
    if not cost:
        return None
    parts = [(cost, "Gas used")] + ([(supply, "Supply charge")] if supply else [])
    total = " + ".join(f"(states('{e}') | float(0))" for e, _ in parts)
    summary = [
        f"**{{{{ (state_attr('{cost}', 'last_reset') | as_datetime(now())) | as_local | as_timestamp "
        "| timestamp_custom('%-d %b %Y') }} to today**",
        "",
        "| | |",
        "|---|---:|",
        *(f"| {label} | {_money(e)} |" for e, label in parts),
        f"| **Gas bill so far** | **{{{{ '%.2f' | format({total}) }}}}** |",
        "",
        "Utility Tariff Assistant prices the gas by its plan's blocks over the bill's days, in MJ (the meter's m³ times "
        "the heating value and correction factor).",
    ]
    today = [e for e in (gas("import_cost_today"), gas("supply_charge_today")) if e]
    today_sum = " + ".join(f"(states('{e}') | float(0))" for e in today)
    today_card = _markdown(f"**Today** {{{{ '%.2f' | format({today_sum}) }}}}") if today else None
    return _view("Gas", "gas", "mdi:fire", [
        _section("This gas bill", [
            _markdown("\n".join(summary)), today_card,
            _tile(gas("active_plan", "select"), "Plan"), _tile(gas("cheapest_plan"), "Cheapest plan"),
            _tile(gas("meter_reading", "number"), "Meter Reading"),  # UTA v2.0.0b5
            _tile(_uba(hass, "gas", "last_invoice"), "Last bill entered"),
            _tile(_uba(hass, "gas", "next_payment"), "Next payment"),
        ]),
        _section("Prices", [
            _tile(gas("import_price_mj"), "Gas, an MJ"), _tile(gas("import_price_m3"), "Gas, a m³"),
            _tile(gas("supply_charge_rate"), "Supply charge, a day"),
        ]),
        _section("Day by day, month by month", [
            _chart("Gas used each day (MJ)", [gas("usage_mj")], "day", 62),
            _chart("The gas bill each day", [gas("import_cost_lifetime"), gas("supply_charge_lifetime")], "day", 62),
            _chart("The gas bill each month", [gas("import_cost_lifetime"), gas("supply_charge_lifetime")], "month", 730),
        ]),
    ])




def _water_view(hass: HomeAssistant) -> dict[str, Any] | None:
    """Utility Tariff Assistant's Water Tariff (v1.5.0): the water bill so far, what's in it and the water used. UTA
    prices water (steps, fixed charges, sewerage), so UBA shows its figures rather than counting its own."""
    def water(key: str, domain: str = "sensor") -> str | None:
        return uta_water_entity(hass, key, domain)

    bill, usage_cost, fixed = water("bill_total"), water("usage_cost_total"), water("fixed_charges_total")
    if not bill:
        return None
    summary = [
        f"**{{{{ state_attr('{bill}', 'bill_start') }}}} to today**",
        "",
        "| | |",
        "|---|---:|",
    ]
    if usage_cost:
        summary.append(f"| Water used | {_money(usage_cost)} |")
    if fixed:
        summary += [
            f"{{% for c in (state_attr('{fixed}', 'charges') or {{}}).values() %}}| {{{{ c.name }}}} | "
            "{{ '%.2f' | format(c.this_bill) }} |",
            "{% endfor %}",
        ]
    summary += [
        f"| **Water bill so far** | **{_money(bill)}** |",
        "",
        "The water bill is what Utility Tariff Assistant's *Water bill includes* names: the water used, and the fixed "
        "charges your water bill carries (charges on a council rates notice aren't in it). Water is GST-free.",
    ]
    usage, lifetime = water("usage"), water("bill_lifetime")

    def chart(title: str, entity: str | None, period: str, days: int) -> dict[str, Any] | None:
        if not entity:
            return None
        return {"type": "statistics-graph", "title": title, "entities": [entity], "stat_types": ["change"],
                "period": period, "days_to_show": days, "chart_type": "bar", "grid_options": {"columns": "full"}}

    return _view("Water", "water", "mdi:water", [
        _section("This water bill", [
            _tile(bill, "So far"), _tile(water("bill_today"), "Today"), _tile(water("active_plan", "select"), "Plan"),
            _tile(water("meter_reading", "number"), "Meter Reading"),  # UTA v2.0.0b5
            _tile(_uba(hass, "water", "last_invoice"), "Last bill entered"),
            _tile(_uba(hass, "water", "next_payment"), "Next payment"),
            _markdown("\n".join(summary)),
        ]),
        _section("Prices", [
            _tile(water("import_price"), "Water, a kL"), _tile(water("fixed_charges_rate"), "Fixed charges, a day"),
        ]),
        _section("Day by day, month by month", [
            chart("Water used each day (kL)", usage, "day", 62),
            chart("The water bill each day", lifetime, "day", 62),
            chart("The water bill each month", lifetime, "month", 730),
        ]),
    ])


def load_template() -> dict[str, Any]:
    """The copy of Utility Tariffs' bill dashboard (file I/O: run it in the executor)."""
    return yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))


def _resolve(hass: HomeAssistant, ids: _Ids, template: dict[str, Any]) -> dict[str, Any]:
    """Each @@source.key@@ in the copy as an entity ID: ours or Utility Tariff Assistant's by unique ID, else a name that
    doesn't exist, so the card's own "not yet" shows. A tile on one of those says "No data yet" instead."""
    def entity(source: str, key: str) -> str:
        found = ids(key) if source == "uba" else uta_entity(hass, key) if source == "uta" else None
        return found or f"sensor.{NO_DATA}{key}"

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if node.get("type") == "tile" and str(node.get("entity", "")).startswith("@@"):
                source, key = TOKEN.fullmatch(node["entity"]).groups()
                if entity(source, key).startswith(f"sensor.{NO_DATA}"):
                    return {"type": "markdown", "grid_options": node.get("grid_options", {"columns": 6}),
                            "content": f"**{node.get('name', '')}**\n\n<font color=\"grey\">No data yet</font>"}
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, str):
            return TOKEN.sub(lambda m: entity(*m.groups()), node)
        return node

    return walk(template)


def build_dashboard(hass: HomeAssistant) -> dict[str, Any] | None:
    """The dashboard for the first loaded entry, or None when there's none: the copy of Utility Tariffs' bill
    dashboard, then Water when Utility Tariff Assistant has it."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    template = hass.data.get(TEMPLATE_KEY)
    if not entries or template is None:
        return None
    ids = _Ids(hass, entries[0].entry_id)
    if not ids("bill_actual_today"):
        return None
    views = _resolve(hass, ids, template)["views"]
    views += [v for v in (_gas_view(hass), _water_view(hass)) if v]
    return {"title": NAME, "views": views}
