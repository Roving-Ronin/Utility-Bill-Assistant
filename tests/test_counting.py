"""Counting from real recorder statistics (a real test Home Assistant and recorder, no mocks)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.db_schema import Statistics, StatisticsShortTerm
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.utility_bill_assistant.const import DOMAIN

TZ = "Australia/Sydney"
GRID_IN, GRID_OUT, SOLAR = "sensor.grid_in", "sensor.grid_out", "sensor.solar"
CHARGE, DISCHARGE = "sensor.batt_in", "sensor.batt_out"
IMPORT, EXPORT, ALT = "sensor.import_price", "sensor.export_price", "sensor.alt_price"

OPTIONS = {
    "grid_in": [GRID_IN],
    "grid_out": [GRID_OUT],
    "solar": [SOLAR],
    "battery_charge": [CHARGE],
    "battery_discharge": [DISCHARGE],
    "import_price": IMPORT,
    "export_price": EXPORT,
    "supply_fixed": 1.2,
    "alt_plan": "sensors",
    "alt_import_price": ALT,
    "alt_supply_fixed": 0.9,
    "count_from": "2026-12-01",
    "solar_cost": 5000,
    "solar_installed": "2026-12-01",
}


def local(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=dt_util.get_time_zone(TZ))


async def _energy(hass: HomeAssistant, sid: str, start: datetime, end: datetime, used: dict[datetime, float], table):
    """A running total from `start` to `end` with `used` kWh in the intervals given."""
    step = timedelta(hours=1) if table is Statistics else timedelta(minutes=5)
    meta = {
        "has_mean": False,
        "mean_type": StatisticMeanType.NONE,
        "has_sum": True,
        "name": sid,
        "source": "recorder",
        "statistic_id": sid,
        "unit_class": "energy",
        "unit_of_measurement": "kWh",
    }
    rows, total, t = [], 0.0, start
    while t < end:
        total += used.get(t, 0.0)
        rows.append({"start": t.astimezone(dt_util.UTC), "state": total, "sum": total})
        t += step
    get_instance(hass).async_import_statistics(meta, rows, table)


async def _price(hass: HomeAssistant, sid: str, prices: dict[datetime, float], table):
    meta = {
        "has_mean": True,
        "mean_type": StatisticMeanType.ARITHMETIC,
        "has_sum": False,
        "name": sid,
        "source": "recorder",
        "statistic_id": sid,
        "unit_class": None,
        "unit_of_measurement": "AUD/kWh",
    }
    rows = [{"start": t.astimezone(dt_util.UTC), "mean": v, "min": v, "max": v} for t, v in sorted(prices.items())]
    get_instance(hass).async_import_statistics(meta, rows, table)


@pytest.fixture
async def setup(hass: HomeAssistant, freezer):
    await hass.config.async_set_time_zone(TZ)
    hass.config.currency = "AUD"
    freezer.move_to(local(20, 12, 0))

    async def go(extra_live: bool = False, options: dict | None = None):
        # A sunny day on 2 December: 4 kWh of solar at 10:00 (1 used, 3 into the battery), 3 out at 19:00
        h_start, h_end = local(1, 0) - timedelta(days=1), local(20, 12)
        await _energy(hass, SOLAR, h_start, h_end, {local(2, 10): 4.0}, Statistics)
        await _energy(hass, CHARGE, h_start, h_end, {local(1, 1): 0.05, local(2, 10): 3.0}, Statistics)
        await _energy(hass, DISCHARGE, h_start, h_end, {local(1, 1): 0.05, local(2, 19): 3.0}, Statistics)
        await _energy(hass, GRID_IN, h_start, h_end, {}, Statistics)
        await _energy(hass, GRID_OUT, h_start, h_end, {}, Statistics)
        hours = {local(2, 10): None, local(2, 19): None}
        await _price(hass, IMPORT, {t: 0.5 for t in hours}, Statistics)
        await _price(hass, EXPORT, {t: 0.05 for t in hours}, Statistics)
        await _price(hass, ALT, {t: 0.3 for t in hours}, Statistics)
        if extra_live:
            # Today, 10:00-10:05: 0.1 kWh imported at 40c
            s_start, s_end = local(20, 9), local(20, 11)
            await _energy(hass, GRID_IN, s_start, s_end, {local(20, 10): 0.1}, StatisticsShortTerm)
            for sid in (GRID_OUT, SOLAR, CHARGE, DISCHARGE):
                await _energy(hass, sid, s_start, s_end, {}, StatisticsShortTerm)
            await _price(hass, IMPORT, {local(20, 10): 0.4}, StatisticsShortTerm)
        await async_wait_recording_done(hass)
        entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, options=options or OPTIONS)
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        return entry

    return go


def value(hass: HomeAssistant, entity_id: str) -> float:
    return float(hass.states.get(entity_id).state)


async def test_backfill_prices_the_three_ways(hass: HomeAssistant, setup) -> None:
    await setup()
    days = 20  # 1 to 20 December, each with its supply charge
    # Actual: no energy bought or sold, so the bill is the supply charge
    assert value(hass, "sensor.uba_electricity_bill_lifetime") == pytest.approx(1.2 * days)
    # Without the battery: 3 kWh exported at 10:00 (5c), 3 bought at 19:00 (50c)
    assert value(hass, "sensor.uba_electricity_saving_battery_lifetime") == pytest.approx(3 * 0.5 - 3 * 0.05)
    # Without either, on the other plan: 4 kWh at 30c and its own supply charge
    no_solar = 4 * 0.3 + 0.9 * days
    assert value(hass, "sensor.uba_electricity_bill_without_solar_battery_lifetime") == pytest.approx(no_solar)
    assert value(hass, "sensor.uba_electricity_saving_total_lifetime") == pytest.approx(no_solar - 1.2 * days)
    assert value(hass, "sensor.uba_electricity_saving_solar_lifetime") == pytest.approx(
        no_solar - (1.35 + 1.2 * days)
    )
    bill = hass.states.get("sensor.uba_electricity_bill_lifetime")
    assert bill.attributes["solar_kwh"] == pytest.approx(4.0)
    assert bill.attributes["home_kwh"] == pytest.approx(4.0)
    assert bill.attributes["counting_from"] == "2026-12-01"
    assert bill.attributes["unit_of_measurement"] == "AUD"
    payback = hass.states.get("sensor.uba_electricity_payback_solar")
    assert payback.attributes["cost"] == 5000


async def test_live_five_minutes(hass: HomeAssistant, setup) -> None:
    await setup(extra_live=True)
    # Today: 0.1 kWh at 40c, plus today's supply charge
    assert value(hass, "sensor.uba_electricity_bill_today") == pytest.approx(0.04 + 1.2)
    assert value(hass, "sensor.uba_electricity_bill_month") == pytest.approx(0.04 + 1.2 * 20)


async def test_export_limit_makes_the_battery_worth_more(hass: HomeAssistant, setup) -> None:
    """With a 2 kW limit, 3 kWh spare at 10:00 can't all go out without the battery: 1 kWh is curtailed."""
    OPTIONS["export_limit_fixed"] = 2
    try:
        await setup()
    finally:
        del OPTIONS["export_limit_fixed"]
    # Without the battery: 2 kWh exported (5c), 3 bought at 19:00 (50c)
    assert value(hass, "sensor.uba_electricity_saving_battery_lifetime") == pytest.approx(3 * 0.5 - 2 * 0.05)


async def test_export_limit_from_an_entity(hass: HomeAssistant, setup) -> None:
    """A limit entity in W: before its history, its value now is used."""
    hass.states.async_set("number.export_limit", "2000", {"unit_of_measurement": "W"})
    OPTIONS["export_limit"] = "number.export_limit"
    try:
        await setup()
    finally:
        del OPTIONS["export_limit"]
    assert value(hass, "sensor.uba_electricity_saving_battery_lifetime") == pytest.approx(3 * 0.5 - 2 * 0.05)


async def test_restart_carries_on_without_counting_twice(hass: HomeAssistant, setup) -> None:
    entry = await setup()
    before = value(hass, "sensor.uba_electricity_bill_lifetime")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert value(hass, "sensor.uba_electricity_bill_lifetime") == pytest.approx(before)


async def test_recalculate_gives_the_same(hass: HomeAssistant, setup) -> None:
    await setup()
    before = value(hass, "sensor.uba_electricity_saving_total_lifetime")
    await hass.services.async_call(DOMAIN, "recalculate", blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert value(hass, "sensor.uba_electricity_saving_total_lifetime") == pytest.approx(before)


async def test_solar_as_inverter_output(hass: HomeAssistant, setup) -> None:
    """Huawei-style: the solar sensor counts battery discharge and misses charge. The same day, recorded that way,
    gives the same figures once solar = output + charge - discharge."""
    OPTIONS["solar_includes_battery"] = True
    try:
        # Output at 10:00 = 4 solar - 3 charged = 1; at 19:00 = 3 discharged
        await _energy(
            hass, "sensor.solar_out", local(1, 0) - timedelta(days=1), local(20, 12),
            {local(2, 10): 1.0, local(2, 19): 3.0}, Statistics,
        )
        OPTIONS["solar"] = ["sensor.solar_out"]
        await setup()
    finally:
        del OPTIONS["solar_includes_battery"]
        OPTIONS["solar"] = [SOLAR]
    bill = hass.states.get("sensor.uba_electricity_bill_lifetime")
    assert bill.attributes["solar_kwh"] == pytest.approx(4.0)
    assert value(hass, "sensor.uba_electricity_saving_battery_lifetime") == pytest.approx(3 * 0.5 - 3 * 0.05)


async def test_bill_periods_estimate_and_forecast(hass: HomeAssistant, setup) -> None:
    """Monthly from the 15th (no Utility Tariff Assistant): this bill is 15 to 20 December, the last 15 November to
    14 December (counted from the 1st)."""
    OPTIONS["bill_day"] = 15
    try:
        await setup()
    finally:
        del OPTIONS["bill_day"]
    bill = hass.states.get("sensor.uba_electricity_bill")
    assert bill.attributes["start"] == "2026-12-15"
    assert float(bill.state) == pytest.approx(1.2 * 6)
    last = hass.states.get("sensor.uba_electricity_bill_last_bill")
    assert last.attributes["start"] == "2026-11-15"
    assert float(last.state) == pytest.approx(1.2 * 14)  # 1 to 14 December counted
    est = hass.states.get("sensor.uba_electricity_bill_estimate")
    assert est.attributes["end"] == "2027-01-14"
    assert est.attributes["days"] == 31
    # 7.2 so far over 5.5 days (noon on the 6th day), carried to 31
    assert float(est.state) == pytest.approx(1.2 * 6 / 5.5 * 31, rel=1e-3)
    year = hass.states.get("sensor.uba_electricity_year_forecast")
    assert year.attributes["days_left"] == 12
    eff = hass.states.get("sensor.uba_electricity_average_rate")
    assert eff.state == "unknown"  # no home use this bill


async def test_eta_billing_settings_are_used(hass: HomeAssistant, setup) -> None:
    """Utility Tariff Assistant's Active Tariff bills every 28 days from 1 November: 29 Nov to 26 Dec."""
    MockConfigEntry(
        domain="utility_tariff_assistant", data={"kind": "active"},
        options={"billing_mode": "days", "billing_every": 28, "billing_anchor": "2026-11-01"},
    ).add_to_hass(hass)
    await setup()
    bill = hass.states.get("sensor.uba_electricity_bill")
    assert bill.attributes["start"] == "2026-11-29"
    est = hass.states.get("sensor.uba_electricity_bill_estimate")
    assert est.attributes["end"] == "2026-12-26"


async def test_eta_next_meter_read_starts_a_bill(hass: HomeAssistant, setup) -> None:
    """UTA's next scheduled meter read: the next bill period starts the day after it, as UTA counts it."""
    MockConfigEntry(
        domain="utility_tariff_assistant", data={"kind": "active"},
        options={"billing_mode": "reads", "billing_starts": ["2026-11-20"], "billing_next_read": "2027-01-10"},
    ).add_to_hass(hass)
    await setup()
    bill = hass.states.get("sensor.uba_electricity_bill")
    assert bill.attributes["start"] == "2026-11-20"
    est = hass.states.get("sensor.uba_electricity_bill_estimate")
    assert est.attributes["end"] == "2027-01-10"  # the read's day ends this bill


async def test_eta_next_meter_read_passed(hass: HomeAssistant, setup) -> None:
    """A next read already passed started this bill the day after it (never written into UTA's starts)."""
    MockConfigEntry(
        domain="utility_tariff_assistant", data={"kind": "active"},
        options={"billing_mode": "reads", "billing_starts": ["2026-11-20"], "billing_next_read": "2026-12-01"},
    ).add_to_hass(hass)
    await setup()
    assert hass.states.get("sensor.uba_electricity_bill").attributes["start"] == "2026-12-02"
    assert hass.states.get("sensor.uba_electricity_bill_last_bill").attributes["start"] == "2026-11-20"


async def test_bills_entered_payments_and_csv(hass: HomeAssistant, setup, tmp_path) -> None:
    await setup()
    # 1 to 10 December was counted at the supply charge alone: 12.00. A bill of 14.50 is 2.50 (20.8 %) over.
    reply = await hass.services.async_call(
        DOMAIN, "add_invoice", {"start": "2026-12-01", "end": "2026-12-10", "amount": 14.5},
        blocking=True, return_response=True,
    )
    assert reply["counted"] == pytest.approx(12.0)
    assert reply["difference"] == pytest.approx(2.5)
    assert reply["complete"] is True
    await hass.async_block_till_done()
    from homeassistant.components.persistent_notification import _async_get_or_create_notifications

    assert any("doesn't match" in n["title"] for n in _async_get_or_create_notifications(hass).values())
    last = hass.states.get("sensor.uba_electricity_last_invoice")
    assert float(last.state) == pytest.approx(14.5)
    assert last.attributes["difference_percent"] == pytest.approx(20.8)
    # A bill before counting began is "part counted"
    reply = await hass.services.async_call(
        DOMAIN, "add_invoice", {"start": "2026-11-20", "end": "2026-12-01", "amount": 20},
        blocking=True, return_response=True,
    )
    assert reply["complete"] is False

    item = await hass.services.async_call(
        DOMAIN, "add_payment", {"due": "2026-12-22", "amount": 150, "kind": "regular"},
        blocking=True, return_response=True,
    )
    await hass.async_block_till_done()
    nxt = hass.states.get("sensor.uba_electricity_next_payment")
    assert nxt.state == "2026-12-22"
    assert nxt.attributes["kind"] == "regular" and nxt.attributes["utility"] == "electricity"
    await hass.services.async_call(DOMAIN, "payment_made", {"id": item["id"]}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.uba_electricity_next_payment").state == "unknown"
    # No gas here (Utility Tariff Assistant has no Gas Tariff): a gas bill is refused, and there's no gas device
    with pytest.raises(Exception, match="no gas here"):
        await hass.services.async_call(
            DOMAIN, "add_invoice", {"start": "2026-12-01", "end": "2026-12-10", "amount": 80, "utility": "gas"},
            blocking=True, return_response=True,
        )
    assert hass.states.get("sensor.uba_gas_last_invoice") is None

    hass.config.config_dir = str(tmp_path)
    out = await hass.services.async_call(DOMAIN, "export_csv", {"year": 2026}, blocking=True, return_response=True)
    text = (tmp_path / "utility_bill_assistant" / "utility-bill-assistant-2026.csv").read_text()
    assert out["rows"] == 20  # 1 to 20 December
    assert "2026-12-02" in text and text.splitlines()[0].startswith("date,home_kwh")
    assert text.splitlines()[0].endswith(",unpriced_kwh,note")
    rows = {line.split(",")[0]: line for line in text.splitlines()[1:]}
    assert rows["2026-12-03"].endswith(",no energy")  # only the supply charge
    assert rows["2026-12-02"].endswith(",0.0,")  # priced: no note



async def test_counting_starts_at_the_first_day_with_energy(hass: HomeAssistant, setup) -> None:
    """A start before the energy statistics (an install date, count from) moves up to the first day with energy:
    days before it would only add supply charges."""
    await setup(options={**OPTIONS, "count_from": "2026-11-01", "solar_installed": "2026-11-01"})
    bill = hass.states.get("sensor.uba_electricity_bill_lifetime")
    assert bill.attributes["counting_from"] == "2026-12-01"
    assert float(bill.state) == pytest.approx(1.2 * 20)


def test_day_notes() -> None:
    from custom_components.utility_bill_assistant.engine.savings import Day, Interval
    from custom_components.utility_bill_assistant.invoices import day_note

    assert day_note(Day()) == "no energy"
    unpriced = Day()
    unpriced.add(Interval(grid_in=1.0, grid_out=0, solar=0, charge=0, discharge=0, import_price=None))
    assert day_note(unpriced) == "no prices"
    part = Day()
    part.add(Interval(grid_in=1.0, grid_out=0, solar=0, charge=0, discharge=0, import_price=None))
    part.add(Interval(grid_in=1.0, grid_out=0, solar=0, charge=0, discharge=0, import_price=0.3))
    assert day_note(part) == "some unpriced"
    part.unpriced = 0
    assert day_note(part) == ""


async def test_import_csv(hass: HomeAssistant, setup, tmp_path) -> None:
    await setup()
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "bills.csv").write_text(
        "type,start,end,amount,due,kind,note\n"
        "bill,2026-12-01,2026-12-10,12.00,,,first\n"
        "payment,,,50,2027-01-05,Instalment,plan\n"
        "bill,2026-12-10,,5,,,no end\n"
        "rent,,,1,,,?\n"
    )
    out = await hass.services.async_call(
        DOMAIN, "import_csv", {"file": "bills.csv"}, blocking=True, return_response=True
    )
    assert len(out["bills"]) == 1 and out["bills"][0]["difference"] == pytest.approx(0)
    assert [p["kind"] for p in out["payments"]] == ["instalment"]
    assert len(out["skipped"]) == 2
    with pytest.raises(Exception, match="inside the config folder"):
        await hass.services.async_call(DOMAIN, "import_csv", {"file": "/etc/passwd"}, blocking=True, return_response=True)


async def test_an_ev_instead_of_petrol(hass: HomeAssistant, setup) -> None:
    """10 kWh into the car at 19:00 on 2 December (bought at 50c): each kWh replaced 91c of petrol."""
    await _energy(hass, "sensor.ev", local(1, 0) - timedelta(days=1), local(20, 12), {local(2, 19): 10.0}, Statistics)
    OPTIONS["investments"] = [{"id": "ev1", "name": "Tesla", "sensor": "sensor.ev", "replaced_per_kwh": 0.91,
                               "cost": 20, "installed": "2026-12-01"}]
    try:
        await setup()
    finally:
        del OPTIONS["investments"]
    pb = hass.states.get("sensor.uba_tesla_payback")
    assert pb.attributes["kwh"] == pytest.approx(10.0)
    assert pb.attributes["saved"] == pytest.approx(10 * (0.91 - 0.5))
    assert float(pb.state) == pytest.approx(100 * 4.1 / 20)


async def test_read_a_bill_with_ai(hass: HomeAssistant, setup) -> None:
    """The AI Task's reading becomes a bill (an AI Task entity stands in: a real service with a fixed answer)."""
    from homeassistant.core import SupportsResponse

    await setup()
    asked = {}

    async def generate(call):
        asked.update(call.data)
        return {"data": {"start": "2026-12-01", "end": "2026-12-10", "amount": 12.5, "import_kwh": 0,
                         "retailer": "CovaU", "estimated_read": True}}

    hass.services.async_register("ai_task", "generate_data", generate, supports_response=SupportsResponse.ONLY)
    bill = {"media_content_id": "media-source://media_source/local/bill.pdf", "media_content_type": "application/pdf"}
    out = await hass.services.async_call(DOMAIN, "read_bill", {"bill": bill, "add": True}, blocking=True,
                                         return_response=True)
    assert asked["attachments"] == [bill]
    assert out["read"]["retailer"] == "CovaU"
    assert out["added"]["counted"] == pytest.approx(12.0)
    assert out["added"]["note"] == "read by AI (estimated read)"
