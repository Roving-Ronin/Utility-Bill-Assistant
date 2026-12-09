"""The dashboard: built from this install's entities, served to the strategy script."""

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.utility_bill_assistant.const import DOMAIN
from custom_components.utility_bill_assistant.strategy import SCRIPT_PATH, WS_TYPE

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
    types = {c["type"] for s in config["views"][0]["sections"] for c in s["cards"]}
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
