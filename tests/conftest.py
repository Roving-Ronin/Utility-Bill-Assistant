"""Fixtures for Utility Bill Assistant tests."""

import pytest

from custom_components.utility_bill_assistant.const import HEATING_VALUES_URL

#: The plan library's Victorian heating value table, cut down (served here: tests never touch the network)
HEATING_ZONES = {"states": {"VIC": {"zones": {
    "21": {"name": "On Site Hv", "household": False, "values": {}},
    "402": {"name": "Murrumbeena", "household": True, "values": {"2026-12-18": 38.71}},
    "50": {"name": "Bairnsdale Non PTS", "household": True, "values": {"2026-12-18": 38.4}},
}}}}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """A real recorder (set up before Home Assistant, as it must be), and custom_components/ allowed to load."""
    yield


@pytest.fixture(autouse=True)
def heating_zones(aioclient_mock):
    """The heating value table, wherever it's read (the gas settings, a zone's daily figures)."""
    aioclient_mock.get(HEATING_VALUES_URL, json=HEATING_ZONES)
    return aioclient_mock
