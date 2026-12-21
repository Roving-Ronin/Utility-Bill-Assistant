"""An electricity bill's form built from the plan in use: a box a period, named and priced as the plan has them."""

from __future__ import annotations

from custom_components.utility_bill_assistant.bill_periods import bill_fields, compare_periods, price_lines, read_fields

#: CovaU SolarMax TOU on Essential Energy, as the library has it (a free window with a daily cap, a capped Super FiT)
SOLARMAX = {
    "supply_charge": {"rate": 2.29999, "unit": "per_day"},
    "import": {"periods": [
        {"id": "offpeak", "name": "Off-peak", "rate": 0.165},
        {"id": "free", "name": "Free", "tiers": [{"up_to_kwh": 50.0, "rate": 0.0}, {"use_period": "shoulder"}],
         "tier_reset": "day"},
        {"id": "peak", "name": "Peak", "rate": 0.45331},
        {"id": "shoulder", "name": "Shoulder", "rate": 0.27478, "default": True},
    ]},
    "export": {"periods": [
        {"id": "super", "name": "Super FiT", "tiers": [{"up_to_kwh": 30.0, "rate": 0.15}, {"use_period": "standard"}],
         "tier_reset": "day"},
        {"id": "standard", "name": "Standard FiT", "rate": 0.05, "default": True},
    ]},
}


def test_a_box_for_each_period_with_its_rates() -> None:
    fields = bill_fields(SOLARMAX)
    assert list(fields) == [
        "Bought: Off-peak (16.5c/kWh)",
        "Bought: Free (0c for the first 50 kWh a day, then Shoulder's rate)",
        "Bought: Peak (45.331c/kWh)",
        "Bought: Shoulder (27.478c/kWh)",
        "Sold: Super FiT (15c for the first 30 kWh a day, then Standard FiT's rate)",
        "Sold: Standard FiT (5c/kWh)",
    ]
    assert fields["Bought: Peak (45.331c/kWh)"] == ("import", "peak", "Peak")
    assert bill_fields(None) == {} and bill_fields({"versions": []}) == {}  # no periods to read: the totals instead


def test_lines_read_and_compared() -> None:
    fields = bill_fields(SOLARMAX)
    # The bill of 11 Nov - 15 Dec 2026: the free window's 76.62 kWh isn't a line (it's $0), so its box is left empty
    periods = read_fields(fields, {
        "Bought: Off-peak (16.5c/kWh)": 1.47, "Bought: Peak (45.331c/kWh)": 0.95,
        "Bought: Shoulder (27.478c/kWh)": 1.69, "Sold: Super FiT (15c for the first 30 kWh a day, then Standard FiT's "
        "rate)": 41.02, "Sold: Standard FiT (5c/kWh)": 1606.9,
    })
    assert set(periods["import"]) == {"offpeak", "peak", "shoulder"}
    rows = compare_periods(periods, {"import": {"peak": 1.0, "free": 76.6}, "export": {"standard": 1606.9}})
    peak = next(r for r in rows if r["period"] == "peak")
    assert peak == {"stream": "import", "period": "peak", "name": "Peak", "bill_kwh": 0.95, "counted_kwh": 1.0,
                    "difference_kwh": -0.05}
    assert next(r for r in rows if r["period"] == "super")["counted_kwh"] == 0.0
    assert all(r["counted_kwh"] is None for r in compare_periods(periods, None))


def test_lines_priced_on_the_plan() -> None:
    """The December bill (35 days, Cr $4.87): its lines on the plan come to what the retailer charged."""
    periods = {
        "import": {"offpeak": {"name": "Off-peak", "kwh": 1.47}, "peak": {"name": "Peak", "kwh": 0.95},
                   "shoulder": {"name": "Shoulder", "kwh": 1.69}},
        "export": {"super": {"name": "Super FiT", "kwh": 41.02}, "standard": {"name": "Standard FiT", "kwh": 1606.9}},
    }
    assert price_lines(SOLARMAX, periods, 35) == -4.87
    # A capped period past its cap: the first step up to 30 kWh a day x the days, then the next period's rate
    over = {"export": {"super": {"name": "Super FiT", "kwh": 40.0}}}
    assert price_lines(SOLARMAX | {"supply_charge": {"rate": 0}}, over, 1) == round(-(30 * 0.15 + 10 * 0.05), 2)
    assert price_lines(SOLARMAX, {"import": {"gone": {"name": "Gone", "kwh": 1}}}, 1) is None


async def test_bill_by_bill(hass, freezer) -> None:  # noqa: ANN001
    """Last Bill's `bills`: each bill before this one that was counted, oldest first; a part-counted one says so."""
    from datetime import date, timedelta
    from types import SimpleNamespace

    from custom_components.utility_bill_assistant.bill_view import last_bill
    from custom_components.utility_bill_assistant.engine.billing import BillCycle
    from custom_components.utility_bill_assistant.engine.savings import Ledger

    await hass.config.async_set_time_zone("Australia/Sydney")
    freezer.move_to("2026-12-20 02:00:00+00:00")
    ledger = Ledger()
    day = date(2026, 10, 15)  # counting began part way through October
    while day < date(2026, 12, 20):
        ledger.day(day).supply_actual = 2.0
        day += timedelta(days=1)
    runtime = SimpleNamespace(hass=hass, ledger=ledger, cycle=lambda: BillCycle(day=1),
                              comparison=SimpleNamespace(by_title=lambda _title: None))
    out = last_bill(runtime)
    assert [(b["period_start"], b["total"], b["whole"]) for b in out["bills"]] == [
        ("2026-10-01", 34.0, False), ("2026-11-01", 60.0, True)]
    assert out["bills"][0]["days_recorded"] == 17 and out["bills"][0]["days_in_period"] == 31
    assert out["bills_per_day"] == {"cost": 2.0, "days": 30}
    assert out["period_start"] == "2026-11-01" and len(out["days"]) == 30
