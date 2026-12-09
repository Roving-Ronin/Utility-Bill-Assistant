"""Setup and options flows (a real test Home Assistant)."""

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.utility_bill_assistant.const import DOMAIN, NAME


async def test_setup_walks_the_steps_and_suggests_eta(hass: HomeAssistant) -> None:
    """Energy Tariff Assistant's Active Tariff sensors are suggested, found by unique ID."""
    reg = er.async_get(hass)
    imp = reg.async_get_or_create("sensor", "energy_tariff_assistant", "active_tariff_import_price").entity_id
    exp = reg.async_get_or_create("sensor", "energy_tariff_assistant", "active_tariff_export_price").entity_id
    sup = reg.async_get_or_create("sensor", "energy_tariff_assistant", "active_tariff_supply_charge_lifetime").entity_id

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "prices"
    assert "Energy Tariff Assistant" in result["description_placeholders"]["found"]
    schema = {str(k): k.description for k in result["data_schema"].schema}
    assert schema["import_price"]["suggested_value"] == imp
    assert schema["supply"]["suggested_value"] == sup

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"import_price": imp, "export_price": exp, "supply": sup}
    )
    assert result["step_id"] == "energy"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"grid_in": ["sensor.grid_in"], "solar": ["sensor.solar"]}
    )
    assert result["step_id"] == "alternative"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"alt_plan": "same"})
    assert result["step_id"] == "installations"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"solar_cost": 6000, "solar_installed": "2024-03-01"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == NAME
    assert result["options"]["import_price"] == imp
    assert result["options"]["solar"] == ["sensor.solar"]
    assert result["options"]["solar_cost"] == 6000
    await hass.async_block_till_done(wait_background_tasks=True)

    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert again["type"] is FlowResultType.ABORT

    # Options: the same steps; clearing a field clears it
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"import_price": imp})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"grid_in": ["sensor.grid_in"]})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"alt_plan": "sensors"})
    assert result["step_id"] == "alt_sensors"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"alt_import_price": "sensor.flat", "alt_supply_fixed": 0.95}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "export_price" not in entry.options
    assert "solar" not in entry.options
    assert "solar_cost" not in entry.options
    assert entry.options["alt_import_price"] == "sensor.flat"
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_energy_dashboard_sensors_are_suggested(hass: HomeAssistant) -> None:
    from homeassistant.components.energy.data import async_get_manager
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "energy", {})
    manager = await async_get_manager(hass)
    await manager.async_update(
        {
            "energy_sources": [
                {
                    "type": "grid",
                    "flow_from": [{"stat_energy_from": "sensor.import_kwh", "stat_cost": None,
                                   "entity_energy_price": None, "number_energy_price": None}],
                    "flow_to": [{"stat_energy_to": "sensor.export_kwh", "stat_compensation": None,
                                 "entity_energy_price": None, "number_energy_price": None}],
                    "cost_adjustment_day": 0,
                },
                {"type": "solar", "stat_energy_from": "sensor.pv_kwh", "config_entry_solar_forecast": None},
                {"type": "battery", "stat_energy_from": "sensor.batt_out_kwh", "stat_energy_to": "sensor.batt_in_kwh"},
            ]
        }
    )
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert "Energy dashboard" in result["description_placeholders"]["found"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"import_price": "sensor.price"})
    schema = {str(k): k.description for k in result["data_schema"].schema}
    assert schema["grid_in"]["suggested_value"] == ["sensor.import_kwh"]
    assert schema["grid_out"]["suggested_value"] == ["sensor.export_kwh"]
    assert schema["solar"]["suggested_value"] == ["sensor.pv_kwh"]
    assert schema["battery_charge"]["suggested_value"] == ["sensor.batt_in_kwh"]
    assert schema["battery_discharge"]["suggested_value"] == ["sensor.batt_out_kwh"]
