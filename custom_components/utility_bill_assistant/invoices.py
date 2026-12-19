"""Your actual bills (invoices) checked against what was counted, bill payments, the CSV export and notifications.

Bills and payments are kept per utility (`utility`: electricity, gas, water; absent = electricity). Only electricity
bills are checked against a count (UBA's own ledger); gas and water bills are kept and shown (Utility Tariff Assistant
counts gas and water: enter the bill there to reprice its days).

After Utility Costs' invoices and instalments (kakaki/ha-utility-costs, MIT licence, Copyright (c) 2026 Krzysztof
(kakaki)): each invoice is compared with what the meters recorded over exactly its period. Written for this
integration's own ledger and actions; no code copied.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PAYMENT_KINDS, UTILITIES, UTILITY_ELECTRICITY
from .sources import uta_has

if TYPE_CHECKING:
    from .runtime import Runtime

#: An invoice this far from the counted bill raises a notification
DIFFERENCE_NOTIFY = 0.10
#: Payment reminders this many days before they're due
REMIND_DAYS = 3
UTILITY = vol.In(UTILITIES)

ADD_INVOICE = vol.Schema(
    {
        vol.Required("start"): cv.date,
        vol.Required("end"): cv.date,
        vol.Required("amount"): vol.Coerce(float),
        vol.Optional("import_kwh"): vol.Coerce(float),
        vol.Optional("export_kwh"): vol.Coerce(float),
        vol.Optional("note", default=""): cv.string,
        vol.Optional("utility", default=UTILITY_ELECTRICITY): UTILITY,
    }
)
ADD_PAYMENT = vol.Schema(
    {
        vol.Required("due"): cv.date,
        vol.Required("amount"): vol.Coerce(float),
        vol.Optional("kind", default="bill"): vol.In(PAYMENT_KINDS),
        vol.Optional("utility", default=UTILITY_ELECTRICITY): UTILITY,
        vol.Optional("note", default=""): cv.string,
    }
)
BY_ID = vol.Schema({vol.Required("id"): cv.string})
EXPORT = vol.Schema({vol.Optional("year"): vol.Coerce(int)})


def utility_of(item: dict[str, Any]) -> str:
    """A bill's or payment's utility (saved before gas and water: electricity)."""
    return item.get("utility") or UTILITY_ELECTRICITY


def _check_utility(runtime: Runtime, utility: str) -> None:
    """Gas and water bills and payments go on their device, which is there when Utility Tariff Assistant prices that
    utility (or something was entered for it before)."""
    entered = any(utility_of(i) == utility for i in [*runtime.invoices, *runtime.payments])
    if not (utility == UTILITY_ELECTRICITY or entered or uta_has(runtime.hass, utility)):
        raise ServiceValidationError(
            f"There's no {utility} here yet: set up its tariff in Utility Tariff Assistant first"
        )


def check(runtime: Runtime, invoice: dict[str, Any]) -> dict[str, Any]:
    """An invoice beside what was counted for exactly its days: the difference, and whether every day was counted.
    Gas and water bills aren't counted here (Utility Tariff Assistant counts them): their figures are None."""
    start, end = date.fromisoformat(invoice["start"]), date.fromisoformat(invoice["end"])
    days = (end - start).days + 1
    if utility_of(invoice) != UTILITY_ELECTRICITY:
        return dict(invoice) | {"utility": utility_of(invoice), "counted": None, "difference": None,
                                "difference_percent": None, "days": days, "complete": None}
    counted = runtime.ledger.total(start=start, end=end)
    covered = sum(1 for k in runtime.ledger.days if start.isoformat() <= k <= end.isoformat())
    out = dict(invoice) | {"utility": UTILITY_ELECTRICITY}
    out |= {
        "counted": round(counted.bill_actual, 2),
        "difference": round(invoice["amount"] - counted.bill_actual, 2),
        "difference_percent": (
            round(100 * (invoice["amount"] - counted.bill_actual) / counted.bill_actual, 1)
            if counted.bill_actual > 0.5 else None
        ),
        "counted_import_kwh": round(counted.grid_in, 2),
        "counted_export_kwh": round(counted.grid_out, 2),
        "days": days,
        "complete": covered == days,
    }
    return out


def csv_rows(runtime: Runtime, year: int | None) -> str:
    """The ledger as CSV, a row a day (one year, or everything)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "date", "home_kwh", "grid_import_kwh", "grid_export_kwh", "solar_kwh", "battery_charge_kwh",
        "battery_discharge_kwh", "energy_cost", "supply_charge", "bill", "feed_in_earned",
        "bill_without_battery", "bill_without_solar_battery", "solar_saving", "battery_saving", "total_saving",
    ])
    for key in sorted(runtime.ledger.days):
        if year and not key.startswith(f"{year}-"):
            continue
        d = runtime.ledger.days[key]
        writer.writerow([key, *(round(v, 4) for v in (
            d.home, d.grid_in, d.grid_out, d.solar, d.charge, d.discharge, d.cost_actual, d.supply_actual,
            d.bill_actual, d.export_earned, d.bill_no_battery, d.bill_no_solar, d.saving_solar, d.saving_battery,
            d.saving_total))])
    return buffer.getvalue()


def add_invoice(hass: HomeAssistant, runtime: Runtime, data: dict[str, Any]) -> dict[str, Any]:
    """Add a bill (dates as `date`s), check it against the meters, notify when it's off. Returns the check."""
    if data["end"] < data["start"]:
        raise ServiceValidationError("The bill's end is before its start")
    _check_utility(runtime, data.get("utility") or UTILITY_ELECTRICITY)
    invoice = {
        "id": uuid.uuid4().hex[:8],
        "start": data["start"].isoformat(),
        "end": data["end"].isoformat(),
        "amount": float(data["amount"]),
        "import_kwh": data.get("import_kwh"),
        "export_kwh": data.get("export_kwh"),
        "note": data.get("note") or "",
        "utility": data.get("utility") or UTILITY_ELECTRICITY,
    }
    if invoice["utility"] != UTILITY_ELECTRICITY:  # kWh are electricity's
        invoice["import_kwh"] = invoice["export_kwh"] = None
    runtime.invoices.append(invoice)
    runtime.saved()
    checked = check(runtime, invoice)
    _notify_difference(hass, checked)
    return checked


def add_payment(runtime: Runtime, data: dict[str, Any]) -> dict[str, Any]:
    """A payment due on a day (a bill's due date, an instalment, a regular payment, a direct debit)."""
    _check_utility(runtime, data.get("utility") or UTILITY_ELECTRICITY)
    item = {"id": uuid.uuid4().hex[:8], "due": data["due"].isoformat(), "amount": float(data["amount"]),
            "kind": data.get("kind") or "bill", "utility": data.get("utility") or UTILITY_ELECTRICITY,
            "note": data.get("note") or "", "paid": False}
    runtime.payments.append(item)
    runtime.saved()
    return item


PAYMENT_COLUMNS = ("due", "amount", "kind", "utility", "note")


def parse_rows(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """A spreadsheet's rows: `type` bill (start, end, amount, import_kwh, export_kwh, utility, note) or payment
    (due, amount, kind, utility, note). Returns the bills, the payments and a reason for each row left out."""
    bills, payments, skipped = [], [], []
    for n, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        kind = row.get("type", "bill").lower() or "bill"
        try:
            if kind == "bill":
                bills.append(ADD_INVOICE({k: v.lower() if k == "utility" else v
                                          for k, v in row.items() if k not in ("type", "due", "kind") and v != ""}))
            elif kind == "payment":
                payments.append(ADD_PAYMENT({k: v.lower() if k in ("kind", "utility") else v
                                             for k, v in row.items() if k in PAYMENT_COLUMNS and v}))
            else:
                skipped.append(f"row {n}: type '{kind}' isn't bill or payment")
        except vol.Invalid as err:
            skipped.append(f"row {n}: {err}")
    return bills, payments, skipped


READ_BILL = vol.Schema(
    {
        vol.Optional("entity_id"): cv.entity_id,
        vol.Required("bill"): dict,
        vol.Optional("add", default=False): cv.boolean,
        vol.Optional("utility", default=UTILITY_ELECTRICITY): UTILITY,
    }
)
#: What the AI is asked to read off the bill (Home Assistant's AI Task structure)
BILL_STRUCTURE = {
    "start": {"description": "First day the bill covers (the period start, not the issue date)", "required": True,
              "selector": {"date": {}}},
    "end": {"description": "Last day the bill covers", "required": True, "selector": {"date": {}}},
    "amount": {"description": "Total for the period including GST, before any discount for paying on time; "
               "negative for a credit", "required": True, "selector": {"number": {"mode": "box", "step": 0.01}}},
    "import_kwh": {"description": "Electricity bought from the grid in the period (kWh), all rates added up",
                   "selector": {"number": {"mode": "box", "step": 0.001}}},
    "export_kwh": {"description": "Solar exported to the grid (kWh), all feed-in lines added up",
                   "selector": {"number": {"mode": "box", "step": 0.001}}},
    "retailer": {"description": "The retailer's name", "selector": {"text": {}}},
    "estimated_read": {"description": "True when the bill says a reading was estimated", "selector": {"boolean": {}}},
}
BILL_INSTRUCTIONS = (
    "This is an Australian electricity bill. Read the billing period, the total charges for the period (GST "
    "included), the kWh bought from the grid and the kWh of solar exported. Use the period's dates, not the issue or "
    "due date. Leave out anything the bill doesn't show; never guess a figure."
)
#: Gas and water bills: the period and the total only (Utility Tariff Assistant reads their usage)
OTHER_INSTRUCTIONS = (
    "This is an Australian {utility} bill. Read the billing period and the total charges for the period (GST included "
    "where the bill charges it). Use the period's dates, not the issue or due date. Leave out anything the bill "
    "doesn't show; never guess a figure."
)
OTHER_KEYS = ("start", "end", "amount", "retailer", "estimated_read")


async def read_bill(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Read a bill (a photo or PDF, as a media item) with an AI Task entity; add it when asked. The figures are the
    AI's reading of the bill: check them (they're returned, and the bill can be removed)."""
    utility = data.get("utility") or UTILITY_ELECTRICITY
    electricity = utility == UTILITY_ELECTRICITY
    call: dict[str, Any] = {
        "task_name": f"Read a{'n' if electricity else ''} {utility} bill",
        "instructions": BILL_INSTRUCTIONS if electricity else OTHER_INSTRUCTIONS.format(utility=utility),
        "structure": BILL_STRUCTURE if electricity else {k: BILL_STRUCTURE[k] for k in OTHER_KEYS},
        "attachments": [data["bill"]],
    }
    if data.get("entity_id"):
        call["entity_id"] = data["entity_id"]
    if not hass.services.has_service("ai_task", "generate_data"):
        raise ServiceValidationError("Reading a bill needs an AI Task entity (Settings > Devices & services)")
    reply = await hass.services.async_call("ai_task", "generate_data", call, blocking=True, return_response=True)
    read = dict((reply or {}).get("data") or {})
    out: dict[str, Any] = {"read": read}
    try:
        bill = ADD_INVOICE({k: v for k, v in read.items() if k in ("start", "end", "amount", "import_kwh", "export_kwh")
                            and v not in (None, "")} | {"note": f"read by AI{' (estimated read)' if read.get('estimated_read') else ''}",
                                                     "utility": utility})
    except vol.Invalid as err:
        out["error"] = f"The bill couldn't be read fully: {err}"
        return out
    if data.get("add"):
        out["added"] = add_invoice(hass, _runtime(hass), bill)
    return out


def _runtime(hass: HomeAssistant) -> Runtime:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError("Utility Bill Assistant isn't set up")
    return entries[0].runtime_data


def _notify_difference(hass: HomeAssistant, checked: dict[str, Any]) -> None:
    pct = checked["difference_percent"]
    if not checked["complete"] or pct is None or abs(pct) < DIFFERENCE_NOTIFY * 100:
        return
    persistent_notification.async_create(
        hass,
        f"The bill for {checked['start']} to {checked['end']} is {checked['amount']:.2f}, but the meters recorded "
        f"{checked['counted']:.2f} for those days ({pct:+.1f} %). Check the readings on the bill (an estimated read?) "
        "and the prices it charged.",
        title="Utility Bill Assistant: a bill doesn't match the meters",
        notification_id=f"{DOMAIN}_invoice_{checked['id']}",
    )


def async_register(hass: HomeAssistant) -> None:
    """The bill and payment actions, and the CSV export."""

    async def add_invoice_action(call: ServiceCall) -> ServiceResponse:
        return add_invoice(hass, _runtime(hass), dict(call.data))

    async def remove_invoice(call: ServiceCall) -> None:
        runtime = _runtime(hass)
        before = len(runtime.invoices)
        runtime.invoices = [i for i in runtime.invoices if i["id"] != call.data["id"]]
        if len(runtime.invoices) == before:
            raise ServiceValidationError(f"No bill with id {call.data['id']}")
        runtime.saved()

    async def add_payment_action(call: ServiceCall) -> ServiceResponse:
        return add_payment(_runtime(hass), dict(call.data))

    async def import_csv(call: ServiceCall) -> ServiceResponse:
        """Bills and payments from a CSV file in the config folder (the file Export to CSV writes is a different
        layout: this one's columns are type, start, end, amount, import_kwh, export_kwh, due, kind, utility, note)."""
        runtime = _runtime(hass)
        path = Path(hass.config.path(call.data["file"]))
        if not path.resolve().is_relative_to(Path(hass.config.config_dir).resolve()):
            raise ServiceValidationError("The file must be inside the config folder")
        try:
            text = await hass.async_add_executor_job(path.read_text, "utf-8")
        except OSError as err:
            raise ServiceValidationError(f"Couldn't read {path}: {err}") from err
        bills, payments, skipped = parse_rows(text)
        checked = [add_invoice(hass, runtime, b) for b in bills]
        added = [add_payment(runtime, i) for i in payments]
        return {"bills": checked, "payments": added, "skipped": skipped}

    async def remove_payment(call: ServiceCall) -> None:
        runtime = _runtime(hass)
        before = len(runtime.payments)
        runtime.payments = [i for i in runtime.payments if i["id"] != call.data["id"]]
        if len(runtime.payments) == before:
            raise ServiceValidationError(f"No payment with id {call.data['id']}")
        runtime.saved()

    async def payment_made(call: ServiceCall) -> None:
        runtime = _runtime(hass)
        for item in runtime.payments:
            if item["id"] == call.data["id"]:
                item["paid"] = True
                runtime.saved()
                return
        raise ServiceValidationError(f"No payment with id {call.data['id']}")

    async def export_csv(call: ServiceCall) -> ServiceResponse:
        runtime = _runtime(hass)
        year = call.data.get("year")
        text = csv_rows(runtime, year)
        folder = Path(hass.config.path(DOMAIN))
        path = folder / f"utility-bill-assistant-{year or 'all'}.csv"

        def write() -> None:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

        await hass.async_add_executor_job(write)
        return {"path": str(path), "rows": max(0, text.count("\n") - 1)}

    hass.services.async_register(DOMAIN, "add_invoice", add_invoice_action, ADD_INVOICE, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "remove_invoice", remove_invoice, BY_ID)
    hass.services.async_register(DOMAIN, "add_payment", add_payment_action, ADD_PAYMENT, SupportsResponse.OPTIONAL)
    async def read_bill_action(call: ServiceCall) -> ServiceResponse:
        return await read_bill(hass, dict(call.data))

    hass.services.async_register(DOMAIN, "read_bill", read_bill_action, READ_BILL, SupportsResponse.ONLY)
    hass.services.async_register(
        DOMAIN, "import_csv", import_csv, vol.Schema({vol.Required("file"): cv.string}), SupportsResponse.OPTIONAL
    )
    hass.services.async_register(DOMAIN, "remove_payment", remove_payment, BY_ID)
    hass.services.async_register(DOMAIN, "payment_made", payment_made, BY_ID)
    hass.services.async_register(DOMAIN, "export_csv", export_csv, EXPORT, SupportsResponse.OPTIONAL)


KIND_NAMES = {"bill": "A bill", "instalment": "An instalment", "regular": "A regular payment",
              "direct_debit": "A direct debit"}


def unpaid(runtime: Runtime, utility: str) -> list[dict[str, Any]]:
    """A utility's unpaid payments, soonest first."""
    return sorted((i for i in runtime.payments if not i.get("paid") and utility_of(i) == utility),
                  key=lambda i: i["due"])


def next_payment(runtime: Runtime, utility: str) -> dict[str, Any] | None:
    today = dt_util.now().date().isoformat()
    due = [i for i in unpaid(runtime, utility) if i["due"] >= today]
    return due[0] if due else None


def async_track_reminders(hass: HomeAssistant, runtime: Runtime) -> Any:
    """Each morning, a notification for any payment due within `REMIND_DAYS` (once each)."""

    @callback
    def remind(_now: Any = None) -> None:
        soon = (dt_util.now().date() + timedelta(days=REMIND_DAYS)).isoformat()
        today = dt_util.now().date().isoformat()
        for item in runtime.payments:
            if not item.get("paid") and today <= item["due"] <= soon and not item.get("reminded"):
                kind = KIND_NAMES.get(item.get("kind") or "bill", "A payment")
                persistent_notification.async_create(
                    hass,
                    f"{kind} for {utility_of(item)}: {item['amount']:.2f} is due on {item['due']}"
                    f"{': ' + item['note'] if item.get('note') else ''}.",
                    title="Utility Bill Assistant: a payment is due",
                    notification_id=f"{DOMAIN}_payment_{item['id']}",
                )
                item["reminded"] = True
                runtime.saved()

    remind()
    return async_track_time_change(hass, remind, hour=8, minute=0, second=0)
