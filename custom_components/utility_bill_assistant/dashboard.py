"""The Utility Bill Assistant dashboard: standard Home Assistant cards built from this install's own entities.

A dashboard whose whole configuration is

    strategy:
      type: custom:utility-bill-assistant

asks for its cards each time it opens (`strategy.py` serves the script that asks). Entities are found by unique ID,
so a renamed entity still shows. The electricity pages are a copy of Utility Tariffs' bill dashboard
(`dashboard_bill.yaml`, from macuistin/ha-utility-tariffs, MIT): standard cards, its pictures drawn by markdown
templates. Gas and Water follow when they're counted here.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, NAME, UTILITY_ELECTRICITY
from .sources import uta_entity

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


def _uba(hass: HomeAssistant, utility: str, key: str, domain: str = "sensor") -> str | None:
    """One of this integration's gas or water entities, by its key."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        return None
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{entries[0].entry_id}_{utility}_{key}")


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
    """Gas, counted here: the gas bill so far (usage + supply charge), prices and the gas used."""
    def gas(key: str, domain: str = "sensor") -> str | None:
        return _uba(hass, "gas", key, domain)

    cost, supply, bill = gas("import_cost_total"), gas("supply_charge_total"), gas("bill_total")
    if not bill:
        return None
    summary = [
        f"**{{{{ state_attr('{bill}', 'bill_start') }}}} to today** · {{{{ state_attr('{bill}', 'plan') }}}}",
        "",
        "| | |",
        "|---|---:|",
        f"| Gas used | {_money(cost)} |",
        f"| Supply charge | {_money(supply)} |",
        f"| **Gas bill so far** | **{_money(bill)}** |",
        "",
        "Priced by the plan's blocks over the bill's days, in MJ (the meter's m³ times the heating value and correction "
        "factor: the last bill's until this bill's are entered).",
    ]
    return _view("Gas", "gas", "mdi:fire", [
        _section("This gas bill", [
            _tile(bill, "So far"), _tile(gas("bill_today"), "Today"),
            _tile(gas("meter_reading", "number"), "Meter Reading"),
            _tile(_uba(hass, "gas", "last_invoice"), "Last bill entered"),
            _tile(_uba(hass, "gas", "next_payment"), "Next payment"),
            _markdown("\n".join(summary)),
        ]),
        _section("Prices", [
            _tile(gas("import_price_mj"), "Gas, an MJ"), _tile(gas("import_price_m3"), "Gas, a m³"),
            _tile(gas("supply_charge_rate"), "Supply charge, a day"),
        ]),
        _section("Day by day, month by month", [
            _chart("Gas used each day (MJ)", [gas("usage_mj")], "day", 62),
            _chart("The gas bill each day", [gas("bill_lifetime")], "day", 62),
            _chart("The gas bill each month", [gas("bill_lifetime")], "month", 730),
        ]),
    ])


def _water_view(hass: HomeAssistant) -> dict[str, Any] | None:
    """Water, counted here: the water bill so far, what's in it and the water used."""
    def water(key: str, domain: str = "sensor") -> str | None:
        return _uba(hass, "water", key, domain)

    bill, usage_cost, fixed = water("bill_total"), water("usage_cost_total"), water("fixed_charges_total")
    if not bill:
        return None
    summary = [
        f"**{{{{ state_attr('{bill}', 'bill_start') }}}} to today** · {{{{ state_attr('{bill}', 'plan') }}}}",
        "",
        "| | |",
        "|---|---:|",
        f"| Water used | {_money(usage_cost)} |",
        f"{{% for c in (state_attr('{fixed}', 'charges') or {{}}).values() %}}| {{{{ c.name }}}} | "
        "{{ '%.2f' | format(c.this_bill) }} |",
        "{% endfor %}",
        f"| **Water bill so far** | **{_money(bill)}** |",
        "",
        "The water bill is the water used and the fixed charges the settings' *Water bill includes* names (charges on a "
        "council rates notice aren't in it). Water is GST-free.",
    ]
    return _view("Water", "water", "mdi:water", [
        _section("This water bill", [
            _tile(bill, "So far"), _tile(water("bill_today"), "Today"),
            _tile(water("meter_reading", "number"), "Meter Reading"),
            _tile(_uba(hass, "water", "last_invoice"), "Last bill entered"),
            _tile(_uba(hass, "water", "next_payment"), "Next payment"),
            _markdown("\n".join(summary)),
        ]),
        _section("Prices", [
            _tile(water("import_price"), "Water, a kL"), _tile(water("fixed_charges_rate"), "Fixed charges, a day"),
        ]),
        _section("Day by day, month by month", [
            _chart("Water used each day (kL)", [water("usage")], "day", 62),
            _chart("The water bill each day", [water("bill_lifetime")], "day", 62),
            _chart("The water bill each month", [water("bill_lifetime")], "month", 730),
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
    dashboard, then Gas and Water when they're counted here."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    template = hass.data.get(TEMPLATE_KEY)
    if not entries or template is None:
        return None
    ids = _Ids(hass, entries[0].entry_id)
    if not ids("bill_actual_today"):
        return None
    views = _resolve(hass, ids, template)["views"]
    views += [v for v in (_gas_view(hass), _water_view(hass)) if v]
    return {"title": NAME, "views": with_tabs(views)}


#: Electricity's pages, as UBA's tab strip shows them: (path, label), in this order
ELECTRICITY_TABS = [
    ("bill", "Overview"), ("this-bill", "This bill"), ("savings", "Savings"), ("save", "Save money"),
    ("plan", "Plan"), ("prices", "Prices"), ("efficiency", "Efficiency"), ("tariff", "Tariff"), ("bills", "Bills"),
]
#: Gas and water: their overview, then their own Bills page
UTILITY_ICONS = {"gas": "mdi:fire", "water": "mdi:water"}


def _bills_view(utility: str) -> dict[str, Any]:
    """A gas or water Bills page: the Bills card on that utility alone."""
    return {
        "title": f"{utility.title()} bills", "path": f"{utility}-bills", "icon": "mdi:file-document-multiple-outline",
        "subview": True, "back_path": utility, "type": "sections", "max_columns": 2,
        "sections": [{"type": "grid", "column_span": 2, "cards": [
            {"type": "custom:uba-bills-card", "utility": utility, "tabs": False, "grid_options": {"columns": 12}}]}],
    }


def _no_links(node: Any) -> Any:
    """The pages are reached by the tab strip (maintainer 2026-12-23), so a card's tap no longer navigates."""
    if isinstance(node, dict):
        if (node.get("tap_action") or {}).get("action") == "navigate":
            node = {k: v for k, v in node.items() if k != "tap_action"}
        return {k: _no_links(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_no_links(v) for v in node]
    return node


def with_tabs(views: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A second row of tabs under Home Assistant's own (Electricity, Gas, Water): each utility's pages, a strip
    across the top of each of them (`custom:uba-tabs-card`), and a Bills page for gas and water."""
    views = _no_links(views)
    by_path = {v["path"]: v for v in views}
    groups = [[(p, label) for p, label in ELECTRICITY_TABS if p in by_path]]
    for utility in UTILITY_ICONS:
        if utility in by_path:
            bills = _bills_view(utility)
            views.append(bills)
            by_path[bills["path"]] = bills
            groups.append([(utility, "Overview"), (bills["path"], "Bills")])
    for group in groups:
        tabs = [{"path": path, "label": label} for path, label in group]
        for path, _label in group:
            view = by_path[path]
            view["sections"] = [
                {"type": "grid", "column_span": view.get("max_columns", 4),
                 "cards": [{"type": "custom:uba-tabs-card", "tabs": tabs, "grid_options": {"columns": "full"}}]},
                *view["sections"],
            ]
    return views
