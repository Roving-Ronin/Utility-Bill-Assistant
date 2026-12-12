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
from .sources import eta_entity, eta_plan_bills, eta_water_entity

PERIODS = (("today", "Today"), ("bill", "This bill"), ("lifetime", "Since counting began"))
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


def _payback_section(ids: _Ids, investments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    cards: list[dict[str, Any] | None] = [{"type": "heading", "heading": "Payback"}]
    paybacks = [*PAYBACKS, *((f"investment_{i['id']}", i["name"]) for i in investments or [])]
    for key, name in paybacks:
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
    rows = [(entity, name) for key, name in paybacks if (entity := ids(key))]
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


def _markdown(content: str) -> dict[str, Any]:
    return {"type": "markdown", "content": content, "grid_options": {"columns": "full"}}


def _section(heading: str, cards: list[dict[str, Any] | None]) -> dict[str, Any]:
    return {"type": "grid", "cards": _cards([{"type": "heading", "heading": heading}, *cards])}


def _view(title: str, path: str, icon: str, sections: list[dict[str, Any]]) -> dict[str, Any]:
    return {"title": title, "path": path, "icon": icon, "type": "sections", "max_columns": 3, "sections": sections}


def _money(entity: str, attr: str | None = None) -> str:
    value = f"state_attr('{entity}', '{attr}')" if attr else f"states('{entity}')"
    return f"{{{{ '%.2f' | format({value} | float(0)) }}}}"


def _this_bill_view(ids: _Ids) -> dict[str, Any] | None:
    bill, estimate, last = ids("bill_actual_bill"), ids("bill_estimate"), ids("bill_actual_last_bill")
    if not bill:
        return None
    summary = [
        f"**{{{{ state_attr('{bill}', 'start') }}}} to today**",
        "",
        "| | |",
        "|---|---:|",
        f"| Energy (import less feed-in) | {_money(bill, 'energy_cost')} |",
        f"| Supply charges | {_money(bill, 'supply_charge')} |",
        f"| **So far** | **{_money(bill)}** |",
    ]
    if estimate:
        summary += [
            f"| Heading for, by {{{{ state_attr('{estimate}', 'end') }}}} | {_money(estimate)} |",
        ]
    if last:
        summary += [f"| Last bill ({{{{ state_attr('{last}', 'start') }}}} to {{{{ state_attr('{last}', 'end') }}}}) "
                    f"| {_money(last)} |"]
    summary += [
        "",
        f"{{{{ state_attr('{bill}', 'home_kwh') }}}} kWh used at home: {{{{ state_attr('{bill}', 'grid_import_kwh') }}}} "
        f"kWh bought, {{{{ state_attr('{bill}', 'grid_export_kwh') }}}} kWh exported, "
        f"{{{{ state_attr('{bill}', 'solar_kwh') }}}} kWh of solar.",
    ]
    lifetime = ids("bill_actual_lifetime")
    chart = {
        "type": "statistics-graph", "title": "Each day", "entities": [lifetime], "stat_types": ["change"],
        "period": "day", "days_to_show": 62, "chart_type": "bar", "grid_options": {"columns": "full"},
    } if lifetime else None
    months = {
        "type": "statistics-graph", "title": "Each month", "entities": [lifetime], "stat_types": ["change"],
        "period": "month", "days_to_show": 730, "chart_type": "bar", "grid_options": {"columns": "full"},
    } if lifetime else None
    return _view("This bill", "bill", "mdi:receipt-text", [
        _section("This bill", [_tile(bill, "So far"), _tile(estimate, "Heading for"), _tile(last, "Last bill"),
                               _tile(ids("year_forecast"), "This year, forecast"), _markdown("\n".join(summary))]),
        _section("Day by day, bill by bill", [chart, months]),
    ])


def _plan_view(hass: HomeAssistant, ids: _Ids) -> dict[str, Any] | None:
    plans = [p for p in eta_plan_bills(hass) if p["last_bill"] or p["this_bill"]]
    if not plans:
        return None
    last = ids("bill_actual_last_bill")
    rows = ["| Plan | Last bill | This bill so far |", "|---|---:|---:|"]
    for plan in plans:
        last_bill = _money(plan["last_bill"]) if plan["last_bill"] else "-"
        this_bill = _money(plan["this_bill"]) if plan["this_bill"] else "-"
        rows.append(f"| {plan['title']} | {last_bill} | {this_bill} |")
    if last:
        rows.append(f"| **What you paid** | **{_money(last)}** | **{_money(ids('bill_actual_bill') or last)}** |")
    rows += ["", "Each plan priced on what your meters recorded (Energy Tariff Assistant). Add plans there to "
             "compare more."]
    return _view("Plan", "plan", "mdi:file-compare", [
        _section("Your plans on your usage", [
            _tile(eta_entity(hass, "cheapest_plan"), "Cheapest plan"),
            _tile(eta_entity(hass, "active_plan", "select"), "Plan in use"),
            _markdown("\n".join(rows)),
        ])
    ])


def _efficiency_view(ids: _Ids) -> dict[str, Any] | None:
    rate = ids("average_rate")
    if not rate:
        return None
    a = f"state_attr('{rate}', "
    text = "\n".join([
        f"**A kWh at home costs you {{{{ '%.1f' | format(states('{rate}') | float(0) * 100) }}}}c** this bill, "
        "supply charges and feed-in included.",
        "",
        "| Where the home's energy came from | |",
        "|---|---:|",
        f"| Your solar | {{{{ {a}'from_solar_percent') }}}} % |",
        f"| Your battery | {{{{ {a}'from_battery_percent') }}}} % |",
        f"| The grid | {{{{ {a}'from_grid_percent') }}}} % |",
        "",
        f"**Always on:** {{{{ ({a}'always_on_kw') | float(0) * 1000) | round(0) }}}} W, the quietest hour of each of "
        f"the last 7 days, about {{{{ {a}'always_on_cost_a_year') }}}} a year.",
    ])
    return _view("Efficiency", "efficiency", "mdi:scale-balance", [
        _section("Efficiency", [_tile(rate, "A kWh costs you"), _markdown(text)]),
    ])


def _best_time_view(ids: _Ids, price: str | None) -> dict[str, Any] | None:
    best = ids("best_time")
    if not best:
        return None
    a = f"state_attr('{best}', "
    text = "\n".join([
        f"{{% if states('{best}') not in ['unknown', 'unavailable'] %}}",
        f"**Cheapest {{{{ {a}'hours') }}}} hours:** {{{{ as_timestamp(states('{best}')) | timestamp_custom('%a %H:%M') }}}}"
        f" to {{{{ as_timestamp({a}'end')) | timestamp_custom('%H:%M') }}}}, at {{{{ '%.1f' | format({a}'average_price') "
        "* 100) }}c a kWh.",
        "",
        f"A {{{{ {a}'load_kwh') }}}} kWh load then costs {{{{ {a}'cost_then') }}}}; started now, {{{{ {a}'cost_now') }}}} "
        f"(saving {{{{ {a}'saving') }}}}). Change the load in the integration's options.",
        "{% else %}",
        "No price forecast yet: the import price sensor needs a `forecast` attribute (Energy Tariff Assistant and Amber "
        "have one).",
        "{% endif %}",
    ])
    cards: list[dict[str, Any] | None] = [_tile(best, "Best time"), _markdown(text)]
    if price:
        cards.append(_markdown("\n".join([
            "| From | c/kWh |", "|---|---:|",
            f"{{% for p in (state_attr('{price}', 'forecast') or [])[:48] %}}| {{{{ as_timestamp(p.time) | "
            "timestamp_custom('%a %H:%M') }} | {{ '%.1f' | format(p.value * 100) }} |",
            "{% endfor %}",
        ])))
    return _view("Best time", "best-time", "mdi:clock-check", [_section("Best time to use power", cards)])


def _tariff_history_view(hass: HomeAssistant, prices: list[str]) -> dict[str, Any] | None:
    if not prices:
        return None
    def chart(title: str, period: str, days: int) -> dict[str, Any]:
        return {"type": "statistics-graph", "title": title, "entities": prices, "stat_types": ["mean"],
                "period": period, "days_to_show": days, "chart_type": "line", "grid_options": {"columns": "full"}}
    return _view("Tariff history", "tariff-history", "mdi:chart-timeline-variant", [
        _section("Your prices over time", [
            _tile(eta_entity(hass, "active_plan", "select"), "Plan in use"),
            chart("The last 30 days", "hour", 30),
            chart("Month by month", "month", 730),
        ])
    ])


def _save_money_view(ids: _Ids) -> dict[str, Any] | None:
    tips = ids("save_money")
    if not tips:
        return None
    text = "\n".join([
        f"{{% set tips = state_attr('{tips}', 'tips') or [] %}}",
        "{% for t in tips %}- {{ t.tip }} *(worth about {{ t.worth }} a {{ t.per }})*",
        "{% else %}Nothing to suggest yet: tips come from what's been counted (a month of history helps).",
        "{% endfor %}",
    ])
    return _view("Save money", "save-money", "mdi:lightbulb-on", [_section("Ways to pay less", [_markdown(text)])])


def _bills_entered_view(ids: _Ids) -> dict[str, Any] | None:
    last, instalment = ids("last_invoice"), ids("next_instalment")
    if not last:
        return None
    table = "\n".join([
        f"{{% set bills = state_attr('{last}', 'invoices') or [] %}}",
        "{% if bills %}| Bill | Amount | Meters | Difference | |",
        "|---|---:|---:|---:|---|",
        "{% for b in bills %}| {{ b.start }} to {{ b.end }} | {{ '%.2f' | format(b.amount) }} | "
        "{{ '%.2f' | format(b.counted) }} | {{ '%+.2f' | format(b.difference) }}"
        "{% if b.difference_percent is not none %} ({{ '%+.1f' | format(b.difference_percent) }} %){% endif %} | "
        "{% if not b.complete %}part counted{% endif %} |",
        "{% endfor %}{% else %}No bills entered yet. Add one with the **Add a bill** action "
        "(`utility_bill_assistant.add_invoice`): its days are checked against your meters.{% endif %}",
    ])
    cards: list[dict[str, Any] | None] = [_tile(last, "Last bill entered"), _tile(instalment, "Next instalment"),
                                          _markdown(table)]
    if instalment:
        cards.append(_markdown("\n".join([
            f"{{% set due = state_attr('{instalment}', 'unpaid') or [] %}}",
            "{% if due %}| Due | Amount | |", "|---|---:|---|",
            "{% for i in due %}| {{ i.due }} | {{ '%.2f' | format(i.amount) }} | {{ i.note }} |",
            "{% endfor %}{% else %}No instalments due.{% endif %}",
        ])))
    cards.append(_markdown("**A spreadsheet:** the **Export to CSV** action writes a row a day to "
                           "`utility_bill_assistant/` in your config folder."))
    return _view("Bills", "bills", "mdi:file-document-multiple", [_section("Your bills against your meters", cards)])


def _water_view(hass: HomeAssistant) -> dict[str, Any] | None:
    """Energy Tariff Assistant's Water Tariff (v1.5.0): the water bill so far, what's in it and the water used. ETA
    prices water (steps, fixed charges, sewerage), so UBA shows its figures rather than counting its own."""
    def water(key: str, domain: str = "sensor") -> str | None:
        return eta_water_entity(hass, key, domain)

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
        "The water bill is what Energy Tariff Assistant's *Water bill includes* names: the water used, and the fixed "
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


def build_dashboard(hass: HomeAssistant) -> dict[str, Any] | None:
    """The dashboard for the first loaded entry, or None when there's none."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        return None
    entry = entries[0]
    ids = _Ids(hass, entry.entry_id)
    if not ids("bill_actual_today"):
        return None
    runtime = entry.runtime_data
    prices = [p for p in (runtime.settings.import_price, runtime.settings.export_price) if p and hass.states.get(p)]
    views = [
        _view("Savings", "savings", "mdi:piggy-bank",
              [_savings_section(ids), _bills_section(ids), _payback_section(ids, runtime.settings.investments)]),
        _this_bill_view(ids),
        _plan_view(hass, ids),
        _efficiency_view(ids),
        _best_time_view(ids, runtime.settings.import_price),
        _tariff_history_view(hass, prices),
        _save_money_view(ids),
        _bills_entered_view(ids),
        _water_view(hass),
    ]
    return {"title": NAME, "views": [v for v in views if v]}
