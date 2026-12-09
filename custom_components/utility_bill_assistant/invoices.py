"""Your actual bills (invoices) checked against what was counted, instalments, the CSV export and notifications.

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

from .const import DOMAIN

if TYPE_CHECKING:
    from .runtime import Runtime

#: An invoice this far from the counted bill raises a notification
DIFFERENCE_NOTIFY = 0.10
#: Instalment reminders this many days before they're due
REMIND_DAYS = 3

ADD_INVOICE = vol.Schema(
    {
        vol.Required("start"): cv.date,
        vol.Required("end"): cv.date,
        vol.Required("amount"): vol.Coerce(float),
        vol.Optional("import_kwh"): vol.Coerce(float),
        vol.Optional("export_kwh"): vol.Coerce(float),
        vol.Optional("note", default=""): cv.string,
    }
)
ADD_INSTALMENT = vol.Schema(
    {vol.Required("due"): cv.date, vol.Required("amount"): vol.Coerce(float), vol.Optional("note", default=""): cv.string}
)
BY_ID = vol.Schema({vol.Required("id"): cv.string})
EXPORT = vol.Schema({vol.Optional("year"): vol.Coerce(int)})


def check(runtime: Runtime, invoice: dict[str, Any]) -> dict[str, Any]:
    """An invoice beside what was counted for exactly its days: the difference, and whether every day was counted."""
    start, end = date.fromisoformat(invoice["start"]), date.fromisoformat(invoice["end"])
    counted = runtime.ledger.total(start=start, end=end)
    days = (end - start).days + 1
    covered = sum(1 for k in runtime.ledger.days if start.isoformat() <= k <= end.isoformat())
    out = dict(invoice)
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
    """The invoice and instalment actions, and the CSV export."""

    async def add_invoice(call: ServiceCall) -> ServiceResponse:
        runtime = _runtime(hass)
        if call.data["end"] < call.data["start"]:
            raise ServiceValidationError("The bill's end is before its start")
        invoice = {
            "id": uuid.uuid4().hex[:8],
            "start": call.data["start"].isoformat(),
            "end": call.data["end"].isoformat(),
            "amount": call.data["amount"],
            "import_kwh": call.data.get("import_kwh"),
            "export_kwh": call.data.get("export_kwh"),
            "note": call.data["note"],
        }
        runtime.invoices.append(invoice)
        runtime.saved()
        checked = check(runtime, invoice)
        _notify_difference(hass, checked)
        return checked

    async def remove_invoice(call: ServiceCall) -> None:
        runtime = _runtime(hass)
        before = len(runtime.invoices)
        runtime.invoices = [i for i in runtime.invoices if i["id"] != call.data["id"]]
        if len(runtime.invoices) == before:
            raise ServiceValidationError(f"No bill with id {call.data['id']}")
        runtime.saved()

    async def add_instalment(call: ServiceCall) -> ServiceResponse:
        runtime = _runtime(hass)
        item = {"id": uuid.uuid4().hex[:8], "due": call.data["due"].isoformat(), "amount": call.data["amount"],
                "note": call.data["note"], "paid": False}
        runtime.instalments.append(item)
        runtime.saved()
        return item

    async def remove_instalment(call: ServiceCall) -> None:
        runtime = _runtime(hass)
        runtime.instalments = [i for i in runtime.instalments if i["id"] != call.data["id"]]
        runtime.saved()

    async def instalment_paid(call: ServiceCall) -> None:
        runtime = _runtime(hass)
        for item in runtime.instalments:
            if item["id"] == call.data["id"]:
                item["paid"] = True
                runtime.saved()
                return
        raise ServiceValidationError(f"No instalment with id {call.data['id']}")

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

    hass.services.async_register(DOMAIN, "add_invoice", add_invoice, ADD_INVOICE, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "remove_invoice", remove_invoice, BY_ID)
    hass.services.async_register(DOMAIN, "add_instalment", add_instalment, ADD_INSTALMENT, SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "remove_instalment", remove_instalment, BY_ID)
    hass.services.async_register(DOMAIN, "instalment_paid", instalment_paid, BY_ID)
    hass.services.async_register(DOMAIN, "export_csv", export_csv, EXPORT, SupportsResponse.OPTIONAL)


def next_instalment(runtime: Runtime) -> dict[str, Any] | None:
    today = dt_util.now().date().isoformat()
    due = sorted((i for i in runtime.instalments if not i.get("paid") and i["due"] >= today), key=lambda i: i["due"])
    return due[0] if due else None


def async_track_reminders(hass: HomeAssistant, runtime: Runtime) -> Any:
    """Each morning, a notification for any instalment due within `REMIND_DAYS` (once each)."""

    @callback
    def remind(_now: Any = None) -> None:
        soon = (dt_util.now().date() + timedelta(days=REMIND_DAYS)).isoformat()
        today = dt_util.now().date().isoformat()
        for item in runtime.instalments:
            if not item.get("paid") and today <= item["due"] <= soon and not item.get("reminded"):
                persistent_notification.async_create(
                    hass,
                    f"{item['amount']:.2f} is due on {item['due']}{': ' + item['note'] if item.get('note') else ''}.",
                    title="Utility Bill Assistant: an instalment is due",
                    notification_id=f"{DOMAIN}_instalment_{item['id']}",
                )
                item["reminded"] = True
                runtime.saved()

    remind()
    return async_track_time_change(hass, remind, hour=8, minute=0, second=0)
