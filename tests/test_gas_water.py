"""Gas and water counted here (Option 1 stage 3): readings, bills, a meter sensor, the totals, the Meter Reading, the
settings steps, and the one-time carry-over from Utility Tariff Assistant's stores."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.utility_bill_assistant.const import DOMAIN

UTA = "utility_tariff_assistant"
FIXTURES = Path(__file__).parent / "fixtures"
OPTIONS = {"grid_in": ["sensor.grid_in"], "import_price": "sensor.price", "supply_fixed": 1.0, "count_from": "2026-12-01"}


def _plan(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def add_uta_plans(hass: HomeAssistant, active_options: dict | None = None) -> dict[str, str]:
    """Utility Tariff Assistant's gas and water plan entries (their pinned plans), and its Active Tariff."""
    gas = MockConfigEntry(domain=UTA, title="ActewAGL - Business Gas", data={"kind": "plan"},
                          options={"plan": _plan("gas_blocks.json")})
    water = MockConfigEntry(domain=UTA, title="Goulburn Mulwaree Council - Residential", data={"kind": "plan"},
                            options={"plan": _plan("water_goulburn.json")})
    for entry in (gas, water):
        entry.add_to_hass(hass)
    if active_options is not None:
        MockConfigEntry(domain=UTA, data={"kind": "active"}, options=active_options).add_to_hass(hass)
    return {"gas": gas.entry_id, "water": water.entry_id}


async def _setup(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS | options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


def _value(hass: HomeAssistant, entity_id: str) -> float:
    return float(hass.states.get(entity_id).state)


async def test_gas_readings_by_hand_and_the_totals(hass: HomeAssistant) -> None:
    """No meter sensor: readings spread the gas over their days, priced on the plan's blocks; the Meter Reading shows
    the last reading and takes a new one."""
    plans = add_uta_plans(hass)
    entry = await _setup(hass, gas_plan=plans["gas"], gas_heating_value=38.66, gas_correction=0.9708)
    today = dt_util.now().date()
    await hass.services.async_call(DOMAIN, "record_meter_reading",
                                   {"utility": "gas", "reading": 1000, "date": today - timedelta(days=10)}, blocking=True)
    reply = await hass.services.async_call(DOMAIN, "record_meter_reading",
                                           {"utility": "gas", "reading": 1020, "date": today}, blocking=True,
                                           return_response=True)
    assert reply["used_m3"] == 20.0
    await hass.async_block_till_done()
    assert _value(hass, "sensor.uba_gas_usage_m3") == pytest.approx(20.0)
    assert _value(hass, "sensor.uba_gas_usage_mj") == pytest.approx(20 * 38.66 * 0.9708, rel=1e-4)
    runtime = entry.runtime_data
    totals = runtime.gas.totals()
    assert _value(hass, "sensor.uba_gas_bill_total") == pytest.approx(round(totals["bill"]["total"], 4))
    assert totals["supply_charge"]["today"] == pytest.approx(1.617)
    assert _value(hass, "sensor.uba_gas_supply_charge_rate") == pytest.approx(1.617)
    assert hass.states.get("sensor.uba_gas_import_price_mj").attributes["heating_value"] == 38.66
    assert hass.states.get("sensor.uba_gas_bill_total").attributes["plan"] == "ActewAGL - Business Gas"
    assert _value(hass, "number.uba_gas_meter_reading") == 1020.0
    # Typing the dial's figure into the Meter Reading records a reading
    await hass.services.async_call("number", "set_value", {"entity_id": "number.uba_gas_meter_reading", "value": 1025},
                                   blocking=True)
    await hass.async_block_till_done()
    assert _value(hass, "sensor.uba_gas_usage_m3") == pytest.approx(25.0)
    with pytest.raises(ServiceValidationError, match="below the last one"):
        await hass.services.async_call(DOMAIN, "record_meter_reading", {"utility": "gas", "reading": 10},
                                       blocking=True)


async def test_a_gas_bill_is_counted_and_checked(hass: HomeAssistant) -> None:
    """A gas bill with its figures: its days take them, the next bill period starts after it, and it's checked against
    what its days come to on the plan; figures that can't be counted keep nothing."""
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications

    plans = add_uta_plans(hass)
    entry = await _setup(hass, gas_plan=plans["gas"])
    today = dt_util.now().date()
    start, end = today - timedelta(days=60), today - timedelta(days=5)
    reply = await hass.services.async_call(
        DOMAIN, "add_invoice",
        {"start": start.isoformat(), "end": end.isoformat(), "amount": 500.0, "utility": "gas",
         "heating_value": 38.66, "correction": 0.9708, "start_read": 100, "end_read": 278},
        blocking=True, return_response=True,
    )
    runtime = entry.runtime_data
    priced = runtime.gas.counter.bill_to(runtime.gas.pricing, start, end)
    assert reply["counted"] == round(priced["usage"] + priced["supply"], 2)
    assert reply["counting"] == "counted" and reply["complete"] is True
    assert reply["priced_parts"]["mj"] == pytest.approx(6680.54, abs=0.01)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.uba_gas_bill_total").attributes["bill_start"] == (end + timedelta(days=1)).isoformat()
    assert _value(hass, "number.uba_gas_meter_reading") == 278.0  # the bill's end read: no meter sensor
    assert any("its plan prices" in n["message"] for n in _async_get_or_create_notifications(hass).values())
    before = len(runtime.invoices)
    with pytest.raises(ServiceValidationError, match="below the start read"):
        await hass.services.async_call(
            DOMAIN, "add_invoice", {"start": start.isoformat(), "end": end.isoformat(), "amount": 1, "utility": "gas",
                                    "heating_value": 38, "correction": 1, "start_read": 10, "end_read": 5},
            blocking=True, return_response=True,
        )
    assert len(runtime.invoices) == before


async def test_a_gas_meter_sensor_is_counted(hass: HomeAssistant) -> None:
    plans = add_uta_plans(hass)
    hass.states.async_set("sensor.gas_meter", "500.0", {"unit_of_measurement": "m³"})
    await _setup(hass, gas_plan=plans["gas"], gas_sensor="sensor.gas_meter")
    for value in ("501.5", "503.0"):
        hass.states.async_set("sensor.gas_meter", value, {"unit_of_measurement": "m³"})
        await hass.async_block_till_done()
    assert _value(hass, "sensor.uba_gas_usage_m3") == pytest.approx(3.0)
    assert hass.states.get("sensor.uba_gas_usage_m3").attributes["today_m3"] == pytest.approx(3.0)
    # Counting began today (nothing carried over)
    assert hass.states.get("sensor.uba_gas_usage_m3").attributes["counter_start_date"] == dt_util.now().date().isoformat()
    # With a meter sensor the Meter Reading lines up with the dial; readings by hand are refused
    await hass.services.async_call("number", "set_value", {"entity_id": "number.uba_gas_meter_reading", "value": 510},
                                   blocking=True)
    await hass.async_block_till_done()
    assert _value(hass, "number.uba_gas_meter_reading") == 510.0
    assert _value(hass, "sensor.uba_gas_usage_m3") == pytest.approx(3.0)
    with pytest.raises(ServiceValidationError, match="sensor is set"):
        await hass.services.async_call(DOMAIN, "record_meter_reading", {"utility": "gas", "reading": 600},
                                       blocking=True)


async def test_water_bill_through_the_form_and_the_fixed_charges(hass: HomeAssistant) -> None:
    plans = add_uta_plans(hass)
    entry = await _setup(hass, water_plan=plans["water"], water_meter_mm=20, water_sewered=True)
    runtime = entry.runtime_data
    # No meter and nothing entered: the fixed charges still add up (water access and sewerage, a day each)
    assert _value(hass, "sensor.uba_water_fixed_charges_rate") == pytest.approx((221 + 864) / 365, rel=1e-3)
    charges = hass.states.get("sensor.uba_water_fixed_charges_total").attributes["charges"]
    assert set(charges) == {"water_access", "sewerage"}
    today = dt_util.now().date()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "add_bill"})
    start, end = today - timedelta(days=91), today - timedelta(days=1)
    figures = await hass.config_entries.options.async_configure(
        result["flow_id"], {"start": start.isoformat(), "end": end.isoformat(), "amount": 400.0, "utility": "water"}
    )
    assert figures["step_id"] == "add_water_bill"
    done = await hass.config_entries.options.async_configure(figures["flow_id"], {"usage_kl": 60})
    assert done["reason"] == "bill_added_counted"
    assert runtime.water.counter.kl_between(start, end) == pytest.approx(60.0)
    assert _value(hass, "sensor.uba_water_usage") == pytest.approx(60.0)  # no meter: the bill is the usage
    # Counting began on setup day, and stays there: a bill reaching back doesn't move it
    assert hass.states.get("sensor.uba_water_usage").attributes["counter_start_date"] == today.isoformat()
    amounts = runtime.water.counter.amounts(runtime.water.counter.parts(runtime.water.pricing, start, end),
                                            "sewerage", runtime.water.pricing)
    assert done["description_placeholders"]["counted"] == f"{amounts['bill']:.2f}"
    # Readings by hand after it count on
    await hass.services.async_call(DOMAIN, "record_meter_reading",
                                   {"utility": "water", "reading": 300, "date": today.isoformat()}, blocking=True)
    assert runtime.water.counter.last_reading == 300


async def test_carried_over_from_utility_tariff_assistant(hass: HomeAssistant, hass_storage) -> None:
    """On first start, UTA's gas store seeds ours (days, bills, the last reading) and its bill periods started."""
    today = dt_util.now().date()
    day = (today - timedelta(days=3)).isoformat()
    hass_storage[f"{UTA}.gas"] = {"version": 1, "minor_version": 1, "key": f"{UTA}.gas", "data": {
        "days": {day: 2.5}, "unit": "m³", "last_reading": 1234.0, "read_date": day, "sensor": None,
        "lifetime": {"m3": 40.0, "mj": 1500.0}, "closed": {},
        "bills": [{"start": "2026-06-01", "end": "2026-08-31", "heating_value": 38.7, "correction": 0.97}],
    }}
    plans = add_uta_plans(hass, active_options={"gas_billing_starts": [(today - timedelta(days=20)).isoformat()]})
    entry = await _setup(hass, gas_plan=plans["gas"])
    counter = entry.runtime_data.gas.counter
    assert counter.days == {date.fromisoformat(day): 2.5} and counter.last_reading == 1234.0
    assert counter.bills[0]["heating_value"] == 38.7 and counter.lifetime["m3"] == 40.0
    assert entry.runtime_data.gas.starts == [(today - timedelta(days=20)).isoformat()]
    assert _value(hass, "number.uba_gas_meter_reading") == 1234.0
    # Counting began on the first day carried over
    assert hass.states.get("sensor.uba_gas_usage_mj").attributes["counter_start_date"] == day


async def test_settings_steps_for_gas_and_water(hass: HomeAssistant) -> None:
    """The settings walk on to Gas and Water when UTA has plans for them, filled from UTA's own gas and water settings;
    a water plan's own settings (meter size, sewer) come after."""
    plans = add_uta_plans(hass, active_options={"gas_active_entry": "x", "gas_heating_value": 38.9,
                                                "water_meter_mm": 25})
    entry = await _setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "settings"})
    for step in ("prices", "energy", "export_limit", "alternative", "installations"):
        assert result["step_id"] == step
        defaults = {"import_price": "sensor.price"} if step == "prices" else {
            "grid_in": ["sensor.grid_in"]} if step == "energy" else {"alt_plan": "same"} if step == "alternative" else {}
        result = await hass.config_entries.options.async_configure(result["flow_id"], defaults)
    assert result["step_id"] == "gas"
    schema = {str(k): k for k in result["data_schema"].schema}
    assert schema["gas_heating_value"].description == {"suggested_value": 38.9}  # from UTA
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"gas_plan": plans["gas"], "gas_billing_mode": "reads", "gas_heating_value": 38.9})
    assert result["step_id"] == "water"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"water_plan": plans["water"], "water_billing_mode": "reads",
                            "water_bill_includes": "sewerage", "water_fixed_billing": "quarterly"})
    assert result["step_id"] == "water_home"
    schema = {str(k): k for k in result["data_schema"].schema}
    assert schema["water_meter_mm"].default() == "25"  # UTA's meter size
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"water_meter_mm": "25", "water_sewered": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    options = entry.options
    assert options["gas_plan"] == plans["gas"] and options["gas_heating_value"] == 38.9
    assert options["water_meter_mm"] == 25 and options["water_sewered"] is False
    assert options["water_fixed_billing"] == "quarterly"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.uba_gas_bill_total") is not None
    assert hass.states.get("sensor.uba_water_bill_total") is not None
    # Not counted here any more: the plan set back to none clears gas's settings
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "settings"})
    for step in ("prices", "energy", "export_limit", "alternative", "installations"):
        defaults = {"import_price": "sensor.price"} if step == "prices" else {
            "grid_in": ["sensor.grid_in"]} if step == "energy" else {"alt_plan": "same"} if step == "alternative" else {}
        result = await hass.config_entries.options.async_configure(result["flow_id"], defaults)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"gas_plan": "none",
                                                                                   "gas_billing_mode": "reads"})
    assert result["step_id"] == "water"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"water_plan": plans["water"], "water_billing_mode": "reads",
                            "water_bill_includes": "sewerage", "water_fixed_billing": "quarterly"})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"water_meter_mm": "25", "water_sewered": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    options = hass.config_entries.async_get_entry(entry.entry_id).options
    assert "gas_plan" not in options and "gas_heating_value" not in options
    assert options["water_plan"] == plans["water"]


def test_manifest_and_requirements_pin_the_same_engine() -> None:
    """Home Assistant installs the manifest's pin; CI requirements_engine.txt's (Dependabot bumps that one: the
    manifest follows in the same PR)."""
    import re

    root = Path(__file__).parents[1]
    pinned = re.search(r"^utility-tariff-engine==(\S+)", (root / "requirements_engine.txt").read_text(), re.M).group(1)
    manifest = json.loads((root / "custom_components" / DOMAIN / "manifest.json").read_text())["requirements"]
    assert [r for r in manifest if r.startswith("utility-tariff-engine")] == [f"utility-tariff-engine=={pinned}"]


async def test_gas_bill_figures_are_kept_to_utility_tariff_assistant_s_limits(hass: HomeAssistant) -> None:
    """A heating value outside 30-45 MJ/m³ or a correction factor outside 0.8-1.2 is refused (a typo: 386.6 for
    38.66), in the action, a CSV row and the forms; the limits are Utility Tariff Assistant's."""
    import voluptuous as vol

    from custom_components.utility_bill_assistant.config_flow import GAS_BILL_FORM, gas_schema
    from custom_components.utility_bill_assistant.invoices import parse_rows

    plans = add_uta_plans(hass)
    entry = await _setup(hass, gas_plan=plans["gas"])
    base = {"start": "2026-09-01", "end": "2026-10-31", "amount": 200, "utility": "gas"}
    for bad in ({"heating_value": 386.6, "correction": 0.97}, {"heating_value": 38.66, "correction": 9.708},
                {"heating_value": 29.9, "correction": 1.0}, {"heating_value": 38.0, "correction": 1.21}):
        with pytest.raises(vol.Invalid):
            await hass.services.async_call(DOMAIN, "add_invoice", base | bad, blocking=True, return_response=True)
    assert entry.runtime_data.invoices == []
    reply = await hass.services.async_call(DOMAIN, "add_invoice", base | {"heating_value": 45, "correction": 0.8},
                                           blocking=True, return_response=True)
    assert reply["counting"] == "counted"  # the limits themselves are allowed
    bills, _, skipped = parse_rows("type,start,end,amount,utility,heating_value,correction\n"
                                   "bill,2026-09-01,2026-10-31,200,gas,386.6,0.97\n")
    assert not bills and "row 2" in skipped[0]
    with pytest.raises(vol.Invalid):
        GAS_BILL_FORM({"heating_value": 386.6})
    with pytest.raises(vol.Invalid):
        gas_schema(hass, {})({"gas_plan": "none", "gas_billing_mode": "reads", "gas_correction": 0.5})
