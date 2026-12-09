"""Bill periods (pure)."""

from datetime import date

from custom_components.utility_bill_assistant.engine.billing import DAYS, READS, BillCycle


def test_monthly_on_a_day() -> None:
    c = BillCycle(day=15)
    assert c.start(date(2026, 12, 10)) == date(2026, 11, 15)
    assert c.start(date(2026, 12, 15)) == date(2026, 12, 15)
    assert c.next_start(date(2026, 11, 15)) == date(2026, 12, 15)
    assert c.previous_start(date(2026, 12, 15)) == date(2026, 11, 15)


def test_monthly_on_the_31st_clamps() -> None:
    c = BillCycle(day=31)
    assert c.start(date(2026, 3, 5)) == date(2026, 2, 28)
    assert c.next_start(date(2026, 2, 28)) == date(2026, 3, 31)


def test_every_28_days() -> None:
    c = BillCycle(mode=DAYS, every=28, anchor=date(2026, 11, 1))
    assert c.start(date(2026, 12, 10)) == date(2026, 11, 29)
    assert c.next_start(date(2026, 11, 29)) == date(2026, 12, 27)
    assert c.previous_start(date(2026, 11, 29)) == date(2026, 11, 1)


def test_meter_reads_and_hand_starts() -> None:
    c = BillCycle(mode=READS, starts=(date(2026, 6, 3), date(2026, 9, 2)))
    assert c.start(date(2026, 12, 10)) == date(2026, 9, 2)
    assert c.next_start(date(2026, 9, 2)) == date(2026, 12, 2)  # the last read's length again
    assert c.previous_start(date(2026, 9, 2)) == date(2026, 6, 3)
    # Monthly with a hand start part-way: it wins until the next scheduled start
    m = BillCycle(day=1, starts=(date(2026, 12, 5),))
    assert m.start(date(2026, 12, 10)) == date(2026, 12, 5)
    assert m.next_start(date(2026, 12, 5)) == date(2027, 1, 1)
