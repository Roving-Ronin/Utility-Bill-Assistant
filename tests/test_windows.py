"""The cheapest window (pure), and the Best time sensor reading a price forecast."""

from datetime import datetime, timedelta, UTC

import pytest

from custom_components.utility_bill_assistant.engine.windows import cheapest, now_window

UTC = UTC
T0 = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)


def test_cheapest_two_hours() -> None:
    # 30c until 02:00, 10c 02:00-03:00, 20c 03:00-04:00, 40c after (to 06:00)
    points = [(T0, 0.30), (T0 + timedelta(hours=2), 0.10), (T0 + timedelta(hours=3), 0.20),
              (T0 + timedelta(hours=4), 0.40), (T0 + timedelta(hours=5), 0.40)]
    w = cheapest(points, T0 + timedelta(minutes=10), timedelta(hours=2))
    assert w.start == T0 + timedelta(hours=2)
    assert w.price == pytest.approx(0.15)
    assert now_window(points, T0 + timedelta(hours=1), timedelta(hours=2)) == pytest.approx(0.20)


def test_no_window_past_the_forecast() -> None:
    points = [(T0, 0.3), (T0 + timedelta(minutes=30), 0.3)]
    assert cheapest(points, T0, timedelta(hours=2)) is None
    assert cheapest([], T0, timedelta(hours=2)) is None
