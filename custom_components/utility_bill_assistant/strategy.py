"""Serves the dashboard as a Lovelace strategy, so adding it needs no YAML.

Adapted from macuistin/ha-utility-tariffs (`strategy.py`, MIT licence, Copyright (c) 2026 macuistin): the script
reaches the page two ways, so a page served before the integration was ready still has it. Home Assistant adds it to
every page, and it's kept as a Lovelace resource (not in YAML mode, where the resource list is written by hand).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.loader import async_get_integration

from . import bills_ws
from .const import DOMAIN
from .dashboard import TEMPLATE_KEY, build_dashboard, entity_ids, load_template

if TYPE_CHECKING:
    from homeassistant.components.websocket_api.connection import ActiveConnection
    from homeassistant.helpers.http import HomeAssistantView

_LOGGER = logging.getLogger(__name__)

WS_TYPE = f"{DOMAIN}/dashboard"
WS_ENTITIES = f"{DOMAIN}/entities"
FRONTEND = Path(__file__).parent / "frontend"
#: Served path → file: the dashboard strategy, the savings card, the plan comparison card, the bills card and the tab strip
SCRIPTS = {
    f"/{DOMAIN}/utility-bill-assistant-strategy.js": FRONTEND / "utility-bill-assistant-strategy.js",
    f"/{DOMAIN}/uba-savings-card.js": FRONTEND / "uba-savings-card.js",
    f"/{DOMAIN}/uba-plan-comparison-card.js": FRONTEND / "uba-plan-comparison-card.js",
    f"/{DOMAIN}/uba-bills-card.js": FRONTEND / "uba-bills-card.js",
    f"/{DOMAIN}/uba-tabs-card.js": FRONTEND / "uba-tabs-card.js",
}
SCRIPT_PATH = next(iter(SCRIPTS))
_REGISTERED = f"{DOMAIN}_strategy_registered"


def script_url(path: str, version: str) -> str:
    """A script's address; the version keeps an old copy out of the browser's cache."""
    return f"{path}?v={version}"


async def async_register_strategy(hass: HomeAssistant) -> None:
    """Add the websocket command and serve the script. Safe to call more than once."""
    if hass.data.get(_REGISTERED):
        return
    hass.data[_REGISTERED] = True
    hass.data[TEMPLATE_KEY] = await hass.async_add_executor_job(load_template)
    websocket_api.async_register_command(hass, ws_dashboard)
    websocket_api.async_register_command(hass, ws_entities)
    bills_ws.async_register(hass)
    if getattr(hass, "http", None) is None:
        return
    version = str((await async_get_integration(hass, DOMAIN)).version)
    try:
        for path, file in SCRIPTS.items():
            hass.http.register_view(_script_view(path, file))
    except RuntimeError as err:
        _LOGGER.warning("Couldn't serve the dashboard scripts: %s", err)
        return
    if "frontend_extra_module_url" in hass.data:
        from homeassistant.components import frontend  # noqa: PLC0415

        for path in SCRIPTS:
            frontend.add_extra_js_url(hass, script_url(path, version))
    await async_sync_resource(hass, version)


@websocket_api.websocket_command({vol.Required("type"): WS_TYPE})
@callback
def ws_dashboard(hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]) -> None:
    config = build_dashboard(hass)
    if config is None:
        connection.send_error(msg["id"], "not_found", "Utility Bill Assistant is not set up")
        return
    connection.send_result(msg["id"], config)


@websocket_api.websocket_command({vol.Required("type"): WS_ENTITIES})
@callback
def ws_entities(hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]) -> None:
    """Our entity IDs by key (`saving_solar_month`, `payback_total`...), for the cards: renamed ones too."""
    entities = entity_ids(hass)
    if not entities:
        connection.send_error(msg["id"], "not_found", "Utility Bill Assistant is not set up")
        return
    connection.send_result(msg["id"], entities)


def _script_view(path: str, file: Path) -> HomeAssistantView:
    from aiohttp import web  # noqa: PLC0415
    from homeassistant.helpers.http import HomeAssistantView  # noqa: PLC0415

    class ScriptView(HomeAssistantView):
        """A script. The browser checks its copy on each load."""

        url = path
        name = f"{DOMAIN}:{file.stem}"
        requires_auth = False

        async def get(self, request: web.Request) -> web.StreamResponse:
            return web.FileResponse(file, headers={"Cache-Control": "no-cache"})

    return ScriptView()


def _resources(hass: HomeAssistant) -> Any:
    """The stored Lovelace resources, or None in YAML mode or before Lovelace is set up."""
    data = hass.data.get("lovelace")
    resources = data.get("resources") if isinstance(data, dict) else getattr(data, "resources", None)
    needed = ("async_get_info", "async_items", "async_create_item", "async_delete_item")
    if resources is None or not all(callable(getattr(resources, n, None)) for n in needed):
        return None
    return resources


def _mine(resources: Any) -> list[dict[str, Any]]:
    return [i for i in resources.async_items() or [] if str(i.get("url", "")).split("?", 1)[0] in SCRIPTS]


async def async_sync_resource(hass: HomeAssistant, version: str) -> None:
    """Keep one Lovelace resource for each script, at this version's address."""
    if (resources := _resources(hass)) is None:
        return
    wanted = {script_url(path, version) for path in SCRIPTS}
    try:
        await resources.async_get_info()
        mine = _mine(resources)
        have = {i.get("url") for i in mine}
        for item in mine:
            if item.get("url") not in wanted:
                await resources.async_delete_item(item["id"])
        for url in sorted(wanted - have):
            await resources.async_create_item({"res_type": "module", "url": url})
    except Exception as err:  # noqa: BLE001 - the page still loads the script without the resource
        _LOGGER.warning("Couldn't keep the dashboard script in the Lovelace resources: %s", err)


async def async_remove_resource(hass: HomeAssistant) -> None:
    """Take the script out of the Lovelace resources when the integration is removed."""
    if (resources := _resources(hass)) is None:
        return
    try:
        await resources.async_get_info()
        for item in _mine(resources):
            await resources.async_delete_item(item["id"])
    except Exception as err:  # noqa: BLE001 - a leftover resource only fails to load
        _LOGGER.warning("Couldn't remove the dashboard script from the resources: %s", err)
