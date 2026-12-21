"""Setup and options flows (a real test Home Assistant)."""

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.utility_bill_assistant.const import DOMAIN, NAME


async def test_setup_walks_the_steps_and_suggests_uta(hass: HomeAssistant) -> None:
    """Utility Tariff Assistant's Active Tariff sensors are suggested, found by unique ID."""
    reg = er.async_get(hass)
    imp = reg.async_get_or_create("sensor", "utility_tariff_assistant", "active_tariff_import_price").entity_id
    exp = reg.async_get_or_create("sensor", "utility_tariff_assistant", "active_tariff_export_price").entity_id
    sup = reg.async_get_or_create("sensor", "utility_tariff_assistant", "active_tariff_supply_charge_lifetime").entity_id

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "prices"
    assert "Utility Tariff Assistant" in result["description_placeholders"]["found"]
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
    assert result["step_id"] == "export_limit"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"export_limit_fixed": 5})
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
    assert result["options"]["export_limit_fixed"] == 5
    await hass.async_block_till_done(wait_background_tasks=True)

    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert again["type"] is FlowResultType.ABORT

    # Options: the same steps; clearing a field clears it
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "settings"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"import_price": imp})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"grid_in": ["sensor.grid_in"]})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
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
    assert "export_limit_fixed" not in entry.options
    assert entry.options["alt_import_price"] == "sensor.flat"
    await hass.async_block_till_done(wait_background_tasks=True)


def _uta(hass: HomeAssistant, *keys: str) -> dict[str, str]:
    """Register Active Tariff sensors (unique ID `active_tariff_<key>`): key → entity id."""
    reg = er.async_get(hass)
    return {k: reg.async_get_or_create("sensor", "utility_tariff_assistant", f"active_tariff_{k}").entity_id for k in keys}


async def _prices_form(hass: HomeAssistant) -> dict:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "prices"
    return result


def _suggested(result: dict) -> dict:
    return {str(k): (k.description or {}).get("suggested_value") for k in result["data_schema"].schema}


async def test_supply_suggestion_prefers_all_supply_charges(hass: HomeAssistant) -> None:
    """With control loads UTA adds every supply charge up: that total wins over the house's own, and the daily
    rate is the last choice."""
    ids = _uta(hass, "import_price", "supply_charge_rate", "supply_charge_lifetime", "supply_charges_lifetime")
    assert _suggested(await _prices_form(hass))["supply"] == ids["supply_charges_lifetime"]


async def test_supply_suggestion_falls_back_to_the_rate(hass: HomeAssistant) -> None:
    ids = _uta(hass, "import_price", "supply_charge_rate")
    assert _suggested(await _prices_form(hass))["supply"] == ids["supply_charge_rate"]


async def test_eta_fields_are_suggested_one_by_one(hass: HomeAssistant) -> None:
    """No import price from UTA doesn't stop its supply charge being suggested."""
    ids = _uta(hass, "export_price", "supply_charge_lifetime")
    result = await _prices_form(hass)
    suggested = _suggested(result)
    assert suggested["import_price"] is None
    assert suggested["export_price"] == ids["export_price"]
    assert suggested["supply"] == ids["supply_charge_lifetime"]
    assert "supply charge" in result["description_placeholders"]["found"]


async def test_settings_fill_only_the_blanks_from_uta(hass: HomeAssistant) -> None:
    """Settings suggest an UTA sensor for an empty price field (one added since setup) and change nothing set; a
    fixed supply charge isn't replaced by a sensor."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    ids = _uta(hass, "import_price", "export_price", "supply_charge_lifetime")
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, options={"grid_in": ["sensor.g"], "import_price": "sensor.my_price"}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "settings"})
    suggested = _suggested(result)
    assert suggested["import_price"] == "sensor.my_price"
    assert suggested["export_price"] == ids["export_price"]
    assert suggested["supply"] == ids["supply_charge_lifetime"]
    assert "Utility Tariff Assistant" in result["description_placeholders"]["found"]

    hass.config_entries.async_update_entry(entry, options={**entry.options, "supply_fixed": 1.1})
    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "settings"})
    assert _suggested(result)["supply"] is None
    assert _suggested(result)["supply_fixed"] == 1.1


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
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"import_price": "sensor.price"})
    assert result["description_placeholders"]["found"] == "the Energy dashboard"
    schema = {str(k): k.description for k in result["data_schema"].schema}
    assert schema["grid_in"]["suggested_value"] == ["sensor.import_kwh"]
    assert schema["grid_out"]["suggested_value"] == ["sensor.export_kwh"]
    assert schema["solar"]["suggested_value"] == ["sensor.pv_kwh"]
    assert schema["battery_charge"]["suggested_value"] == ["sensor.batt_in_kwh"]
    assert schema["battery_discharge"]["suggested_value"] == ["sensor.batt_out_kwh"]


async def test_known_systems_when_the_energy_dashboard_has_none(hass: HomeAssistant) -> None:
    """Sigenergy Local Modbus's sensors, found by platform and unique ID; its export limit too (kW)."""
    reg = er.async_get(hass)
    energy = {"device_class": "energy", "state_class": "total", "unit_of_measurement": "kWh"}
    made = {}
    for key in ("grid_import", "grid_export", "pv", "battery_charge", "battery_discharge"):
        uid = f"abc123_plant_accumulated_{key}_energy"
        made[key] = reg.async_get_or_create("sensor", "sigen", uid).entity_id
        hass.states.async_set(made[key], "100", energy)
    limit = reg.async_get_or_create("number", "sigen", "abc123_plant_grid_point_maximum_export_limitation").entity_id
    hass.states.async_set(limit, "5", {"unit_of_measurement": "kW", "device_class": "power"})
    # Not a running total: left out
    daily = reg.async_get_or_create("sensor", "sigen", "abc123_plant_accumulated_pv_energy_x").entity_id
    hass.states.async_set(daily, "1", {"unit_of_measurement": "kWh"})

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"import_price": "sensor.price"})
    assert result["step_id"] == "energy"
    assert result["description_placeholders"]["found"] == "Sigenergy Local Modbus"
    schema = {str(k): k.description for k in result["data_schema"].schema}
    assert schema["grid_in"]["suggested_value"] == [made["grid_import"]]
    assert schema["grid_out"]["suggested_value"] == [made["grid_export"]]
    assert schema["solar"]["suggested_value"] == [made["pv"]]
    assert schema["battery_charge"]["suggested_value"] == [made["battery_charge"]]
    assert schema["battery_discharge"]["suggested_value"] == [made["battery_discharge"]]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"grid_in": [made["grid_import"]]})
    assert result["step_id"] == "export_limit"
    schema = {str(k): k.description for k in result["data_schema"].schema}
    assert schema["export_limit"]["suggested_value"] == limit


async def test_known_systems_file_is_well_formed() -> None:
    """Every pattern compiles, every role is one setup knows, every system names its source."""
    import re

    from custom_components.utility_bill_assistant.const import CONF_EXPORT_LIMIT, ENERGY_KEYS
    from custom_components.utility_bill_assistant.sources import _spec, load_known_systems

    roles = {*ENERGY_KEYS, CONF_EXPORT_LIMIT}
    for system in load_known_systems():
        assert system["name"] and system["source"] and system["platform"]
        for part in [system, *system.get("also", [])]:
            for role, pattern in part["roles"].items():
                assert role in roles
                re.compile(_spec(pattern)[0])


# Unique IDs as each integration builds them (see each system's source in known_systems.json)
EXAMPLES = {
    "Sigenergy Local Modbus": ("sigen", {
        "grid_in": "01J9ABC_plant_accumulated_grid_import_energy", "solar": "01J9ABC_plant_accumulated_pv_energy",
        "export_limit": "01J9ABC_plant_grid_point_maximum_export_limitation"}),
    "sigenergy2mqtt": ("mqtt", {
        "grid_in": "sigen_0_grid_sensor_lifetime_import_energy", "solar": "sigen_0_lifetime_pv_energy",
        "battery_charge": "sigen_0_accumulated_charge_energy", "export_limit": "sigen_0_247_40038"}),
    "Energy Manager": ("integration", {"grid_in": "imported_energy_total", "solar": "pv_energy_total"}),
    "Tesla Powerwall": ("powerwall", {"grid_in": "1232100-00-E--TG123_site_import", "solar": "1232100-00-E--TG123_solar_export",
                                      "battery_charge": "1232100-00-E--TG123_battery_import"}),
    "Fronius": ("fronius", {"grid_in": "1234567-energy_real_consumed", "solar": "34567-energy_total"}),
    "Sungrow (mkaiser Modbus package)": ("modbus", {
        "grid_in": "sg_total_imported_energy", "solar": "sg_total_pv_generation_inv_2",
        "export_limit": "sg_export_power_limit"}),
    "Huawei Solar (EMMA)": ("huawei_solar", {
        "grid_in": "EM2210000001_total_supply_from_grid", "solar": "EM2210000001_total_pv_energy_yield",
        "battery_charge": "EM2210000001_total_charged_energy", "export_limit": "EM2210000001_emma_maximum_feed_grid_power_watt"}),
    "Huawei Solar (no EMMA)": ("huawei_solar", {
        "grid_in": "HV2150000001_grid_accumulated_energy", "solar": "HV2150000001_accumulated_yield_energy",
        "battery_discharge": "HV2150000002_storage_total_discharge",
        "export_limit": "HV2150000001_active_power_control_mode"}),
    "Solarman (Deye and others, davidrapan/ha-solarman)": ("solarman", {
        "grid_in": "01j9abc_total_energy_import_sensor", "solar": "01j9abc_total_production_sensor",
        "export_limit": "01j9abc_grid_max_export_power_number"}),
    "Solarman (Deye, StephanJoubert/home_assistant_solarman)": ("solarman", {
        "grid_in": "Inverter_2712345678_Total Energy Bought", "solar": "Inverter_2712345678_Total Production"}),
    "FoxESS Modbus": ("foxess_modbus", {
        "grid_in": "foxess_modbus_grid_consumption_energy_total", "solar": "foxess_modbus_inv1_solar_energy_total",
        "export_limit": "foxess_modbus_export_power_limit"}),
    "AlphaESS": ("alphaess", {"solar": "01J9ABC_AL7011234 - Solar Production", "battery_charge": "01J9ABC_AL7011234 - Charge"}),
    "GoodWe": ("goodwe", {
        "grid_in": "goodwe-meter_e_total_imp-9010KETU123", "solar": "goodwe-e_total-9010KETU123",
        "export_limit": "goodwe-grid_export_limit-9010KETU123"}),
}
NOT = {
    # Daily counters, the inverter's AC side, the power flow total: never the role
    "Fronius": {"solar": "solar_net_1234-power_flow-energy_total"},
    "GoodWe": {"grid_in": "goodwe-e_total_imp-9010KETU123"},
    "AlphaESS": {"battery_charge": "01J9ABC_AL7011234 - Daily Battery Charge"},
    "Sungrow (mkaiser Modbus package)": {"battery_charge": "sg_total_battery_charge_from_pv"},
}


async def test_known_system_patterns_match_real_unique_ids() -> None:
    import re

    from custom_components.utility_bill_assistant.sources import _spec, load_known_systems

    systems = {s["name"]: s for s in load_known_systems()}
    assert set(EXAMPLES) <= set(systems)
    for name, (platform, roles) in EXAMPLES.items():
        system = systems[name]
        assert system["platform"] == platform
        for role, unique_id in roles.items():
            specs = [system["roles"].get(role), *(a["roles"].get(role) for a in system.get("also", []))]
            assert any(sp and re.fullmatch(_spec(sp)[0], unique_id) for sp in specs), (name, role, unique_id)
    for name, roles in NOT.items():
        for role, unique_id in roles.items():
            assert not re.fullmatch(_spec(systems[name]["roles"][role])[0], unique_id), (name, role, unique_id)


async def test_huawei_solar_is_the_inverter_output(hass: HomeAssistant) -> None:
    reg = er.async_get(hass)
    energy = {"device_class": "energy", "state_class": "total", "unit_of_measurement": "kWh"}
    yield_id = reg.async_get_or_create("sensor", "huawei_solar", "HV1_accumulated_yield_energy").entity_id
    hass.states.async_set(yield_id, "100", energy)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"import_price": "sensor.price"})
    schema = {str(k): k for k in result["data_schema"].schema}
    assert schema["solar"].description["suggested_value"] == [yield_id]
    assert schema["solar_includes_battery"].default() is True


async def test_foxess_export_limit_takes_the_sensor(hass: HomeAssistant) -> None:
    """FoxESS gives its export limit as a sensor and a number with one unique ID: the sensor is suggested."""
    reg = er.async_get(hass)
    sensor = reg.async_get_or_create("sensor", "foxess_modbus", "foxess_modbus_export_power_limit").entity_id
    number = reg.async_get_or_create("number", "foxess_modbus", "foxess_modbus_export_power_limit").entity_id
    for e in (sensor, number):
        hass.states.async_set(e, "5000", {"unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"import_price": "sensor.price"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"grid_in": ["sensor.g"]})
    schema = {str(k): k.description for k in result["data_schema"].schema}
    assert schema["export_limit"]["suggested_value"] == sensor


async def test_huawei_inverter_limit_as_text(hass: HomeAssistant) -> None:
    """Without an EMMA, Huawei shows the limit as text on a diagnostic sensor: it's suggested and read."""
    from custom_components.utility_bill_assistant.recorded import power_now

    reg = er.async_get(hass)
    ent = reg.async_get_or_create("sensor", "huawei_solar", "HV1_active_power_control_mode").entity_id
    hass.states.async_set(ent, "Limited to 5000W", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"import_price": "sensor.price"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"grid_in": ["sensor.g"]})
    schema = {str(k): k.description for k in result["data_schema"].schema}
    assert schema["export_limit"]["suggested_value"] == ent
    assert power_now(hass, ent) == 5.0
    hass.states.async_set(ent, "Zero Power", {})
    assert power_now(hass, ent) == 0.0
    hass.states.async_set(ent, "Unlimited", {})
    assert power_now(hass, ent) == float("inf")
    hass.states.async_set(ent, "Limited to 60%", {})
    assert power_now(hass, ent) is None


async def test_huawei_emma_pv_yield_wins(hass: HomeAssistant) -> None:
    """With an EMMA, its PV yield is the solar (no battery correction); the inverter's yield is left alone."""
    reg = er.async_get(hass)
    energy = {"device_class": "energy", "state_class": "total", "unit_of_measurement": "kWh"}
    pv = reg.async_get_or_create("sensor", "huawei_solar", "EM1_total_pv_energy_yield").entity_id
    inv = reg.async_get_or_create("sensor", "huawei_solar", "HV1_accumulated_yield_energy").entity_id
    for e in (pv, inv):
        hass.states.async_set(e, "100", energy)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"import_price": "sensor.price"})
    schema = {str(k): k for k in result["data_schema"].schema}
    assert schema["solar"].description["suggested_value"] == [pv]
    assert schema["solar_includes_battery"].default() is False


async def test_bill_and_payment_forms(hass: HomeAssistant) -> None:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options={"grid_in": ["sensor.g"], "import_price": "sensor.p"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "add_bill"})
    assert result["step_id"] == "add_electricity_bill"  # electricity alone: no Utility question
    assert {"import_kwh", "export_kwh"} <= {str(k) for k in result["data_schema"].schema}
    amount = next(k for k in result["data_schema"].schema if str(k) == "amount")
    assert amount.default() == 0  # not the selector's minimum (-100000)
    bad = await hass.config_entries.options.async_configure(
        result["flow_id"], {"start": "2026-12-10", "end": "2026-12-01", "amount": 10}
    )
    assert bad["errors"] == {"end": "end_before_start"}
    done = await hass.config_entries.options.async_configure(  # a credit, on an account already in credit
        bad["flow_id"], {"start": "2026-12-01", "end": "2026-12-10", "amount": -4.87, "opening_balance": -69.04}
    )
    assert done["type"] is FlowResultType.ABORT and done["reason"] == "bill_added"
    assert done["description_placeholders"]["balance"] == " The account is now in credit by $73.91."
    bill = entry.runtime_data.invoices[0]
    assert (bill["amount"], bill["opening_balance"], bill["closing_balance"]) == (-4.87, -69.04, -73.91)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "add_payment"})
    assert "utility" not in {str(k) for k in result["data_schema"].schema}  # electricity alone: no Utility choice
    done = await hass.config_entries.options.async_configure(
        result["flow_id"], {"due": "2027-01-05", "amount": 90, "kind": "direct_debit"}
    )
    assert done["reason"] == "payment_added"
    assert entry.runtime_data.payments[0] | {"id": ""} == {
        "id": "", "due": "2027-01-05", "amount": 90.0, "kind": "direct_debit", "utility": "electricity", "note": "",
        "paid": False,
    }
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_setup_says_which_utilities(hass: HomeAssistant) -> None:
    """The first step names the utilities: electricity here, gas and water when Utility Tariff Assistant has a plan
    for them (chosen in their steps)."""
    result = await _prices_form(hass)
    assert result["description_placeholders"]["utilities"] == (
        "- **Electricity**: counted here\n- **Gas**: not counted (Utility Tariff Assistant has no gas plan)\n"
        "- **Water**: not counted (Utility Tariff Assistant has no water plan)"
    )
    hass.config_entries.flow.async_abort(result["flow_id"])
    from tests.test_gas_water import add_uta_plans

    add_uta_plans(hass)
    result = await _prices_form(hass)
    assert ("- **Water**: Utility Tariff Assistant has 1 water plan. Choose yours in the Water step to count water here"
            in result["description_placeholders"]["utilities"])

