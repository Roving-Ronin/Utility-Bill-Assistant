"""The dashboard: built from this install's entities, served to the strategy script."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.utility_bill_assistant.const import DOMAIN
from custom_components.utility_bill_assistant.strategy import SCRIPT_PATH, WS_TYPE
from datetime import UTC

OPTIONS = {"grid_in": ["sensor.grid_in"], "import_price": "sensor.price", "supply_fixed": 1.0, "count_from": "2026-12-01"}


def _entities(config: dict) -> set[str]:
    found = set()

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "entity" and isinstance(v, str):
                    found.add(v)
                elif k == "entities":
                    found.update(e for e in v if isinstance(e, str))
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(config)
    return found


async def test_dashboard_uses_this_installs_entities(hass: HomeAssistant, hass_ws_client) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    # A renamed entity still shows
    reg = er.async_get(hass)
    reg.async_update_entity("sensor.uba_electricity_saving_total_today", new_entity_id="sensor.my_saving_today")
    reg.async_update_entity("sensor.uba_electricity_saving_total_bill", new_entity_id="sensor.my_saving_bill")

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": WS_TYPE})
    reply = await client.receive_json()
    assert reply["success"], reply
    config = reply["result"]
    used = _entities(config)
    # Utility Tariffs' bill dashboard, page for page, on our entities (a renamed one too)
    titles = [v["title"] for v in config["views"]]
    assert titles == ["Electricity", "Save money", "Savings", "Best time", "Tariff history", "Efficiency", "This bill",
                      "Plan"]
    assert "sensor.my_saving_bill" in used
    assert "sensor.uba_electricity_saving_battery_bill" in used
    # Every entity a card names exists, but those nobody publishes yet (a card's visibility condition, here)
    assert {e for e in used if not e.startswith("sensor.uba_no_data_")} <= set(hass.states.async_entity_ids("sensor"))
    text = str(config)
    assert "@@" not in text and "electricity_tariff" not in text
    assert "sensor.uba_electricity_bill_estimate" in text  # day X of Y and where the bill is heading
    types = {c["type"] for v in config["views"] for s in v["sections"] for c in s["cards"]}
    assert types <= {"heading", "tile", "markdown"}
    # A tile on a figure nobody publishes yet says so, rather than "Entity not available"
    savings = next(v for v in config["views"] if v["title"] == "Savings")
    assert any("Share of the bill saved" in c.get("content", "") and "No data yet" in c["content"]
               for s in savings["sections"] for c in s["cards"])
    # Utility Tariff Assistant isn't installed: its cards read a name that doesn't exist and show their "not yet"
    assert "sensor.uba_no_data_import_price" in text

    await client.send_json({"id": 2, "type": "utility_bill_assistant/entities"})
    reply = await client.receive_json()
    assert reply["result"]["saving_total_today"] == "sensor.my_saving_today"
    assert reply["result"]["export_earned_lifetime"] == "sensor.uba_electricity_export_earned_lifetime"


async def test_dashboard_not_set_up(hass: HomeAssistant, hass_ws_client) -> None:
    from custom_components.utility_bill_assistant.strategy import async_register_strategy

    await async_register_strategy(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": WS_TYPE})
    reply = await client.receive_json()
    assert not reply["success"]
    assert reply["error"]["code"] == "not_found"


async def test_script_is_served(hass: HomeAssistant, hass_client_no_auth) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    client = await hass_client_no_auth()
    response = await client.get(SCRIPT_PATH)
    assert response.status == 200
    assert "ll-strategy-dashboard-utility-bill-assistant" in await response.text()
    response = await client.get("/utility_bill_assistant/uba-savings-card.js")
    assert response.status == 200
    assert "uba-savings-card" in await response.text()


async def test_best_time_and_plan_view(hass: HomeAssistant, hass_ws_client, freezer) -> None:
    """The import price's forecast gives the best time; Utility Tariff Assistant's plans give the Plan view."""
    from datetime import datetime, timedelta

    client = await hass_ws_client(hass)  # before the clock moves: its token is checked against the time
    now = datetime(2026, 12, 10, 1, 0, tzinfo=UTC)
    freezer.move_to(now)
    forecast = [{"time": (now + timedelta(minutes=30 * i)).isoformat(), "value": 0.4 if i < 4 or i > 7 else 0.1}
                for i in range(16)]
    hass.states.async_set("sensor.price", "0.4", {"forecast": forecast, "unit_of_measurement": "AUD/kWh"})
    reg = er.async_get(hass)
    uta_price = reg.async_get_or_create("sensor", "utility_tariff_assistant", "active_tariff_import_price")
    hass.states.async_set(uta_price.entity_id, "0.4", {"forecast": forecast, "unit_of_measurement": "AUD/kWh"})
    plan = MockConfigEntry(domain="utility_tariff_assistant", data={"kind": "plan"}, title="CovaU - SolarMax")
    plan.add_to_hass(hass)
    last = reg.async_get_or_create("sensor", "utility_tariff_assistant", f"{plan.entry_id}_bill_estimate_last_bill")
    hass.states.async_set(last.entity_id, "123.45")
    # A gas plan entry (UTA v1.4.0) has the same unique ID patterns, priced per MJ: never an electricity plan
    gas = MockConfigEntry(domain="utility_tariff_assistant", data={"kind": "plan"}, title="AGL - Residential Seniors",
                          options={"plan": {"fuel": "gas"}})
    gas.add_to_hass(hass)
    gas_last = reg.async_get_or_create("sensor", "utility_tariff_assistant", f"{gas.entry_id}_bill_estimate_last_bill")
    hass.states.async_set(gas_last.entity_id, "88.00")
    # So does a water plan entry (UTA v1.5.0), priced per kL
    water = MockConfigEntry(domain="utility_tariff_assistant", data={"kind": "plan"}, title="Sydney Water - Residential",
                            options={"plan": {"fuel": "water"}})
    water.add_to_hass(hass)
    reg.async_get_or_create("sensor", "utility_tariff_assistant", f"{water.entry_id}_import_price")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    best = hass.states.get("sensor.uba_electricity_best_time")
    assert best.state == (now + timedelta(hours=2)).isoformat()
    assert best.attributes["saving"] == pytest.approx((0.4 - 0.1) * 2)

    await client.send_json({"id": 1, "type": "utility_bill_assistant/dashboard"})
    config = (await client.receive_json())["result"]
    views = {v["title"]: v for v in config["views"]}
    assert "Plan" in views and "Tariff history" in views
    # Utility Tariff Assistant's import price, found by unique ID, drives the price cards
    assert uta_price.entity_id in str(views["Best time"])
    assert "AGL - Residential Seniors" not in str(views)
    assert "Sydney Water - Residential" not in str(views)
    tips = hass.states.get("sensor.uba_electricity_save_money").attributes["tips"]
    assert any("rather than now" in t["tip"] for t in tips)


async def test_water_view_from_utility_tariff_assistant(hass: HomeAssistant, hass_ws_client) -> None:
    """UTA's Water Tariff (v1.5.0) gets its own view, from its entities by unique ID; none without it."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": WS_TYPE})
    assert "Water" not in [v["title"] for v in (await client.receive_json())["result"]["views"]]

    reg = er.async_get(hass)
    ids = {}
    for key in ("bill_total", "bill_today", "bill_lifetime", "usage_cost_total", "fixed_charges_total", "usage",
                "import_price", "fixed_charges_rate"):
        ids[key] = reg.async_get_or_create("sensor", "utility_tariff_assistant", f"active_water_tariff_{key}").entity_id
        hass.states.async_set(ids[key], "1.0")
    ids["active_plan"] = reg.async_get_or_create("select", "utility_tariff_assistant",
                                                 "active_water_tariff_active_plan").entity_id
    ids["meter_reading"] = reg.async_get_or_create("number", "utility_tariff_assistant",
                                                   "active_water_tariff_meter_reading").entity_id  # UTA v2.0.0b5
    # A renamed one still shows
    reg.async_update_entity(ids["bill_total"], new_entity_id="sensor.my_water_bill")
    hass.states.async_set("sensor.my_water_bill", "123.45", {"bill_start": "2026-10-01"})
    hass.states.async_set(ids["fixed_charges_total"], "40.00",
                          {"charges": {"access": {"name": "Water service", "per_day": 0.5, "this_bill": 36.0}}})

    await client.send_json({"id": 2, "type": WS_TYPE})
    views = (await client.receive_json())["result"]["views"]
    water = next(v for v in views if v["title"] == "Water")
    used = _entities(water)
    assert "sensor.my_water_bill" in used
    assert {ids["bill_today"], ids["usage"], ids["bill_lifetime"], ids["import_price"], ids["fixed_charges_rate"],
            ids["active_plan"], ids["meter_reading"]} <= used
    assert {"type": "tile", "entity": ids["meter_reading"], "name": "Meter Reading", "vertical": True} in [
        c for s in water["sections"] for c in s["cards"]]
    text = str(water)
    assert "state_attr('sensor.my_water_bill', 'bill_start')" in text
    assert f"state_attr('{ids['fixed_charges_total']}', 'charges')" in text
    types = {c["type"] for s in water["sections"] for c in s["cards"]}
    assert types <= {"heading", "tile", "markdown", "statistics-graph"}
    # Only the bill so far: the rest of the view drops out
    for key, entity_id in ids.items():
        if key != "bill_total":
            reg.async_remove(entity_id)
    await client.send_json({"id": 3, "type": WS_TYPE})
    water = next(v for v in (await client.receive_json())["result"]["views"] if v["title"] == "Water")
    assert _entities(water) == {"sensor.my_water_bill"}


async def test_every_template_renders(hass: HomeAssistant, hass_ws_client, freezer) -> None:
    """Each markdown card's template renders: with Utility Tariff Assistant's price and plans, and before any of it."""
    from datetime import datetime, timedelta

    from homeassistant.helpers.template import Template

    client = await hass_ws_client(hass)
    now = datetime(2026, 12, 10, 1, 0, tzinfo=UTC)
    freezer.move_to(now)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    async def render_all() -> list[str]:
        errors: list[str] = []
        await client.send_json({"id": render_all.n, "type": WS_TYPE})
        render_all.n += 1
        config = (await client.receive_json())["result"]
        out = []
        for view in config["views"]:
            for section in view["sections"]:
                for card in section["cards"]:
                    if card["type"] == "markdown":
                        try:
                            out.append(Template(card["content"], hass).async_render(parse_result=False))
                        except Exception as err:  # noqa: BLE001
                            errors.append(f"{view['title']}: {str(err).splitlines()[0][:160]}")
        assert not errors, "\n".join(errors)
        return out

    render_all.n = 1
    assert len(await render_all()) > 15  # nothing from UTA yet

    reg = er.async_get(hass)
    forecast = [{"time": (now + timedelta(minutes=30 * i)).isoformat(), "value": 0.4 if i < 4 or i > 7 else 0.1}
                for i in range(40)]
    price = reg.async_get_or_create("sensor", "utility_tariff_assistant", "active_tariff_import_price")
    hass.states.async_set(price.entity_id, "0.4", {"forecast": forecast, "unit_of_measurement": "AUD/kWh",
                                                   "period_name": "Peak"})
    cheapest = reg.async_get_or_create("sensor", "utility_tariff_assistant", "active_tariff_cheapest_plan")
    hass.states.async_set(cheapest.entity_id, "GloBird - ZeroHero", {"plans": [
        {"plan": "GloBird - ZeroHero", "in_use": False, "this_bill": 80.0, "start": "2026-12-01"},
        {"plan": "CovaU - SolarMax", "in_use": True, "this_bill": 95.5, "start": "2026-12-01"},
    ]})
    rendered = "\n".join(await render_all())
    assert "Rank%202%20of%202" in rendered  # the Plan page (inside its picture), from UTA's plans


async def test_gas_view_from_utility_tariff_assistant(hass: HomeAssistant, hass_ws_client) -> None:
    """UTA's Gas Tariff (v1.4.0) gets its own view, from its entities by unique ID; none without it. Its templates
    render."""
    from homeassistant.helpers.template import Template

    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": WS_TYPE})
    assert "Gas" not in [v["title"] for v in (await client.receive_json())["result"]["views"]]

    reg = er.async_get(hass)
    ids = {}
    for key in ("import_cost_total", "supply_charge_total", "import_cost_today", "supply_charge_today",
                "import_cost_lifetime", "supply_charge_lifetime", "usage_mj", "import_price_mj", "import_price_m3",
                "supply_charge_rate", "cheapest_plan"):
        ids[key] = reg.async_get_or_create("sensor", "utility_tariff_assistant", f"active_gas_tariff_{key}").entity_id
        hass.states.async_set(ids[key], "1.5")
    hass.states.async_set(ids["import_cost_total"], "40.25", {"last_reset": "2026-11-20T12:00:00+00:00"})
    meter = reg.async_get_or_create("number", "utility_tariff_assistant", "active_gas_tariff_meter_reading").entity_id
    await client.send_json({"id": 2, "type": WS_TYPE})
    views = (await client.receive_json())["result"]["views"]
    assert [v["title"] for v in views][-1] == "Gas"  # after the electricity pages (no water here)
    gas = views[-1]
    used = _entities(gas)
    assert {ids["import_price_mj"], ids["usage_mj"], ids["import_cost_lifetime"], ids["cheapest_plan"], meter} <= used
    text = "\n".join(Template(c["content"], hass).async_render(parse_result=False)
                     for s in gas["sections"] for c in s["cards"] if c["type"] == "markdown")
    assert "20 Nov 2026 to today" in text
    assert "41.75" in text  # gas used 40.25 + supply 1.50
    assert "**Today** 3.00" in text
