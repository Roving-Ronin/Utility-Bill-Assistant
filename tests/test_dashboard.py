"""The dashboard: built from this install's entities, served to the strategy script."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.utility_bill_assistant.const import DOMAIN
from custom_components.utility_bill_assistant.strategy import SCRIPT_PATH, WS_TYPE
from datetime import UTC, timedelta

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
    assert titles == ["Electricity", "Save money", "Savings", "Prices", "Tariff history", "Efficiency", "This bill",
                      "Plan", "Electricity bills"]
    assert "sensor.my_saving_bill" in used
    assert "sensor.uba_electricity_saving_battery_bill" in used
    # Every entity a card names exists, but those nobody publishes yet (a card's visibility condition, here)
    assert {e for e in used if not e.startswith("sensor.uba_no_data_")} <= set(hass.states.async_entity_ids("sensor"))
    text = str(config)
    assert "@@" not in text and "electricity_tariff" not in text
    assert "sensor.uba_electricity_bill_estimate" in text  # day X of Y and where the bill is heading
    types = {c["type"] for v in config["views"] for s in v["sections"] for c in s["cards"]}
    assert types <= {"heading", "tile", "markdown", "custom:uba-plan-comparison-card", "custom:uba-bills-card",
                     "custom:uba-tabs-card"}
    # Electricity's pages: a row of tabs across each, in the order they're shown, and no card links elsewhere
    by_path = {v["path"]: v for v in config["views"]}
    strip = by_path["this-bill"]["sections"][0]["cards"][0]
    assert strip["type"] == "custom:uba-tabs-card" and [t["label"] for t in strip["tabs"]] == [
        "Overview", "This bill", "Savings", "Save money", "Plan", "Prices", "Efficiency", "Tariff", "Bills"]
    assert all(v["sections"][0]["cards"][0] == strip for v in config["views"])
    assert "navigate" not in text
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
    response = await client.get("/utility_bill_assistant/uba-plan-comparison-card.js")
    assert response.status == 200
    assert "uba-plan-comparison-card" in await response.text()


async def test_plan_view_and_no_best_time(hass: HomeAssistant, hass_ws_client, freezer) -> None:
    """Utility Tariff Assistant's plans give the Plan view. Best Time is gone, its registry entry with it."""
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
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS | {"window_hours": 2, "load_kwh": 2})
    entry.add_to_hass(hass)
    reg.async_get_or_create("sensor", DOMAIN, f"{entry.entry_id}_electricity_best_time", config_entry=entry,
                            suggested_object_id="uba_electricity_best_time")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert reg.async_get("sensor.uba_electricity_best_time") is None
    assert hass.states.get("sensor.uba_electricity_best_time") is None

    await client.send_json({"id": 1, "type": "utility_bill_assistant/dashboard"})
    config = (await client.receive_json())["result"]
    views = {v["title"]: v for v in config["views"]}
    assert "Plan" in views and "Tariff history" in views
    # Utility Tariff Assistant's import price, found by unique ID, drives the price cards
    assert uta_price.entity_id in str(views["Prices"])
    assert "Cheapest hours" not in str(views["Prices"])
    assert "AGL - Residential Seniors" not in str(views)
    assert "Sydney Water - Residential" not in str(views)
    tips = hass.states.get("sensor.uba_electricity_save_money").attributes["tips"]
    assert not any("rather than now" in t["tip"] for t in tips)


async def test_gas_and_water_views_counted_here(hass: HomeAssistant, hass_ws_client) -> None:
    """Gas and water counted here get a view each, from this integration's own entities (a renamed one still shows),
    after the electricity pages; none until they're set up. Their templates render."""
    from homeassistant.helpers.template import Template

    from tests.test_gas_water import add_uta_plans

    plans = add_uta_plans(hass)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": WS_TYPE})
    titles = [v["title"] for v in (await client.receive_json())["result"]["views"]]
    assert "Gas" not in titles and "Water" not in titles

    hass.config_entries.async_update_entry(entry, options=OPTIONS | {"gas_plan": plans["gas"],
                                                                     "water_plan": plans["water"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    reg = er.async_get(hass)
    reg.async_update_entity("sensor.uba_water_bill_total", new_entity_id="sensor.my_water_bill")
    await hass.async_block_till_done()
    await client.send_json({"id": 2, "type": WS_TYPE})
    views = (await client.receive_json())["result"]["views"]
    assert [v["title"] for v in views][-4:] == ["Gas", "Water", "Gas bills", "Water bills"]
    gas, water = views[-4], views[-3]
    # Each utility's pages share a row of tabs across their tops; its Bills page shows that utility alone
    assert gas["sections"][0]["cards"][0] == {"type": "custom:uba-tabs-card", "grid_options": {"columns": "full"},
                                              "tabs": [{"path": "gas", "label": "Overview"},
                                                       {"path": "gas-bills", "label": "Bills"}]}
    bills = views[-2]["sections"][1]["cards"][0]
    assert (bills["type"], bills["utility"], bills["tabs"]) == ("custom:uba-bills-card", "gas", False)
    assert {"sensor.uba_gas_bill_total", "sensor.uba_gas_import_price_mj", "sensor.uba_gas_usage_mj",
            "number.uba_gas_meter_reading", "sensor.uba_gas_bill_lifetime"} <= _entities(gas)
    assert {"sensor.my_water_bill", "sensor.uba_water_usage", "sensor.uba_water_import_price",
            "number.uba_water_meter_reading"} <= _entities(water)
    for view in (gas, water):
        assert {c["type"] for s in view["sections"] for c in s["cards"]} <= {
            "heading", "tile", "markdown", "statistics-graph", "custom:uba-tabs-card"}
        text = "\n".join(Template(c["content"], hass).async_render(parse_result=False)
                         for s in view["sections"] for c in s["cards"] if c["type"] == "markdown")
        assert "to today" in text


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
    # UBA's own Cheapest Plan (stage 4: the plans priced here), as the Plan page reads it
    hass.states.async_set("sensor.uba_electricity_cheapest_plan", "15.5", {
        "cheapest_plan": "GloBird - ZeroHero", "rank": 2, "plans_compared": 2,
        "plans": [{"plan": "GloBird - ZeroHero", "in_use": False, "this_bill": 80.0},
                  {"plan": "CovaU - SolarMax", "in_use": True, "this_bill": 95.5}],
        "top_plans": [{"plan": "GloBird - ZeroHero", "bill": 80.0, "yours": False},
                      {"plan": "CovaU - SolarMax", "bill": 95.5, "yours": True}],
        "plan_lines": {"Your plan": [{"line": "Usage", "paid": 60.0}, {"line": "Supply charge", "paid": 35.5}],
                       "GloBird - ZeroHero": [{"line": "Usage", "paid": 50.0}, {"line": "Supply charge", "paid": 30.0}],
                       "CovaU - SolarMax": [{"line": "Usage", "paid": 60.0}, {"line": "Supply charge", "paid": 35.5}]},
    })
    rendered = "\n".join(await render_all())
    assert "Rank%202%20of%202" in rendered  # the Plan page (inside its picture), from the plans priced here
    assert "Switch to the cheapest plan" in rendered and "Nothing to compare yet" not in rendered




async def test_always_on_is_valued_at_what_grid_power_cost(hass: HomeAssistant) -> None:
    """A home on solar and a battery has a tiny (or credit) bill per kWh used: the always-on tip values each kWh at
    what grid power cost over the last 30 days instead."""
    from homeassistant.util import dt as dt_util

    from custom_components.utility_bill_assistant.engine.savings import Day

    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    ledger = entry.runtime_data.ledger
    today = dt_util.now().date()
    for n in range(1, 31):
        # 1 kW all night and day, 10 kWh bought a day at 30c, 20 kWh exported at 5c: the bill is a credit
        day = Day(grid_in=10.0, grid_out=20.0, cost_actual=10 * 0.30 - 20 * 0.05, export_earned=20 * 0.05)
        day.hours = [1.0] * 24
        ledger.days[(today - timedelta(days=n)).isoformat()] = day
    sensor = hass.states.get("sensor.uba_electricity_save_money")
    entity = hass.data["entity_components"]["sensor"].get_entity(sensor.entity_id)
    tip = next(t for t in entity._tips() if t["per"] == "month for each 100 W")
    assert tip["worth"] == pytest.approx(0.1 * 24 * 30 * 0.30)  # $21.60, at 30c a kWh
    assert tip["tip"] == ("Your home never uses less than 1000 W, day or night. Each 100 W less is worth about "
                          "$21.60 a month.")
    # Paid more to export (40c) than grid power cost (10c): each kWh not used is worth the export price
    for day in ledger.days.values():
        day.cost_actual, day.export_earned = 10 * 0.10 - 20 * 0.40, 20 * 0.40
    tip = next(t for t in entity._tips() if t["per"] == "month for each 100 W")
    assert tip["worth"] == pytest.approx(0.1 * 24 * 30 * 0.40)
