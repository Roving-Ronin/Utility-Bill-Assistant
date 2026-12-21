"""The Bills card's websocket commands: the bills with their checks and breakdowns, totals and the balance; adding,
editing and deleting for admins only."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.components.recorder.db_schema import Statistics
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import CLIENT_ID, MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.utility_bill_assistant.const import DOMAIN

from .test_comparison import OPTIONS, add_plan, flat_plan
from .test_counting import CHARGE, DISCHARGE, GRID_IN, GRID_OUT, IMPORT, SOLAR, TZ, _energy, _price, local

UTA = "utility_tariff_assistant"
BOUGHT, SOLD = "import:anytime", "export:fit"


async def _setup(hass: HomeAssistant, freezer) -> MockConfigEntry:
    await hass.config.async_set_time_zone(TZ)
    hass.config.currency = "AUD"
    freezer.move_to(local(20, 12, 0))
    h_start, h_end = local(1, 0) - timedelta(days=1), local(20, 12)
    await _energy(hass, GRID_IN, h_start, h_end, {local(2, 8): 2.0}, Statistics)
    await _energy(hass, GRID_OUT, h_start, h_end, {local(2, 10): 1.0}, Statistics)
    await _energy(hass, SOLAR, h_start, h_end, {local(2, 10): 4.0}, Statistics)
    await _energy(hass, CHARGE, h_start, h_end, {local(1, 1): 0.05, local(2, 10): 3.0}, Statistics)
    await _energy(hass, DISCHARGE, h_start, h_end, {local(1, 1): 0.05, local(2, 19): 3.0}, Statistics)
    await _price(hass, IMPORT, {local(2, 8): 0.3}, Statistics)
    await async_wait_recording_done(hass)
    add_plan(hass, "uta_beta_flat", "Beta - Flat", flat_plan("Beta", 0.20, 1.50, 0.10))
    select = er.async_get(hass).async_get_or_create("select", UTA, "active_tariff_active_plan")
    hass.states.async_set(select.entity_id, "Beta - Flat")
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry


async def _token(hass: HomeAssistant, user) -> str:  # noqa: ANN001
    """A token made at the frozen time (one made before it isn't valid yet)."""
    return hass.auth.async_create_access_token(await hass.auth.async_create_refresh_token(user, CLIENT_ID))


async def test_bills_listed_added_edited_and_deleted(
    hass: HomeAssistant, hass_ws_client, hass_admin_user, freezer
) -> None:
    entry = await _setup(hass, freezer)
    client = await hass_ws_client(hass, await _token(hass, hass_admin_user))

    await client.send_json({"id": 1, "type": "utility_bill_assistant/bills"})
    view = (await client.receive_json())["result"]
    assert view["admin"] is True and view["utilities"] == ["electricity"] and view["bills"] == []
    form = view["forms"]["electricity"]
    assert form["plan"] == "Beta - Flat"
    assert {"key": BOUGHT, "label": "Bought: Anytime (20c/kWh)"} in form["fields"]

    # Added line by line, with the account's balance before it
    await client.send_json({"id": 2, "type": "utility_bill_assistant/bill/save", "bill": {
        "start": "2026-12-01", "end": "2026-12-10", "amount": 15.30, "opening_balance": -20,
        "lines": {BOUGHT: 2.5, SOLD: 1}, "note": "December",
    }})
    saved = await client.receive_json()
    assert saved["success"], saved
    bill_id = saved["result"]["id"]
    assert saved["result"]["lines_priced"] == 15.40 and saved["result"]["plan_counted"] == 15.30

    await client.send_json({"id": 3, "type": "utility_bill_assistant/bills"})
    view = (await client.receive_json())["result"]
    bill = view["bills"][0]
    assert bill["lines_detail"]["lines"][0] == {"stream": "import", "period": "anytime", "name": "Anytime",
                                                "kwh": 2.5, "rate": "20c/kWh", "cost": 0.5}
    assert bill["lines_detail"]["supply"] == {"days": 10, "rate": 1.5, "cost": 15.0}
    assert {"key": SOLD, "label": "Sold: FiT (10c/kWh)"} in bill["form_fields"]
    assert view["totals"]["electricity"]["all"] == {"bills": 1, "amount": 15.3, "days": 10, "per_day": 1.53,
                                                    "import_kwh": 2.5, "export_kwh": 1.0}
    assert view["balance"]["electricity"] == {"after_bill": -4.7, "as_of": "2026-12-10", "payments_since": 0,
                                              "balance": -4.7}

    # Edited: the same id, checked again
    await client.send_json({"id": 4, "type": "utility_bill_assistant/bill/save", "bill_id": bill_id, "bill": {
        "start": "2026-12-01", "end": "2026-12-10", "amount": 15.40, "lines": {BOUGHT: 2.5, SOLD: 1},
    }})
    edited = await client.receive_json()
    assert edited["result"]["id"] == bill_id and edited["result"]["lines_difference"] == 0
    assert [i["amount"] for i in entry.runtime_data.invoices] == [15.40]

    # Deleted
    await client.send_json({"id": 5, "type": "utility_bill_assistant/bill/delete", "bill_id": bill_id})
    assert (await client.receive_json())["success"]
    assert entry.runtime_data.invoices == []
    await client.send_json({"id": 6, "type": "utility_bill_assistant/bill/delete", "bill_id": bill_id})
    assert (await client.receive_json())["error"]["code"] == "not_found"

    # A period the plan doesn't have is refused
    await client.send_json({"id": 7, "type": "utility_bill_assistant/bill/save", "bill": {
        "start": "2026-12-01", "end": "2026-12-10", "amount": 1, "lines": {"import:peak": 1},
    }})
    assert (await client.receive_json())["error"]["code"] == "invalid"


async def test_only_admins_change_bills(hass: HomeAssistant, hass_ws_client, hass_read_only_user, freezer) -> None:
    entry = await _setup(hass, freezer)
    client = await hass_ws_client(hass, await _token(hass, hass_read_only_user))
    await client.send_json({"id": 1, "type": "utility_bill_assistant/bills"})
    view = (await client.receive_json())["result"]
    assert view["admin"] is False
    await client.send_json({"id": 2, "type": "utility_bill_assistant/bill/save", "bill": {
        "start": "2026-12-01", "end": "2026-12-10", "amount": 1,
    }})
    reply = await client.receive_json()
    assert reply["success"] is False and reply["error"]["code"] == "unauthorized"
    assert entry.runtime_data.invoices == []


@pytest.mark.parametrize("amount", [-4.87])
async def test_a_credit_is_negative(
    hass: HomeAssistant, hass_ws_client, hass_admin_user, freezer, amount: float
) -> None:
    await _setup(hass, freezer)
    client = await hass_ws_client(hass, await _token(hass, hass_admin_user))
    await client.send_json({"id": 1, "type": "utility_bill_assistant/bill/save", "bill": {
        "start": "2026-12-01", "end": "2026-12-10", "amount": amount, "import_kwh": 2, "export_kwh": 1,
    }})
    saved = (await client.receive_json())["result"]
    assert saved["amount"] == amount and "lines_priced" not in saved
