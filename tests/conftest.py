"""Fixtures for Utility Bill Assistant tests."""

import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """A real recorder (set up before Home Assistant, as it must be), and custom_components/ allowed to load."""
    yield
