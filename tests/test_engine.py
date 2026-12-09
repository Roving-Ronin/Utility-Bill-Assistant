"""The savings engine on its own (no Home Assistant)."""

from datetime import date, timedelta

import pytest

from custom_components.utility_bill_assistant.engine.savings import Day, Interval, Ledger, payback

PEAK, FEED_IN = 0.50, 0.05


def priced(**kw) -> Interval:
    return Interval(import_price=PEAK, export_price=FEED_IN, **kw)


def test_home_is_what_came_in_less_what_went_out() -> None:
    iv = Interval(grid_in=1.0, grid_out=0.5, solar=2.0, charge=1.0, discharge=0.25)
    assert iv.home == pytest.approx(1.75)
    assert iv.mismatch == 0


def test_meter_timing_never_makes_the_home_negative() -> None:
    iv = Interval(grid_out=0.3, solar=0.1)
    assert iv.home == 0
    assert iv.mismatch == pytest.approx(0.2)


def test_solar_only_evening() -> None:
    """No battery: the battery-less house is the house. Solar saving = what the solar's home use avoided + feed-in."""
    day = Day()
    day.add(priced(grid_in=0.0, grid_out=2.0, solar=3.0))  # 1 kWh used, 2 exported
    assert day.cost_actual == pytest.approx(-2 * FEED_IN)
    assert day.export_earned == pytest.approx(2 * FEED_IN)
    assert day.cost_no_battery == pytest.approx(day.cost_actual)
    assert day.saving_battery == pytest.approx(0)
    assert day.cost_no_solar == pytest.approx(1 * PEAK)
    assert day.saving_solar == pytest.approx(PEAK + 2 * FEED_IN)
    assert day.saving_total == pytest.approx(day.saving_solar)


def test_battery_moves_solar_to_the_evening() -> None:
    day = Day()
    # Midday: 4 kWh of solar, 1 used, 3 into the battery, nothing exported
    day.add(priced(solar=4.0, charge=3.0))
    # Evening: 3 kWh from the battery, no import
    day.add(priced(discharge=3.0))
    assert day.cost_actual == pytest.approx(0)
    # Without the battery: 3 kWh exported at noon, 3 kWh bought in the evening
    assert day.cost_no_battery == pytest.approx(3 * PEAK - 3 * FEED_IN)
    assert day.saving_battery == pytest.approx(3 * PEAK - 3 * FEED_IN)
    # Without either: all 4 kWh bought
    assert day.cost_no_solar == pytest.approx(4 * PEAK)
    assert day.saving_solar == pytest.approx(4 * PEAK - (3 * PEAK - 3 * FEED_IN))
    assert day.saving_total == pytest.approx(day.saving_solar + day.saving_battery)


def test_battery_charged_dear_and_used_cheap_loses_money() -> None:
    day = Day()
    day.add(Interval(grid_in=2.0, charge=2.0, import_price=0.60, export_price=0.0))
    day.add(Interval(discharge=2.0, import_price=0.20, export_price=0.0))
    assert day.saving_battery == pytest.approx(2 * 0.20 - 2 * 0.60)


def test_other_plan_and_supply_charges() -> None:
    """Without solar the household would be on another plan, with its own supply charge."""
    day = Day(supply_actual=1.20, supply_alt=0.90)
    day.add(Interval(grid_in=1.0, solar=2.0, grid_out=1.0, import_price=0.50, export_price=0.05, alt_import_price=0.30))
    assert day.bill_actual == pytest.approx(0.50 - 0.05 + 1.20)
    assert day.bill_no_solar == pytest.approx(2.0 * 0.30 + 0.90)
    assert day.saving_total == pytest.approx(day.bill_no_solar - day.bill_actual)


def test_unpriced_interval_is_counted_apart() -> None:
    day = Day()
    day.add(Interval(grid_in=1.0))
    assert day.unpriced == pytest.approx(1.0)
    assert day.cost_actual == 0
    assert day.home == pytest.approx(1.0)


def test_ledger_round_trips_and_totals() -> None:
    ledger = Ledger()
    ledger.day(date(2026, 12, 1)).add(priced(grid_in=1.0))
    ledger.day(date(2026, 12, 2)).add(priced(grid_in=2.0))
    again = Ledger.from_dict(ledger.as_dict())
    assert again.total().cost_actual == pytest.approx(3 * PEAK)
    assert again.total(start=date(2026, 12, 2)).cost_actual == pytest.approx(2 * PEAK)
    assert again.total(end=date(2026, 12, 1)).cost_actual == pytest.approx(PEAK)
    assert again.first_day() == date(2026, 12, 1)


def _saving_ledger(per_day: float, days: int, start: date) -> Ledger:
    ledger = Ledger()
    for n in range(days):
        ledger.days[date.fromordinal(start.toordinal() + n).isoformat()] = Day(cost_no_solar=per_day)
    return ledger


def test_payback_projection() -> None:
    today = date(2026, 12, 11)
    ledger = _saving_ledger(10.0, 10, date(2026, 12, 1))  # ten days at $10, up to yesterday
    pb = payback(ledger, "solar", cost=1000.0, installed=date(2026, 12, 1), today=today)
    assert pb.saved == pytest.approx(100.0)
    assert pb.per_day == pytest.approx(10.0)
    assert pb.percent == pytest.approx(10.0)
    assert pb.paid_on == date(2027, 3, 11)  # $900 left at $10 a day


def test_payback_needs_a_week_and_counts_from_install() -> None:
    today = date(2026, 12, 11)
    ledger = _saving_ledger(10.0, 10, date(2026, 12, 1))
    pb = payback(ledger, "solar", cost=1000.0, installed=date(2026, 12, 8), today=today, saved_before=50.0)
    assert pb.saved == pytest.approx(50.0 + 30.0)
    assert pb.per_day is None
    assert pb.paid_on is None


def test_paid_for_already() -> None:
    today = date(2026, 12, 11)
    ledger = _saving_ledger(10.0, 10, date(2026, 12, 1))
    pb = payback(ledger, "total", cost=35.0, installed=None, today=today)
    assert pb.paid_on == date(2026, 12, 4)
    assert pb.remaining == 0


def test_export_limit_curtails_without_battery() -> None:
    """A 5 kW limit over an hour: 5 kWh can go out; the battery took 3 kWh the grid couldn't."""
    day = Day()
    day.add(priced(solar=9.0, charge=3.0, grid_out=5.0, export_cap=5.0))  # home 1, 8 spare, 3 into the battery
    day.add(priced(discharge=3.0, export_cap=5.0))
    assert day.curtailed_no_battery == pytest.approx(3.0)
    # Without the battery: 5 exported (3 curtailed, earning nothing), 3 bought in the evening
    assert day.cost_no_battery == pytest.approx(3 * PEAK - 5 * FEED_IN)
    assert day.saving_battery == pytest.approx(day.cost_no_battery - day.cost_actual)
    assert day.cost_actual == pytest.approx(-5 * FEED_IN)
    assert day.saving_battery == pytest.approx(3 * PEAK)


def test_zero_export_limit() -> None:
    iv = Interval(solar=2.0, grid_out=2.0, export_cap=0.0)
    assert iv.without_battery() == (0.0, 0.0, 2.0)


def test_investment_extras_and_payback() -> None:
    ledger = Ledger()
    for n in range(10):
        ledger.day(date(2026, 12, 1 + n)).add_extra("ev", 10.0, 1.5)
    again = Ledger.from_dict(ledger.as_dict())
    assert again.total().extras["ev"] == [pytest.approx(100.0), pytest.approx(15.0)]
    pb = payback(again, "ev", cost=150.0, installed=None, today=date(2026, 12, 11))
    assert pb.saved == pytest.approx(15.0)
    assert pb.per_day == pytest.approx(1.5)
    assert pb.paid_on == date(2026, 12, 11) + timedelta(days=90)
