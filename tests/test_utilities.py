"""Gas and water devices (bills entered and payments), linked to Utility Tariff Assistant's; instalments moved."""

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.utility_bill_assistant.const import DOMAIN

UTA = "utility_tariff_assistant"
OPTIONS = {"grid_in": ["sensor.grid_in"], "import_price": "sensor.price", "supply_fixed": 1.0, "count_from": "2026-12-01"}


def _uta_with(hass: HomeAssistant, *devices: str) -> dict[str, str]:
    """A Utility Tariff Assistant entry with these devices (active_tariff, active_gas_tariff...), each with its first
    total, as UBA finds them: its device IDs."""
    uta = MockConfigEntry(domain=UTA, data={"kind": "active"})
    uta.add_to_hass(hass)
    out = {}
    for name in devices:
        out[name] = dr.async_get(hass).async_get_or_create(
            config_entry_id=uta.entry_id, identifiers={(UTA, name)}, name=name
        ).id
        key = {"active_gas_tariff": "import_cost_total", "active_water_tariff": "bill_total"}.get(name)
        if key:
            er.async_get(hass).async_get_or_create("sensor", UTA, f"{name}_{key}", config_entry=uta)
    return out


def _device(hass: HomeAssistant, entry: MockConfigEntry, utility: str) -> dr.DeviceEntry | None:
    """One of the entry's devices (the entry's own: identifiers aren't unique across config entries any more)."""
    wanted = (DOMAIN, f"{entry.entry_id}_{utility}")
    return next((d for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
                 if wanted in d.identifiers), None)


async def _setup(hass: HomeAssistant, options: dict | None = None, **kwargs) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=options or OPTIONS, **kwargs)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def test_gas_and_water_devices(hass: HomeAssistant) -> None:
    """Gas and water counted here: a device each, linked to UTA's Gas and Water Tariffs, with its last bill entered and
    next payment; electricity's links to UTA's Electricity Tariff."""
    from tests.test_gas_water import add_uta_plans

    uta = _uta_with(hass, "active_tariff", "active_gas_tariff", "active_water_tariff")
    plans = add_uta_plans(hass)
    entry = await _setup(hass, options=OPTIONS | {"gas_plan": plans["gas"], "water_plan": plans["water"]})
    for utility, via in (("electricity", "active_tariff"), ("gas", "active_gas_tariff"),
                         ("water", "active_water_tariff")):
        device = _device(hass, entry, utility)
        assert device is not None and device.name == utility.capitalize()
        assert device.via_device_id == uta[via]
    assert hass.states.get("sensor.uba_gas_next_payment").state == "unknown"
    for utility in ("electricity", "gas", "water"):  # an icon MDI has (mdi:calendar-cash isn't one: it showed blank)
        assert hass.states.get(f"sensor.uba_{utility}_next_payment").attributes["icon"] == "mdi:calendar"

    # A gas bill without its figures is kept, not counted; a water payment shows on water's device only
    reply = await hass.services.async_call(
        DOMAIN, "add_invoice", {"start": "2026-09-01", "end": "2026-11-30", "amount": 212.4, "utility": "gas",
                                "import_kwh": 5}, blocking=True, return_response=True,
    )
    assert reply["counted"] is None and reply["complete"] is None and reply["import_kwh"] is None
    assert "heating value" in reply["counting"]
    await hass.services.async_call(
        DOMAIN, "add_payment", {"due": "2099-01-10", "amount": 95, "utility": "water"}, blocking=True,
    )
    await hass.async_block_till_done()
    assert float(hass.states.get("sensor.uba_gas_last_invoice").state) == pytest.approx(212.4)
    assert hass.states.get("sensor.uba_electricity_last_invoice").state == "unknown"
    assert hass.states.get("sensor.uba_water_next_payment").state == "2099-01-10"
    assert hass.states.get("sensor.uba_electricity_next_payment").state == "unknown"

    # The forms offer the utility; a gas bill without figures says it's kept
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "add_bill"})
    assert {str(k) for k in result["data_schema"].schema} == {"utility"}  # the utility first, alone
    figures = await hass.config_entries.options.async_configure(result["flow_id"], {"utility": "gas"})
    assert figures["step_id"] == "add_gas_bill"
    fields = {str(k) for k in figures["data_schema"].schema}
    assert {"start_read", "end_read", "heating_value", "correction"} <= fields and "import_kwh" not in fields
    done = await hass.config_entries.options.async_configure(
        figures["flow_id"], {"start": "2026-12-01", "end": "2026-12-10", "amount": 30})
    assert done["type"] is FlowResultType.ABORT and done["reason"] == "bill_kept"
    assert "heating value" in done["description_placeholders"]["why"]

    # The Gas page shows them
    from custom_components.utility_bill_assistant.dashboard import _gas_view

    used = {c.get("entity") for s in _gas_view(hass)["sections"] for c in s["cards"]}
    assert {"sensor.uba_gas_last_invoice", "sensor.uba_gas_next_payment", "sensor.uba_gas_bill_total"} <= used


async def test_electricity_alone(hass: HomeAssistant) -> None:
    """Without Utility Tariff Assistant: the electricity device alone, linked to nothing."""
    entry = await _setup(hass)
    device = _device(hass, entry, "electricity")
    assert device.via_device_id is None
    assert hass.states.get("sensor.uba_water_next_payment") is None


async def test_instalments_become_payments(hass: HomeAssistant, hass_storage) -> None:
    """Saved before v0.1.0b7: instalments load as payments (bills), and Next Instalment's registry entry moves."""
    entry_id = "abc123"
    hass_storage[f"{DOMAIN}.{entry_id}"] = {
        "version": 1, "minor_version": 1, "key": f"{DOMAIN}.{entry_id}",
        "data": {"instalments": [{"id": "i1", "due": "2099-02-01", "amount": 60.0, "note": "plan", "paid": False}]},
    }
    registry = er.async_get(hass)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS, entry_id=entry_id)
    entry.add_to_hass(hass)
    registry.async_get_or_create(
        "sensor", DOMAIN, f"{entry_id}_electricity_next_instalment", config_entry=entry,
        suggested_object_id="uba_electricity_next_instalment",
    )
    assert await hass.config_entries.async_setup(entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_electricity_next_instalment") is None
    state = hass.states.get("sensor.uba_electricity_next_payment")
    assert state.state == "2099-02-01" and state.attributes["note"] == "plan"
    assert hass.states.get("sensor.uba_electricity_next_instalment") is None


def test_selectors_are_valid() -> None:
    """Every selector in services.yaml and in the AI's bill structure is one Home Assistant accepts (hassfest refused a
    0.0001 step: the number selector's smallest is 0.001, else "any")."""
    from pathlib import Path

    import yaml
    from homeassistant.helpers import selector

    from custom_components.utility_bill_assistant.invoices import BILL_STRUCTURE, READS

    services = yaml.safe_load((Path(__file__).parents[1] / "custom_components" / DOMAIN / "services.yaml").read_text())
    for service in services.values():
        for field in (service or {}).get("fields", {}).values():
            if "selector" in field:
                selector.validate_selector(field["selector"])
    for item in {**BILL_STRUCTURE, **READS}.values():
        selector.validate_selector(item["selector"])


async def test_sensors_grouped_on_child_devices(hass: HomeAssistant) -> None:
    """A utility's sensors are grouped: Bills, Savings and Plans are child devices of its main device (only the device
    moves: entity IDs stay). With Utility Tariff Assistant installed, a renamed sensor comes back (its device's link
    to UTA's is by device id: the identifier form is refused when an entity is added again)."""
    from tests.test_gas_water import add_uta_plans

    _uta_with(hass, "active_tariff", "active_gas_tariff")
    plans = add_uta_plans(hass)
    entry = await _setup(hass, options=OPTIONS | {"gas_plan": plans["gas"]})
    devices, entities = dr.async_get(hass), er.async_get(hass)

    def on(entity_id: str) -> str | None:
        device_id = entities.async_get(entity_id).device_id
        return next((d.name for d in [*dr.async_child_entries_for_config_entry(devices, entry.entry_id),
                                      *dr.async_entries_for_config_entry(devices, entry.entry_id)]
                     if d.id == device_id), None)

    main = _device(hass, entry, "electricity")
    children = {c.name: c for c in dr.async_child_entries_for_config_entry(devices, entry.entry_id)}
    assert set(children) == {"Electricity Bill", "Electricity Savings",
                             "Electricity Plans", "Gas Plans"}
    assert children["Electricity Bill"].parent_device_id == main.id
    assert children["Gas Plans"].parent_device_id == _device(hass, entry, "gas").id
    assert on("sensor.uba_electricity_bill_today") == "Electricity Bill"
    assert on("sensor.uba_electricity_export_earned_bill") == "Electricity"
    assert on("sensor.uba_electricity_saving_total_bill") == "Electricity Savings"
    assert on("sensor.uba_electricity_payback_solar") == "Electricity Savings"
    assert on("sensor.uba_electricity_cheapest_plan") == "Electricity Plans"
    assert on("sensor.uba_gas_cheapest_plan") == "Gas Plans"
    assert on("sensor.uba_electricity_bill_estimate") == "Electricity"
    assert on("sensor.uba_gas_bill_total") == "Gas"

    # The full name is the device's name + the entity's own (`has_entity_name`): the names stay as they were
    def full(entity_id: str) -> str:
        return hass.states.get(entity_id).attributes["friendly_name"]

    assert full("sensor.uba_electricity_bill_today") == "Electricity Bill Today"
    assert full("sensor.uba_electricity_bill_without_solar_battery_bill") == (
        "Electricity Bill Without Solar or Battery - This Bill")
    assert full("sensor.uba_electricity_export_earned_today") == "Electricity Feed-in Earned - Today"
    assert full("sensor.uba_electricity_saving_solar_today") == "Electricity Savings Solar - Today"
    assert full("sensor.uba_electricity_payback_solar") == "Electricity Savings Payback Solar"
    assert full("sensor.uba_electricity_bill_without_battery_today") == "Electricity Bill Without Battery - Today"
    assert full("sensor.uba_electricity_payback_total") == "Electricity Savings Payback Solar and Battery"
    assert full("sensor.uba_electricity_cheapest_plan") == "Electricity Plans Cheapest Plan"
    assert full("sensor.uba_electricity_bill_estimate") == "Electricity Bill Estimate"
    assert full("sensor.uba_gas_bill_total") == "Gas Bill - This Bill"
    assert full("sensor.uba_gas_cheapest_plan") == "Gas Plans Cheapest Plan"
    assert full("number.uba_gas_meter_reading") == "Gas Meter Reading"
    assert entities.async_get("sensor.uba_electricity_bill_today").name is None  # not set by hand: its own name shows
    assert entities.async_get("sensor.uba_electricity_bill_today").original_name == "Today"

    entities.async_update_entity("sensor.uba_electricity_bill_estimate", new_entity_id="sensor.my_estimate")
    entities.async_update_entity("sensor.uba_electricity_saving_total_today", new_entity_id="sensor.my_saving")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.my_estimate") is not None
    assert hass.states.get("sensor.my_saving") is not None

    # Gas gone: its device and its Plans group go too
    options = {k: v for k, v in entry.options.items() if not k.startswith("gas_")}
    hass.config_entries.async_update_entry(entry, options=options)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _device(hass, entry, "gas") is None
    assert {c.name for c in dr.async_child_entries_for_config_entry(devices, entry.entry_id)} == {
        "Electricity Bill", "Electricity Savings",
        "Electricity Plans"}


async def test_bill_entity_ids_move(hass: HomeAssistant) -> None:
    """Older installs' sensor.uba_electricity_bill_actual_* move to sensor.uba_electricity_bill_* (same unique ID, so
    history follows); one renamed by hand stays."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for period, object_id in (("today", "uba_electricity_bill_actual_today"), ("bill", "my_bill")):
        registry.async_get_or_create("sensor", DOMAIN, f"{entry.entry_id}_electricity_bill_actual_{period}",
                                     suggested_object_id=object_id, config_entry=entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_electricity_bill_actual_today") == (
        "sensor.uba_electricity_bill_today")
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_electricity_bill_actual_bill") == (
        "sensor.my_bill")
    assert hass.states.get("sensor.uba_electricity_bill_today") is not None
    assert hass.states.get("sensor.uba_electricity_bill_actual_today") is None


async def test_this_bill_entity_id(hass: HomeAssistant) -> None:
    """This Bill's Bill is sensor.uba_electricity_bill, moved from either earlier default (…_bill_actual_bill, then
    v0.1.0b12's …_bill_bill)."""
    for old in ("uba_electricity_bill_actual_bill", "uba_electricity_bill_bill"):
        entry = MockConfigEntry(domain=DOMAIN, options=OPTIONS)
        entry.add_to_hass(hass)
        registry = er.async_get(hass)
        registry.async_get_or_create("sensor", DOMAIN, f"{entry.entry_id}_electricity_bill_actual_bill",
                                     suggested_object_id=old, config_entry=entry)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_electricity_bill_actual_bill") == (
            "sensor.uba_electricity_bill")
        assert hass.states.get("sensor.uba_electricity_bill").attributes["friendly_name"] == "Electricity Bill This Bill"
        assert hass.states.get("sensor.uba_electricity_bill_today") is not None
        assert await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
