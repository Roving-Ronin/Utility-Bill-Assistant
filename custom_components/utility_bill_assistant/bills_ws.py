"""The Bills card's websocket commands: every bill entered with its check, breakdown, totals and the account's
balance (`utility_bill_assistant/bills`), and, for admins only, adding, editing and deleting one (`/bill/save`,
`/bill/delete`)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .bill_periods import bill_fields
from .const import DOMAIN, UTILITY_ELECTRICITY, UTILITY_GAS, UTILITY_WATER

if TYPE_CHECKING:
    from homeassistant.components.websocket_api.connection import ActiveConnection

    from .runtime import Runtime

WS_BILLS = f"{DOMAIN}/bills"
WS_SAVE = f"{DOMAIN}/bill/save"
WS_DELETE = f"{DOMAIN}/bill/delete"

#: A gas or water bill's own boxes, as the card shows them (the options forms' labels)
FIGURE_FIELDS = {
    UTILITY_GAS: [
        {"key": "start_read", "label": "Start read (m³)"}, {"key": "end_read", "label": "End read (m³)"},
        {"key": "heating_value", "label": "Heating value (MJ/m³)"},
        {"key": "correction", "label": "Correction factor (pressure)"}, {"key": "usage_mj", "label": "Gas used (MJ)"},
    ],
    UTILITY_WATER: [
        {"key": "start_read", "label": "Start read (kL)"}, {"key": "end_read", "label": "End read (kL)"},
        {"key": "usage_kl", "label": "Water used (kL)"},
    ],
}
#: Electricity's totals, when there's no plan in use to set out its lines
TOTAL_FIELDS = [{"key": "import_kwh", "label": "kWh bought"}, {"key": "export_kwh", "label": "kWh exported"}]


def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_bills)
    websocket_api.async_register_command(hass, ws_save)
    websocket_api.async_register_command(hass, ws_delete)


def _runtime(hass: HomeAssistant) -> Runtime | None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


def _plan_fields(runtime: Runtime, title: str | None) -> tuple[str | None, list[dict[str, str]]]:
    """A compared plan's line boxes (`import:peak` -> its label), by the plan's title."""
    found = runtime.comparison.by_title(title)
    if not found:
        return None, []
    fields = bill_fields(found[1])
    return title, [{"key": f"{stream}:{period}", "label": label} for label, (stream, period, _name) in fields.items()]


def _bill_fields(runtime: Runtime, bill: dict[str, Any]) -> list[dict[str, str]]:
    """An electricity bill's boxes for editing: its plan's when that plan is still compared, else its own lines (the
    check's `periods` rows)."""
    _plan, fields = _plan_fields(runtime, bill.get("plan"))
    if fields:
        return fields
    return [{"key": f"{row['stream']}:{row['period']}",
             "label": f"{'Bought' if row['stream'] == 'import' else 'Sold'}: {row['name']}"}
            for row in bill.get("periods") or []]


def bills_view(hass: HomeAssistant, runtime: Runtime, admin: bool) -> dict[str, Any]:
    """What the card shows: the bills (newest first) with their checks, each utility's totals by year and in all, the
    account's balance, and the forms' boxes."""
    from .invoices import check, utility_of  # noqa: PLC0415
    from .plan_sensors import in_use_title  # noqa: PLC0415
    from .sensor import utilities_shown  # noqa: PLC0415

    utilities = utilities_shown(hass, runtime)
    bills = sorted((check(runtime, i) for i in runtime.invoices), key=lambda b: b["end"], reverse=True)
    for bill in bills:
        if bill["utility"] == UTILITY_ELECTRICITY:
            bill["form_fields"] = _bill_fields(runtime, bill) if bill.get("periods") else TOTAL_FIELDS
    plan, fields = _plan_fields(runtime, in_use_title(runtime))
    return {
        "admin": admin,
        "currency": hass.config.currency,
        "utilities": utilities,
        "bills": bills,
        "totals": {u: _totals([b for b in bills if b["utility"] == u]) for u in utilities},
        "balance": {u: _balance(runtime, [b for b in bills if b["utility"] == u], u, utility_of) for u in utilities},
        "forms": {
            UTILITY_ELECTRICITY: {"plan": plan, "fields": fields or TOTAL_FIELDS},
            UTILITY_GAS: {"fields": FIGURE_FIELDS[UTILITY_GAS]},
            UTILITY_WATER: {"fields": FIGURE_FIELDS[UTILITY_WATER]},
        },
    }


def _totals(bills: list[dict[str, Any]]) -> dict[str, Any]:
    """Bills added up by the year they end in, and in all: how many, the amount, the days, a day's average, the kWh."""
    def add(group: list[dict[str, Any]]) -> dict[str, Any]:
        days = sum(b.get("days") or 0 for b in group)
        amount = round(sum(b["amount"] for b in group), 2)
        return {
            "bills": len(group), "amount": amount, "days": days,
            "per_day": round(amount / days, 2) if days else None,
            "import_kwh": round(sum(b.get("import_kwh") or 0 for b in group), 2),
            "export_kwh": round(sum(b.get("export_kwh") or 0 for b in group), 2),
        }

    years = sorted({b["end"][:4] for b in bills}, reverse=True)
    return {"years": {y: add([b for b in bills if b["end"][:4] == y]) for y in years}, "all": add(bills)}


def _balance(runtime: Runtime, bills: list[dict[str, Any]], utility: str, utility_of: Any) -> dict[str, Any] | None:
    """The account now: the latest bill's balance after it, less payments made since (negative = in credit)."""
    latest = next((b for b in bills if b.get("closing_balance") is not None), None)
    if latest is None:
        return None
    paid = [p for p in runtime.payments
            if p.get("paid") and utility_of(p) == utility and p["due"] > latest["end"]]
    payments = round(sum(float(p["amount"]) for p in paid), 2)
    return {"after_bill": latest["closing_balance"], "as_of": latest["end"], "payments_since": payments,
            "balance": round(latest["closing_balance"] - payments, 2)}


@websocket_api.websocket_command({vol.Required("type"): WS_BILLS})
@callback
def ws_bills(hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]) -> None:
    if (runtime := _runtime(hass)) is None:
        connection.send_error(msg["id"], "not_found", "Utility Bill Assistant is not set up")
        return
    connection.send_result(msg["id"], bills_view(hass, runtime, connection.user.is_admin))


def bill_data(runtime: Runtime, bill: dict[str, Any]) -> dict[str, Any]:
    """The card's form as an add_invoice call: its figures checked, an electricity bill's `lines`
    (`import:peak` -> kWh) set out by the plan it's entered on."""
    from .invoices import ADD_INVOICE  # noqa: PLC0415
    from .plan_sensors import in_use_title  # noqa: PLC0415

    bill = dict(bill)
    lines = {k: v for k, v in (bill.pop("lines", None) or {}).items() if v not in (None, "")}
    title = bill.pop("plan", None) or in_use_title(runtime)
    data = ADD_INVOICE({k: v for k, v in bill.items() if v not in (None, "")})
    if lines and (found := runtime.comparison.by_title(title)):
        fields = bill_fields(found[1])
        names = {(stream, period): name for stream, period, name in fields.values()}
        periods: dict[str, dict[str, Any]] = {}
        for key, kwh in lines.items():
            stream, _, period = key.partition(":")
            if (stream, period) not in names:
                raise HomeAssistantError(f"{title} has no period {key}")
            periods.setdefault(stream, {})[period] = {"name": names[(stream, period)], "kwh": float(kwh)}
        data |= {"periods": periods, "plan_entry": found[0], "plan": title, "plan_data": found[1]}
    return data


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): WS_SAVE, vol.Optional("bill_id"): cv.string, vol.Required("bill"): dict,
})
@websocket_api.async_response
async def ws_save(hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]) -> None:
    from .invoices import async_add_invoice, async_update_invoice  # noqa: PLC0415

    if (runtime := _runtime(hass)) is None:
        connection.send_error(msg["id"], "not_found", "Utility Bill Assistant is not set up")
        return
    try:
        data = bill_data(runtime, msg["bill"])
        if data["end"] < data["start"]:
            raise HomeAssistantError("The bill's end is before its start")
        if bill_id := msg.get("bill_id"):
            checked = await async_update_invoice(hass, runtime, bill_id, data)
        else:
            checked = await async_add_invoice(hass, runtime, data)
    except (vol.Invalid, HomeAssistantError, ValueError) as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], checked)


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): WS_DELETE, vol.Required("bill_id"): cv.string})
@callback
def ws_delete(hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]) -> None:
    from .invoices import remove_invoice  # noqa: PLC0415

    if (runtime := _runtime(hass)) is None:
        connection.send_error(msg["id"], "not_found", "Utility Bill Assistant is not set up")
        return
    try:
        remove_invoice(runtime, msg["bill_id"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "not_found", str(err))
        return
    connection.send_result(msg["id"], {"removed": msg["bill_id"]})

