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


async def _setup(hass: HomeAssistant, **kwargs) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS, **kwargs)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def test_gas_and_water_devices(hass: HomeAssistant, hass_ws_client) -> None:
    """With UTA's Gas and Water Tariffs: a device each, linked to UTA's, with its last bill entered and next payment;
    electricity's links to UTA's Electricity Tariff."""
    uta = _uta_with(hass, "active_tariff", "active_gas_tariff", "active_water_tariff")
    entry = await _setup(hass)
    for utility, via in (("electricity", "active_tariff"), ("gas", "active_gas_tariff"),
                         ("water", "active_water_tariff")):
        device = _device(hass, entry, utility)
        assert device is not None and device.name == f"Utility Bill Assistant - {utility.capitalize()}"
        assert device.via_device_id == uta[via]
    assert hass.states.get("sensor.uba_gas_next_payment").state == "unknown"
    for utility in ("electricity", "gas", "water"):  # an icon MDI has (mdi:calendar-cash isn't one: it showed blank)
        assert hass.states.get(f"sensor.uba_{utility}_next_payment").attributes["icon"] == "mdi:calendar"

    # A gas bill is kept, not counted (UTA counts gas); a water payment shows on water's device only
    reply = await hass.services.async_call(
        DOMAIN, "add_invoice", {"start": "2026-09-01", "end": "2026-11-30", "amount": 212.4, "utility": "gas",
                                "import_kwh": 5}, blocking=True, return_response=True,
    )
    assert reply["counted"] is None and reply["complete"] is None and reply["import_kwh"] is None
    await hass.services.async_call(
        DOMAIN, "add_payment", {"due": "2099-01-10", "amount": 95, "utility": "water"}, blocking=True,
    )
    await hass.async_block_till_done()
    assert float(hass.states.get("sensor.uba_gas_last_invoice").state) == pytest.approx(212.4)
    assert hass.states.get("sensor.uba_electricity_last_invoice").state == "unknown"
    assert hass.states.get("sensor.uba_water_next_payment").state == "2099-01-10"
    assert hass.states.get("sensor.uba_electricity_next_payment").state == "unknown"

    # The forms offer the utility; a gas bill says it's kept
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "add_bill"})
    assert "utility" in {str(k) for k in result["data_schema"].schema}
    figures = await hass.config_entries.options.async_configure(
        result["flow_id"], {"start": "2026-12-01", "end": "2026-12-10", "amount": 30, "utility": "gas"}
    )
    assert figures["step_id"] == "add_gas_bill"
    done = await hass.config_entries.options.async_configure(figures["flow_id"], {})  # no factors: kept only
    assert done["type"] is FlowResultType.ABORT and done["reason"] == "bill_kept"
    assert "heating value" in done["description_placeholders"]["why"]

    # The Gas page shows them (UTA's Gas Tariff is there)
    from custom_components.utility_bill_assistant.dashboard import _gas_view

    used = {c.get("entity") for s in _gas_view(hass)["sections"] for c in s["cards"]}
    assert {"sensor.uba_gas_last_invoice", "sensor.uba_gas_next_payment"} <= used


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


def _uta_actions(hass: HomeAssistant, gas_bill: float, water_bill: float) -> list:
    """Stand-ins for Utility Tariff Assistant's enter_gas_bill / enter_water_bill: the calls made, and its responses'
    amounts (UTA's own tests check what it does with them)."""
    import voluptuous as vol
    from homeassistant.core import SupportsResponse
    from homeassistant.exceptions import ServiceValidationError

    calls = []

    async def gas(call):
        if not 30 <= call.data["heating_value"] <= 45:
            raise ServiceValidationError("heating value out of range")
        calls.append(("gas", dict(call.data)))
        return {"start": str(call.data["start"]), "end": str(call.data["end"]), "mj": 4000.0,
                "usage_cost": gas_bill - 60, "supply": 60.0, "bill": gas_bill}

    async def water(call):
        calls.append(("water", dict(call.data)))
        return {"kl": 30.0, "usage_cost": water_bill - 40, "fixed_charges": 40.0, "bill": water_bill}

    hass.services.async_register(UTA, "enter_gas_bill", gas, vol.Schema({}, extra=vol.ALLOW_EXTRA),
                                 SupportsResponse.OPTIONAL)
    hass.services.async_register(UTA, "enter_water_bill", water, vol.Schema({}, extra=vol.ALLOW_EXTRA),
                                 SupportsResponse.OPTIONAL)
    return calls


async def test_gas_and_water_bills_passed_to_utility_tariff_assistant(hass: HomeAssistant) -> None:
    """A gas or water bill with its figures goes to UTA's enter_gas_bill / enter_water_bill, and is checked against
    what UTA prices its days at; a bill UTA refuses isn't kept."""
    _uta_with(hass, "active_tariff", "active_gas_tariff", "active_water_tariff")
    calls = _uta_actions(hass, gas_bill=200.0, water_bill=150.0)
    entry = await _setup(hass)
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications

    reply = await hass.services.async_call(
        DOMAIN, "add_invoice",
        {"start": "2026-09-01", "end": "2026-11-30", "amount": 230.0, "utility": "gas", "heating_value": 38.5,
         "correction": 0.98, "start_read": 1000, "end_read": 1106, "next_read": "2027-02-28"},
        blocking=True, return_response=True,
    )
    kind, sent = calls[-1]
    assert kind == "gas" and sent["heating_value"] == 38.5 and sent["end_read"] == 1106
    assert str(sent["start"]) == "2026-09-01" and str(sent["next_read"]) == "2027-02-28"
    assert reply["counted"] == 200.0 and reply["difference"] == 30.0 and reply["difference_percent"] == 15.0
    assert reply["complete"] is True and reply["uta"] == "sent"
    await hass.async_block_till_done()
    assert any("Utility Tariff Assistant priced" in n["message"]
               for n in _async_get_or_create_notifications(hass).values())  # 15 % off
    assert hass.states.get("sensor.uba_gas_last_invoice").attributes["counted"] == 200.0

    # Not passed on when asked not to
    reply = await hass.services.async_call(
        DOMAIN, "add_invoice", {"start": "2026-12-01", "end": "2026-12-31", "amount": 70, "utility": "gas",
                                "heating_value": 38.5, "correction": 0.98, "send_to_uta": False},
        blocking=True, return_response=True,
    )
    assert reply["counted"] is None and len(calls) == 1

    # Refused by UTA: nothing kept
    before = len(entry.runtime_data.invoices)
    with pytest.raises(Exception, match="out of range"):
        await hass.services.async_call(
            DOMAIN, "add_invoice", {"start": "2026-12-01", "end": "2026-12-31", "amount": 70, "utility": "gas",
                                    "heating_value": 50, "correction": 1.0}, blocking=True, return_response=True,
        )
    assert len(entry.runtime_data.invoices) == before

    # Water through the form: its kL next, then the check
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "add_bill"})
    figures = await hass.config_entries.options.async_configure(
        result["flow_id"], {"start": "2026-10-01", "end": "2026-12-31", "amount": 148.5, "utility": "water"}
    )
    assert figures["step_id"] == "add_water_bill"
    done = await hass.config_entries.options.async_configure(figures["flow_id"], {"usage_kl": 30})
    assert done["reason"] == "bill_added_uta"
    assert done["description_placeholders"] == {"counted": "150.00", "difference": "-1.50", "complete": ""}
    assert calls[-1] == ("water", {"start": calls[-1][1]["start"], "end": calls[-1][1]["end"], "usage_kl": 30})


async def test_reading_a_gas_bill_with_ai(hass: HomeAssistant) -> None:
    """Read a bill with AI, utility gas: it's asked for the gas figures too, and the bill goes on to UTA."""
    from homeassistant.core import SupportsResponse

    _uta_with(hass, "active_tariff", "active_gas_tariff")
    calls = _uta_actions(hass, gas_bill=200.0, water_bill=0)
    asked = []

    async def generate(call):
        asked.append(dict(call.data))
        return {"data": {"start": "2026-09-01", "end": "2026-11-30", "amount": 201.0, "heating_value": 38.6,
                         "correction": 0.97, "start_read": 1000, "end_read": 1106, "account_number": "123"}}

    hass.services.async_register("ai_task", "generate_data", generate, supports_response=SupportsResponse.ONLY)
    await _setup(hass)
    bill = {"media_content_id": "media-source://media_source/local/gas.pdf", "media_content_type": "application/pdf"}
    out = await hass.services.async_call(DOMAIN, "read_bill", {"bill": bill, "add": True, "utility": "gas"},
                                         blocking=True, return_response=True)
    assert {"heating_value", "correction", "start_read", "end_read", "next_read"} <= set(asked[0]["structure"])
    assert "import_kwh" not in asked[0]["structure"] and asked[0]["task_name"] == "Read a gas bill"
    assert calls[-1][1]["heating_value"] == 38.6 and "account_number" not in calls[-1][1]
    assert out["added"]["counted"] == 200.0 and out["added"]["utility"] == "gas"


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
