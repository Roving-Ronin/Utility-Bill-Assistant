"""Your actual bills (invoices) checked against what was counted, bill payments, the CSV export and notifications.

Bills and payments are kept per utility (`utility`: electricity, gas, water; absent = electricity). Electricity bills
are checked against UBA's own count. A gas or water bill with its figures (gas: heating value and correction factor;
water: kL or reads) is counted here (`utilities.py`): its days take its figures, the next bill period starts after it,
and it's checked against what its days come to on the plan in use (`priced`). Bills entered before v0.1.0b8 were
priced by Utility Tariff Assistant (`uta_bill`).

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

from .const import (
    DOMAIN,
    GAS_CORRECTION_RANGE,
    GAS_HEATING_VALUE_RANGE,
    PAYMENT_KINDS,
    SERVICE_RECORD_METER_READING,
    UTILITIES,
    UTILITY_ELECTRICITY,
    UTILITY_GAS,
    UTILITY_WATER,
)

from .bill_periods import compare_periods, counted_bill, counted_by_period, priced_lines
from .engine.savings import Day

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
        vol.Optional("opening_balance"): vol.Coerce(float),
        vol.Optional("import_kwh"): vol.Coerce(float),
        vol.Optional("export_kwh"): vol.Coerce(float),
        vol.Optional("note", default=""): cv.string,
        vol.Optional("utility", default=UTILITY_ELECTRICITY): UTILITY,
        # Gas and water: counted here (gas needs both factors; water kL or both reads)
        vol.Optional("heating_value"): vol.All(vol.Coerce(float), vol.Range(*GAS_HEATING_VALUE_RANGE)),
        vol.Optional("correction"): vol.All(vol.Coerce(float), vol.Range(*GAS_CORRECTION_RANGE)),
        vol.Optional("usage_kl"): vol.Coerce(float),
        vol.Optional("usage_mj"): vol.All(vol.Coerce(float), vol.Range(min=0)),
        vol.Optional("start_read"): vol.Coerce(float),
        vol.Optional("end_read"): vol.Coerce(float),
        vol.Optional("next_read"): cv.date,
    }
)
#: A gas or water bill's figures
FIGURES = {
    UTILITY_GAS: ("heating_value", "correction", "start_read", "end_read", "usage_mj", "next_read"),
    "water": ("usage_kl", "start_read", "end_read", "next_read"),
}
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
RECORD_READING = vol.Schema(
    {
        vol.Required("utility"): vol.In((UTILITY_GAS, UTILITY_WATER)),
        vol.Required("reading"): vol.Coerce(float),
        vol.Optional("date"): cv.date,
        vol.Optional("correct_only", default=False): cv.boolean,
    }
)
EXPORT = vol.Schema({vol.Optional("year"): vol.Coerce(int)})


def utility_of(item: dict[str, Any]) -> str:
    """A bill's or payment's utility (saved before gas and water: electricity)."""
    return item.get("utility") or UTILITY_ELECTRICITY


def tracker(runtime: Runtime, utility: str) -> Any:
    """The gas or water counted here."""
    return runtime.gas if utility == UTILITY_GAS else runtime.water


def _check_utility(runtime: Runtime, utility: str) -> None:
    """Gas and water bills and payments go on their device, which is there when that utility is set up here (or
    something was entered for it before)."""
    entered = any(utility_of(i) == utility for i in [*runtime.invoices, *runtime.payments])
    if not (utility == UTILITY_ELECTRICITY or entered or tracker(runtime, utility).configured):
        raise ServiceValidationError(
            f"There's no {utility} here yet: choose its plan in Utility Bill Assistant's settings first"
        )


def _compared(amount: float, counted: float) -> dict[str, Any]:
    return {
        "counted": round(counted, 2),
        "difference": round(amount - counted, 2),
        "difference_percent": round(100 * (amount - counted) / counted, 1) if counted > 0.5 else None,
    }


def check(runtime: Runtime, invoice: dict[str, Any]) -> dict[str, Any]:
    """An invoice beside what was counted for exactly its days: the difference, and whether every day was counted.
    A gas or water bill beside what its days came to on the plan in use when it was entered (`priced`; `uta_bill`
    before v0.1.0b8), else its figures are None."""
    start, end = date.fromisoformat(invoice["start"]), date.fromisoformat(invoice["end"])
    days = (end - start).days + 1
    if utility_of(invoice) != UTILITY_ELECTRICITY:
        out = dict(invoice) | {"utility": utility_of(invoice), "days": days}
        priced = invoice.get("priced", invoice.get("uta_bill"))
        if priced is None:
            return out | {"counted": None, "difference": None, "difference_percent": None, "complete": None}
        return out | _compared(invoice["amount"], priced) | {"complete": True}
    counted = runtime.ledger.total(start=start, end=end)
    covered = sum(1 for k in runtime.ledger.days if start.isoformat() <= k <= end.isoformat())
    out = dict(invoice) | {"utility": UTILITY_ELECTRICITY}
    out |= _compared(invoice["amount"], counted.bill_actual) | {
        "counted_import_kwh": round(counted.grid_in, 2),
        "counted_export_kwh": round(counted.grid_out, 2),
        "days": days,
        "complete": covered == days,
    }
    if invoice.get("periods"):
        out |= _check_periods(runtime, invoice, start, end, days)
    return out


#: kWh below which a day's unpriced energy isn't worth a note
NOTE_KWH = 0.01


def day_note(day: Day) -> str:
    """Why a day's figures may be off: no energy counted (only the supply charge), or energy with no price."""
    if max(day.grid_in, day.grid_out, day.solar, day.charge, day.discharge) == 0:
        return "no energy"
    if day.unpriced > NOTE_KWH:
        return "no prices" if day.unpriced >= day.home - NOTE_KWH else "some unpriced"
    return ""


def csv_rows(runtime: Runtime, year: int | None) -> str:
    """The ledger as CSV, a row a day (one year, or everything)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "date", "home_kwh", "grid_import_kwh", "grid_export_kwh", "solar_kwh", "battery_charge_kwh",
        "battery_discharge_kwh", "energy_cost", "supply_charge", "bill", "feed_in_earned",
        "bill_without_battery", "bill_without_solar_battery", "solar_saving", "battery_saving", "total_saving",
        "unpriced_kwh", "note",
    ])
    for key in sorted(runtime.ledger.days):
        if year and not key.startswith(f"{year}-"):
            continue
        d = runtime.ledger.days[key]
        writer.writerow([key, *(round(v, 4) for v in (
            d.home, d.grid_in, d.grid_out, d.solar, d.charge, d.discharge, d.cost_actual, d.supply_actual,
            d.bill_actual, d.export_earned, d.bill_no_battery, d.bill_no_solar, d.saving_solar, d.saving_battery,
            d.saving_total, d.unpriced)), day_note(d)])
    return buffer.getvalue()


def _count_bill(runtime: Runtime, utility: str, data: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """A gas or water bill counted here: its days take its figures and the next bill period starts after it. Returns
    what its days come to on the plan in use (None when it can't be counted) and why not. Figures the counting
    refuses (an end read below the start) raise, so nothing is kept."""
    if not tracker(runtime, utility).configured:
        return None, f"kept only: {utility} isn't set up in Utility Bill Assistant's settings"
    try:
        if utility == UTILITY_GAS:
            if data.get("heating_value") is None or data.get("correction") is None:
                return None, "kept only: counting a gas bill needs its heating value and correction factor"
            result = runtime.gas.enter_bill(data["start"], data["end"], float(data["heating_value"]),
                                            float(data["correction"]), data.get("start_read"), data.get("end_read"),
                                            data.get("next_read"), data.get("usage_mj"))
        else:
            from utility_tariff_engine.counters import kl_of  # noqa: PLC0415

            if data.get("usage_kl") is None and None in (data.get("start_read"), data.get("end_read")):
                return None, "kept only: counting a water bill needs its kL, or its start and end reads"
            reads = ((data["start_read"], data["end_read"])
                     if data.get("start_read") is not None and data.get("end_read") is not None else None)
            kl = kl_of(data.get("usage_kl"), data.get("start_read"), data.get("end_read"))
            result = runtime.water.enter_bill(data["start"], data["end"], kl, reads, data.get("next_read"))
    except ValueError as err:
        raise ServiceValidationError(f"The {utility} bill can't be counted: {err}") from err
    return result, "counted"


async def async_add_invoice(
    hass: HomeAssistant, runtime: Runtime, data: dict[str, Any], bill_id: str | None = None
) -> dict[str, Any]:
    """Add a bill (dates as `date`s), check it (electricity against the meters, gas and water against what their days
    come to on the plan in use, once counted), notify when it's off. Returns the check."""
    if data["end"] < data["start"]:
        raise ServiceValidationError("The bill's end is before its start")
    utility = data.get("utility") or UTILITY_ELECTRICITY
    _check_utility(runtime, utility)
    priced, why = (None, "") if utility == UTILITY_ELECTRICITY else _count_bill(runtime, utility, data)
    invoice = {
        "id": bill_id or uuid.uuid4().hex[:8],
        "start": data["start"].isoformat(),
        "end": data["end"].isoformat(),
        "amount": float(data["amount"]),
        "import_kwh": data.get("import_kwh"),
        "export_kwh": data.get("export_kwh"),
        "note": data.get("note") or "",
        **_periods_of(data),
        **_balances(data),
        "utility": data.get("utility") or UTILITY_ELECTRICITY,
    }
    if utility != UTILITY_ELECTRICITY:  # kWh are electricity's
        invoice["import_kwh"] = invoice["export_kwh"] = None
        invoice |= {k: (v.isoformat() if isinstance(v, date) else v)
                    for k in FIGURES[utility] if (v := data.get(k)) is not None}
        invoice["counting"] = why
        invoice["priced"] = (priced or {}).get("bill")
        if priced:
            invoice["priced_parts"] = {k: v for k, v in priced.items() if k != "bill"}
    place = next((n for n, i in enumerate(runtime.invoices) if i["id"] == bill_id), None) if bill_id else None
    if place is None:
        runtime.invoices.append(invoice)
    else:  # an edit: the bill keeps its place and id
        runtime.invoices[place] = invoice
    runtime.saved()
    checked = check(runtime, invoice)
    _notify_difference(hass, checked)
    return checked


def _balances(data: dict[str, Any]) -> dict[str, Any]:
    """The account before this bill (as the bill prints it: negative in credit) and after it: opening + the bill."""
    if (opening := data.get("opening_balance")) is None:
        return {}
    return {"opening_balance": round(float(opening), 2), "closing_balance": round(float(opening) + float(data["amount"]), 2)}


def _periods_of(data: dict[str, Any]) -> dict[str, Any]:
    """A bill's kWh line by line (`periods`: stream -> period id -> name, kWh; the plan it was entered on), with the
    totals taken from its lines when not given."""
    if not (periods := data.get("periods")):
        return {}
    out: dict[str, Any] = {"periods": periods, "plan_entry": data.get("plan_entry"), "plan": data.get("plan")}
    if (plan := data.get("plan_data")) is not None:
        days = (data["end"] - data["start"]).days + 1
        if (priced := priced_lines(plan, periods, days)) is not None:
            out["lines_priced"] = priced["total"]
            out["lines_detail"] = {"lines": priced["lines"], "supply": priced["supply"]}
    for stream, key in (("import", "import_kwh"), ("export", "export_kwh")):
        if data.get(key) is None and periods.get(stream):
            out[key] = round(sum(item["kwh"] for item in periods[stream].values()), 3)
    return out


def _check_periods(runtime: Runtime, invoice: dict[str, Any], start: date, end: date, days: int) -> dict[str, Any]:
    """Each line's kWh beside what the plan comparison counted for it on the bill's plan, over exactly its days."""
    out: dict[str, Any] = {}
    if (priced := invoice.get("lines_priced")) is not None:
        out |= {"lines_priced": priced, "lines_difference": round(invoice["amount"] - priced, 2)}
    found = runtime.comparison.by_title(invoice.get("plan"))
    if found is None:
        return out | {"periods": compare_periods(invoice["periods"], None), "periods_complete": False}
    counted, covered = counted_by_period(found[2], start, end)
    on_plan = counted_bill(found[2], start, end)
    return out | {
        "periods": compare_periods(invoice["periods"], counted), "periods_complete": covered == days,
        "plan_counted": on_plan, "plan_counted_difference": round(invoice["amount"] - on_plan, 2),
    }


async def async_update_invoice(hass: HomeAssistant, runtime: Runtime, bill_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """Replace a bill with new figures (an edit), checked again; its id stays."""
    if not any(i["id"] == bill_id for i in runtime.invoices):
        raise ServiceValidationError(f"No bill with id {bill_id}")
    return await async_add_invoice(hass, runtime, data, bill_id)


def remove_invoice(runtime: Runtime, bill_id: str) -> None:
    before = len(runtime.invoices)
    runtime.invoices = [i for i in runtime.invoices if i["id"] != bill_id]
    if len(runtime.invoices) == before:
        raise ServiceValidationError(f"No bill with id {bill_id}")
    runtime.saved()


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
#: Gas and water bills: the period, the total and what counting the bill's days needs
OTHER_INSTRUCTIONS = (
    "This is an Australian {utility} bill. Read the billing period, the total charges for the period (GST included "
    "where the bill charges it), {figures}. Use the period's dates, not the issue or due date. Leave out anything the "
    "bill doesn't show; never guess a figure."
)
OTHER_FIGURES = {
    UTILITY_GAS: "the heating value (MJ/m³) and pressure correction factor, the meter's start and end reads (m³) and "
                 "the next scheduled meter read date",
    "water": "the water used (kL), the meter's start and end reads (kL) and the next scheduled meter read date",
}
OTHER_KEYS = ("start", "end", "amount", "retailer", "estimated_read")
READS = {
    "heating_value": {"description": "Heating value (MJ/m³), about 38", "selector": {"number": {
        "mode": "box", "step": "any", "min": GAS_HEATING_VALUE_RANGE[0], "max": GAS_HEATING_VALUE_RANGE[1]}}},
    "correction": {"description": "Pressure correction factor, about 1", "selector": {"number": {
        "mode": "box", "step": "any", "min": GAS_CORRECTION_RANGE[0], "max": GAS_CORRECTION_RANGE[1]}}},
    "usage_kl": {"description": "Water used in the period (kL)", "selector": {"number": {"mode": "box", "step": 0.001}}},
    "start_read": {"description": "The meter's reading at the period's start", "selector": {"number": {"mode": "box", "step": 0.001}}},
    "end_read": {"description": "The meter's reading at the period's end", "selector": {"number": {"mode": "box", "step": 0.001}}},
    "next_read": {"description": "The next scheduled meter read date", "selector": {"date": {}}},
}


async def read_bill(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Read a bill (a photo or PDF, as a media item) with an AI Task entity; add it when asked. The figures are the
    AI's reading of the bill: check them (they're returned, and the bill can be removed)."""
    utility = data.get("utility") or UTILITY_ELECTRICITY
    electricity = utility == UTILITY_ELECTRICITY
    figures = () if electricity else FIGURES[utility]
    call: dict[str, Any] = {
        "task_name": f"Read a{'n' if electricity else ''} {utility} bill",
        "instructions": BILL_INSTRUCTIONS if electricity else OTHER_INSTRUCTIONS.format(
            utility=utility, figures=OTHER_FIGURES[utility]),
        "structure": BILL_STRUCTURE if electricity else (
            {k: BILL_STRUCTURE[k] for k in OTHER_KEYS} | {k: READS[k] for k in figures}),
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
        bill = ADD_INVOICE({k: v for k, v in read.items()
                            if k in ("start", "end", "amount", "import_kwh", "export_kwh", *figures)
                            and v not in (None, "")} | {"note": f"read by AI{' (estimated read)' if read.get('estimated_read') else ''}",
                                                     "utility": utility})
    except vol.Invalid as err:
        out["error"] = f"The bill couldn't be read fully: {err}"
        return out
    if data.get("add"):
        out["added"] = await async_add_invoice(hass, _runtime(hass), bill)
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
    counted_by = ("the meters recorded" if utility_of(checked) == UTILITY_ELECTRICITY
                  else "its plan prices")
    persistent_notification.async_create(
        hass,
        f"The {utility_of(checked)} bill for {checked['start']} to {checked['end']} is {checked['amount']:.2f}, but "
        f"{counted_by} {checked['counted']:.2f} for those days ({pct:+.1f} %). Check the readings on the bill (an "
        "estimated read?) and the prices it charged.",
        title="Utility Bill Assistant: a bill doesn't match the meters",
        notification_id=f"{DOMAIN}_invoice_{checked['id']}",
    )


def async_register(hass: HomeAssistant) -> None:
    """The bill and payment actions, and the CSV export."""

    async def add_invoice_action(call: ServiceCall) -> ServiceResponse:
        return await async_add_invoice(hass, _runtime(hass), dict(call.data))

    async def remove_invoice_action(call: ServiceCall) -> None:
        remove_invoice(_runtime(hass), call.data["id"])

    async def update_invoice_action(call: ServiceCall) -> ServiceResponse:
        data = dict(call.data)
        return await async_update_invoice(hass, _runtime(hass), data.pop("id"), data)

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
        checked = [await async_add_invoice(hass, runtime, b) for b in bills]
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
    hass.services.async_register(DOMAIN, "remove_invoice", remove_invoice_action, BY_ID)
    hass.services.async_register(DOMAIN, "update_invoice", update_invoice_action,
                                 ADD_INVOICE.extend({vol.Required("id"): cv.string}), SupportsResponse.OPTIONAL)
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

    async def record_reading(call: ServiceCall) -> ServiceResponse:
        """A gas (m³) or water (kL) meter reading by hand: the usage since the last one spread over its days."""
        utility = call.data["utility"]
        found = tracker(_runtime(hass), utility)
        if not found.configured:
            raise ServiceValidationError(f"{utility.capitalize()} isn't set up in Utility Bill Assistant's settings")
        try:
            return found.record_reading(call.data["reading"], call.data.get("date") or dt_util.now().date(),
                                        call.data["correct_only"])
        except ValueError as err:
            raise ServiceValidationError(f"The reading can't be recorded: {err}") from err

    hass.services.async_register(DOMAIN, SERVICE_RECORD_METER_READING, record_reading, RECORD_READING,
                                 SupportsResponse.OPTIONAL)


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
