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

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": WS_TYPE})
    reply = await client.receive_json()
    assert reply["success"], reply
    config = reply["result"]
    used = _entities(config)
    assert "sensor.my_saving_today" in used
    assert "sensor.uba_electricity_payback_solar" in used
    assert "sensor.uba_electricity_bill_without_solar_battery_lifetime" in used
    assert used <= set(hass.states.async_entity_ids("sensor"))
    titles = [v["title"] for v in config["views"]]
    assert titles == ["Savings", "This bill", "Efficiency", "Best time", "Save money", "Bills"]  # no ETA plans, no price sensor
    types = {c["type"] for v in config["views"] for s in v["sections"] for c in s["cards"]}
    # Standard cards, and this integration's own
    assert types <= {"heading", "tile", "gauge", "markdown", "statistics-graph", "custom:uba-savings-card"}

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
    """The import price's forecast gives the best time; Energy Tariff Assistant's plans give the Plan view."""
    from datetime import datetime, timedelta

    client = await hass_ws_client(hass)  # before the clock moves: its token is checked against the time
    now = datetime(2026, 12, 10, 1, 0, tzinfo=UTC)
    freezer.move_to(now)
    forecast = [{"time": (now + timedelta(minutes=30 * i)).isoformat(), "value": 0.4 if i < 4 or i > 7 else 0.1}
                for i in range(16)]
    hass.states.async_set("sensor.price", "0.4", {"forecast": forecast, "unit_of_measurement": "AUD/kWh"})
    reg = er.async_get(hass)
    plan = MockConfigEntry(domain="energy_tariff_assistant", data={"kind": "plan"}, title="CovaU - SolarMax")
    plan.add_to_hass(hass)
    last = reg.async_get_or_create("sensor", "energy_tariff_assistant", f"{plan.entry_id}_bill_estimate_last_bill")
    hass.states.async_set(last.entity_id, "123.45")
    # A gas plan entry (ETA v1.4.0) has the same unique ID patterns, priced per MJ: never an electricity plan
    gas = MockConfigEntry(domain="energy_tariff_assistant", data={"kind": "plan"}, title="AGL - Residential Seniors",
                          options={"plan": {"fuel": "gas"}})
    gas.add_to_hass(hass)
    gas_last = reg.async_get_or_create("sensor", "energy_tariff_assistant", f"{gas.entry_id}_bill_estimate_last_bill")
    hass.states.async_set(gas_last.entity_id, "88.00")
    # So does a water plan entry (ETA v1.5.0), priced per kL
    water = MockConfigEntry(domain="energy_tariff_assistant", data={"kind": "plan"}, title="Sydney Water - Residential",
                            options={"plan": {"fuel": "water"}})
    water.add_to_hass(hass)
    reg.async_get_or_create("sensor", "energy_tariff_assistant", f"{water.entry_id}_import_price")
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
    assert "CovaU - SolarMax" in str(views["Plan"])
    assert "AGL - Residential Seniors" not in str(views)
    assert "Sydney Water - Residential" not in str(views)
    tips = hass.states.get("sensor.uba_electricity_save_money").attributes["tips"]
    assert any("rather than now" in t["tip"] for t in tips)
