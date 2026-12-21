"""Plan comparison (Option 1 stage 4): Utility Tariff Assistant's electricity plans priced on this home's usage, three
ways, from real recorder statistics."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.components.recorder.db_schema import Statistics
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.utility_bill_assistant.const import DOMAIN

from .test_counting import CHARGE, DISCHARGE, GRID_IN, GRID_OUT, IMPORT, SOLAR, TZ, _energy, _price, local

UTA = "utility_tariff_assistant"
OPTIONS = {
    "grid_in": [GRID_IN], "grid_out": [GRID_OUT], "solar": [SOLAR], "battery_charge": [CHARGE],
    "battery_discharge": [DISCHARGE], "import_price": IMPORT, "supply_fixed": 1.0, "count_from": "2026-12-01",
}


def flat_plan(name: str, rate: float, supply: float, feed_in: float) -> dict:
    return {
        "format": "ha_tariff_plan", "version": 1, "country": "AU", "region": "NSW", "retailer": name, "plan": "Flat",
        "effective_from": "2026-07-01", "source": {"type": "manual", "checked": "2026-07-01"}, "currency": "AUD",
        "timezone": TZ, "supply_charge": {"rate": supply, "unit": "per_day"},
        "import": {"periods": [{"id": "anytime", "name": "Anytime", "rate": rate, "default": True}]},
        "export": {"periods": [{"id": "fit", "name": "FiT", "rate": feed_in, "default": True}]},
    }


def add_plan(hass: HomeAssistant, slug: str, title: str, plan: dict) -> MockConfigEntry:
    entry = MockConfigEntry(domain=UTA, data={"kind": "plan", "slug": slug}, title=title, options={"plan": plan})
    entry.add_to_hass(hass)
    return entry


async def test_every_plan_priced_three_ways(hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone(TZ)
    hass.config.currency = "AUD"
    freezer.move_to(local(20, 12, 0))
    # 2 December: 2 kWh bought at 08:00; 4 kWh of solar at 10:00, 3 into the battery and 1 exported; the battery's 3 kWh
    # out at 19:00 (the home: 2, then 0, then 3). 1 December: 0.05 kWh through the battery, so counting starts that day
    h_start, h_end = local(1, 0) - timedelta(days=1), local(20, 12)
    await _energy(hass, GRID_IN, h_start, h_end, {local(2, 8): 2.0}, Statistics)
    await _energy(hass, GRID_OUT, h_start, h_end, {local(2, 10): 1.0}, Statistics)
    await _energy(hass, SOLAR, h_start, h_end, {local(2, 10): 4.0}, Statistics)
    await _energy(hass, CHARGE, h_start, h_end, {local(1, 1): 0.05, local(2, 10): 3.0}, Statistics)
    await _energy(hass, DISCHARGE, h_start, h_end, {local(1, 1): 0.05, local(2, 19): 3.0}, Statistics)
    await _price(hass, IMPORT, {local(2, 8): 0.3}, Statistics)
    await async_wait_recording_done(hass)
    add_plan(hass, "uta_alpha_flat", "Alpha - Flat", flat_plan("Alpha", 0.30, 1.00, 0.05))
    add_plan(hass, "uta_beta_flat", "Beta - Flat", flat_plan("Beta", 0.20, 1.50, 0.10))
    select = er.async_get(hass).async_get_or_create("select", UTA, "active_tariff_active_plan")
    hass.states.async_set(select.entity_id, "Beta - Flat")  # the plan in use
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=OPTIONS)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    # 1-20 December (20 days of supply); as metered: 2 kWh bought, 1 exported
    alpha = hass.states.get("sensor.uba_electricity_alpha_flat_bill_estimate_total")
    assert float(alpha.state) == pytest.approx(20 * 1.00 + 2 * 0.30 - 1 * 0.05)
    assert alpha.attributes["complete"] is True and alpha.attributes["start"] == "2026-12-01"
    # Without the battery: 2 + 3 kWh bought, the 4 kWh of solar exported; without solar or battery: the home's 5 kWh
    assert alpha.attributes["without_battery"] == pytest.approx(20 + 5 * 0.30 - 4 * 0.05)
    assert alpha.attributes["without_solar_or_battery"] == pytest.approx(20 + 5 * 0.30)
    beta = float(hass.states.get("sensor.uba_electricity_beta_flat_bill_estimate_total").state)
    assert beta == pytest.approx(20 * 1.50 + 2 * 0.20 - 1 * 0.10)

    cheapest = hass.states.get("sensor.uba_electricity_cheapest_plan")
    assert cheapest.attributes["cheapest_plan"] == "Alpha - Flat"
    assert float(cheapest.state) == pytest.approx(beta - 20.55)  # what switching would have saved
    assert cheapest.attributes["rank"] == 2 and cheapest.attributes["plans_compared"] == 2
    assert [p["plan"] for p in cheapest.attributes["plans"]] == ["Alpha - Flat", "Beta - Flat"]
    tips = hass.states.get("sensor.uba_electricity_save_money").attributes["tips"]
    assert {"tip": "Alpha - Flat would have cost $9.75 less this bill so far.", "worth": 9.75,
            "per": "this bill"} in tips

    # The This bill page: the bill's lines on the plan in use (Beta: 2 kWh at 0.20, 1 sold at 0.10, $1.50 a day), each
    # day, where it's heading; Bill by bill has no earlier bill yet
    bill = hass.states.get("sensor.uba_electricity_bill").attributes
    rows = {r["line"]: r for r in bill["rows"]}
    assert rows["Anytime"]["paid"] == 0.4 and rows["Feed-in: FiT"]["paid"] == -0.1
    assert rows["Supply charge"]["paid"] == 30.0  # 20 days
    total = rows["Total at your plan's rates"]
    assert total["total"] is True and total["paid"] == 30.3 and total["last"] is None
    assert total["projected"] == pytest.approx(30.3 / 20 * 31, abs=0.02)
    assert bill["period_start"] == "2026-12-01" and bill["days_in_period"] == 31 and bill["days_left"] == 11
    second = next(d for d in bill["days"] if d["date"] == "2026-12-02")
    assert second["lines"] == {"Anytime": 0.4, "Feed-in: FiT": -0.1, "Supply charge": 1.5}
    assert [line["line"] for line in bill["lines"]][0] == "Supply charge"
    last = hass.states.get("sensor.uba_electricity_bill_last_bill").attributes
    assert last["bills"] == [] and last["bills_per_day"] is None
    # ...and the page's cards draw them
    from homeassistant.helpers.template import Template

    from custom_components.utility_bill_assistant.dashboard import build_dashboard

    page = next(v for v in build_dashboard(hass)["views"] if v["title"] == "This bill")
    drawn = " ".join(Template(c["content"], hass).async_render(parse_result=False)
                     for s in page["sections"] for c in s["cards"] if c["type"] == "markdown")
    assert "No day yet" not in drawn and "Anytime" in drawn and "Feed-in" in drawn

    # A bill line by line: a kWh box for each of the plan in use's periods, each checked against what was counted
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "add_bill"})
    labels = {str(k) for k in form["data_schema"].schema}
    assert {"Bought: Anytime (20c/kWh)", "Sold: FiT (10c/kWh)"} <= labels
    assert "import_kwh" not in labels  # the totals come from the lines
    assert "Beta - Flat, the plan in use" in form["description_placeholders"]["plan"]
    done = await hass.config_entries.options.async_configure(form["flow_id"], {
        "start": "2026-12-01", "end": "2026-12-10", "amount": 15.30, "Bought: Anytime (20c/kWh)": 2.5,
        "Sold: FiT (10c/kWh)": 1.0,
    })
    assert done["reason"] == "bill_added"
    assert "Bought Anytime: bill 2.5 kWh, counted 2 kWh (+0.5)" in done["description_placeholders"]["periods"]
    assert "Sold FiT: bill 1 kWh, counted 1 kWh (+0)" in done["description_placeholders"]["periods"]
    # Its lines on Beta (0.20 bought, 0.10 sold, $1.50 a day): 2.5 x 0.2 - 1 x 0.1 + 10 x 1.5; what was counted on Beta
    # over those days: 2 x 0.2 - 1 x 0.1 + 15
    assert "The bill's kWh priced on Beta - Flat: $15.40 (the bill is -0.10" in done["description_placeholders"]["periods"]
    assert "What was counted, priced on Beta - Flat: $15.30 (the bill is +0.00" in done["description_placeholders"]["periods"]
    bill = entry.runtime_data.invoices[-1]
    assert bill["import_kwh"] == 2.5 and bill["export_kwh"] == 1.0 and bill["plan"] == "Beta - Flat"
    assert bill["periods"]["import"]["anytime"] == {"name": "Anytime", "kwh": 2.5}

    # A plan added in Utility Tariff Assistant: priced from the bill's start, its sensors added
    add_plan(hass, "uta_gamma_flat", "Gamma - Flat", flat_plan("Gamma", 0.10, 0.50, 0.00))
    async_fire_time_changed(hass, local(20, 12, 6))
    await hass.async_block_till_done(wait_background_tasks=True)
    gamma = hass.states.get("sensor.uba_electricity_gamma_flat_bill_estimate_total")
    assert float(gamma.state) == pytest.approx(20 * 0.50 + 2 * 0.10)
    assert hass.states.get("sensor.uba_electricity_cheapest_plan").attributes["cheapest_plan"] == "Gamma - Flat"


async def test_every_gas_plan_priced_on_the_gas_counted_here(hass: HomeAssistant) -> None:
    """Gas: each gas plan in Utility Tariff Assistant priced over the days counted here; the cheapest and what
    switching saves against the gas plan in use."""
    import copy  # noqa: PLC0415

    from homeassistant.util import dt as dt_util  # noqa: PLC0415

    from .test_gas_water import _plan, _setup, add_uta_plans  # noqa: PLC0415

    plans = add_uta_plans(hass)
    cheaper = copy.deepcopy(_plan("gas_blocks.json"))
    cheaper["retailer"], cheaper["supply_charge"]["rate"] = "Cheaper", 1.0
    other = MockConfigEntry(domain=UTA, title="Cheaper - Gas", data={"kind": "plan", "slug": "uta_cheaper_gas"},
                            options={"plan": cheaper})
    other.add_to_hass(hass)
    entry = await _setup(hass, gas_plan=plans["gas"])
    today = dt_util.now().date()
    await hass.services.async_call(DOMAIN, "record_meter_reading", {"utility": "gas", "reading": 100,
                                   "date": (today - timedelta(days=10)).isoformat()}, blocking=True)
    await hass.services.async_call(DOMAIN, "record_meter_reading", {"utility": "gas", "reading": 150,
                                   "date": today.isoformat()}, blocking=True)
    await hass.async_block_till_done()
    cheapest = hass.states.get("sensor.uba_gas_cheapest_plan")
    assert cheapest.attributes["cheapest_plan"] == "Cheaper - Gas" and cheapest.attributes["plans_compared"] == 2
    gas = entry.runtime_data.gas
    ours, theirs = (gas.plan_bills()[e]["bill"]["total"] for e in (plans["gas"], other.entry_id))
    assert float(cheapest.state) == pytest.approx(ours - theirs)  # only the supply charge differs
    assert cheapest.attributes["rank"] == 2
    assert float(hass.states.get("sensor.uba_gas_cheaper_gas_bill_estimate_total").state) == pytest.approx(theirs)
