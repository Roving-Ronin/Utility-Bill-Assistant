"""Plan comparison sensors (Option 1 stage 4): Cheapest Plan, and each Utility Tariff Assistant plan's bill estimate.

Every plan is priced on this home's usage (`comparison.Comparison`), as metered, without the battery and without
solar or battery. Unique IDs come from this entry and the UTA plan entry's id; entity IDs from the plan entry's slug
(fixed when UTA created it), never the plan's content.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.util import dt as dt_util

from .const import CONF_GAS_PLAN, UTILITY_ELECTRICITY, UTILITY_GAS
from .entity import UbaSensor
from .sources import uta_entity

LINES = (("supply", "Supply charge", 1), ("usage", "Usage", 1), ("control_loads", "Controlled loads", 1),
         ("demand", "Demand", 1), ("feed_in", "Feed-in", -1))


def _today() -> date:
    return dt_util.now().date()


def in_use_title(runtime) -> str | None:  # noqa: ANN001  (Runtime)
    """The plan in use: Utility Tariff Assistant's Plan select (its options are the plan entries' titles)."""
    if (entity_id := uta_entity(runtime.hass, "active_plan", "select")) and (st := runtime.hass.states.get(entity_id)):
        return st.state
    return None


def bill_lines(bill: dict[str, Any] | None) -> list[dict[str, Any]]:
    """A bill line by line (the dashboard's "your last bill on another plan"): feed-in as a negative line."""
    if not bill:
        return []
    return [{"line": name, "paid": round(sign * bill[key], 2)} for key, name, sign in LINES if bill.get(key)]


def plan_sensors(runtime) -> list[UbaSensor]:  # noqa: ANN001  (Runtime)
    sensors: list[UbaSensor] = [CheapestPlanSensor(runtime)]
    for entry_id, info in runtime.comparison.entries.items():
        if entry_id in runtime.comparison.meters:
            sensors += [PlanBillSensor(runtime, entry_id, info, "total"),
                        PlanBillSensor(runtime, entry_id, info, "last_bill")]
    if runtime.gas.configured and getattr(runtime.gas, "compare", None):
        sensors.append(GasCheapestPlanSensor(runtime))
        for entry_id, info in runtime.gas.compare.items():
            sensors += [GasPlanBillSensor(runtime, entry_id, info, "total"),
                        GasPlanBillSensor(runtime, entry_id, info, "last_bill")]
    return sensors


class CheapestPlanSensor(UbaSensor):
    """Which of your plans would have cost least this bill so far on your own usage. State: what switching to it
    would have saved this bill against the plan in use (0 when you're on it)."""

    _attr_icon = "mdi:podium-gold"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2

    def __init__(self, runtime) -> None:  # noqa: ANN001
        super().__init__(runtime, "cheapest_plan", UTILITY_ELECTRICITY, group="plans")
        self._attr_name = "Electricity Plans Cheapest Plan"
        self._attr_native_unit_of_measurement = runtime.hass.config.currency

    def _rows(self) -> list[dict[str, Any]]:
        rows = self.runtime.comparison.ranking(_today())
        current = in_use_title(self.runtime)
        mine = next((r for r in rows if r["title"] == current), None)
        results = self.runtime.comparison.results(_today())
        for place, row in enumerate(rows, start=1):
            row["rank"] = place
            slug = str(results[row["entry_id"]]["slug"]).removeprefix("uta_")
            row["entity_id"] = f"sensor.uba_electricity_{slug}_bill_estimate_total"
            row["start"] = (results[row["entry_id"]]["metered"]["total"] or {}).get("start")
            row["in_use"] = row is mine
            row["vs_in_use"] = round(row["this_bill"] - mine["this_bill"], 2) if mine else None
        return rows

    @property
    def available(self) -> bool:
        return bool(self._rows())

    @property
    def native_value(self) -> float | None:
        rows = self._rows()
        mine = next((r for r in rows if r["in_use"]), None)
        if not rows or mine is None:
            return None
        return round(max(0.0, mine["this_bill"] - rows[0]["this_bill"]), 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rows = self._rows()
        mine = next((r for r in rows if r["in_use"]), None)
        results = self.runtime.comparison.results(_today())
        lines = {}
        for row in rows:
            last = results[row["entry_id"]]["metered"]["last_bill"]
            lines[row["title"]] = bill_lines(last)
            if row["in_use"]:
                lines["Your plan"] = bill_lines(last)
        this, last = self.runtime.total("bill"), self.runtime.total("last_bill")
        return {
            "cheapest_plan": rows[0]["title"] if rows else None,
            "saving_this_bill": self.native_value,
            "rank": mine["rank"] if mine else None,
            "plans_compared": len(rows),
            "plans": [{"plan": r["title"], **{k: v for k, v in r.items() if k not in ("title", "entry_id")}}
                      for r in rows],
            "top_plans": [{"plan": r["title"], "bill": r["this_bill"], "yours": r["in_use"]} for r in rows],
            "plan_lines": lines,
            # Your bill as counted (the prices in use each day), for the card's Actual row
            "actual": {"this_bill": round(this.bill_actual, 2), "last_bill": round(last.bill_actual, 2)},
        }


class PlanBillSensor(UbaSensor):
    """What one plan comes to on your usage: this bill so far (`total`) or the last bill, with what it would be
    without the battery and without solar or battery."""

    _attr_icon = "mdi:receipt-text-check"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2

    def __init__(self, runtime, entry_id: str, info: dict[str, Any], which: str) -> None:  # noqa: ANN001
        super().__init__(runtime, f"plan_{entry_id}_bill_estimate_{which}", UTILITY_ELECTRICITY, group="plans")
        self.plan_entry_id, self.which = entry_id, which
        slug = str(info["slug"]).removeprefix("uta_")
        self.entity_id = f"sensor.uba_electricity_{slug}_bill_estimate_{which}"
        self._attr_name = f"Electricity Plans {info['title']} - {'This Bill' if which == 'total' else 'Last Bill'}"
        self._attr_native_unit_of_measurement = runtime.hass.config.currency
        if which == "total":
            self._attr_state_class = SensorStateClass.TOTAL

    def _bills(self) -> dict[str, Any]:
        result = self.runtime.comparison.results(_today()).get(self.plan_entry_id) or {}
        return {s: (result.get(s) or {}).get(self.which) for s in ("metered", "without_battery", "without_der")}

    @property
    def native_value(self) -> float | None:
        bill = self._bills()["metered"]
        return None if bill is None else bill["total"]

    @property
    def last_reset(self) -> datetime | None:
        bill = self._bills()["metered"]
        if self.which != "total" or bill is None:
            return None
        return dt_util.start_of_local_day(date.fromisoformat(bill["start"]))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        bills = self._bills()
        metered = bills["metered"] or {}
        return {
            **{k: v for k, v in metered.items() if k != "total"},
            "without_battery": (bills["without_battery"] or {}).get("total"),
            "without_solar_or_battery": (bills["without_der"] or {}).get("total"),
        }


class GasCheapestPlanSensor(UbaSensor):
    """Which gas plan would have cost least this gas bill so far on the gas counted here. State: what switching would
    have saved against the gas plan in use (0 when you're on it)."""

    _attr_icon = "mdi:podium-gold"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2

    def __init__(self, runtime) -> None:  # noqa: ANN001
        super().__init__(runtime, "cheapest_plan", UTILITY_GAS, group="plans")
        self._attr_name = "Gas Plans Cheapest Plan"
        self._attr_native_unit_of_measurement = runtime.hass.config.currency

    def _rows(self) -> list[dict[str, Any]]:
        in_use = self.runtime.gas.options.get(CONF_GAS_PLAN)
        last = self.runtime.gas.plan_bills("last_bill")
        rows = []
        for entry_id, item in self.runtime.gas.plan_bills("total").items():
            if item["bill"] is None:
                continue
            before = (last.get(entry_id) or {}).get("bill")
            rows.append({"plan": item["title"], "entry_id": entry_id, "in_use": entry_id == in_use,
                         "this_bill": item["bill"]["total"], "last_bill": before["total"] if before else None,
                         "complete": item["bill"]["complete"], "start": item["bill"]["from"],
                         "entity_id": f"sensor.uba_gas_{str(item['slug']).removeprefix('uta_')}_bill_estimate_total"})
        rows.sort(key=lambda r: r["this_bill"])
        mine = next((r for r in rows if r["in_use"]), None)
        for place, row in enumerate(rows, start=1):
            row["rank"] = place
            row["vs_in_use"] = round(row["this_bill"] - mine["this_bill"], 2) if mine else None
        return rows

    @property
    def available(self) -> bool:
        return bool(self._rows())

    @property
    def native_value(self) -> float | None:
        rows = self._rows()
        mine = next((r for r in rows if r["in_use"]), None)
        return None if not rows or mine is None else round(max(0.0, mine["this_bill"] - rows[0]["this_bill"]), 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rows = self._rows()
        mine = next((r for r in rows if r["in_use"]), None)
        return {"cheapest_plan": rows[0]["plan"] if rows else None, "saving_this_bill": self.native_value,
                "rank": mine["rank"] if mine else None, "plans_compared": len(rows),
                "plans": [{k: v for k, v in r.items() if k != "entry_id"} for r in rows]}


class GasPlanBillSensor(UbaSensor):
    """What one gas plan comes to on the gas counted here: this gas bill so far (`total`) or the last one."""

    _attr_icon = "mdi:receipt-text-check"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_suggested_display_precision = 2

    def __init__(self, runtime, entry_id: str, info: dict[str, Any], which: str) -> None:  # noqa: ANN001
        super().__init__(runtime, f"plan_{entry_id}_bill_estimate_{which}", UTILITY_GAS, group="plans")
        self.plan_entry_id, self.which = entry_id, which
        slug = str(info["slug"]).removeprefix("uta_")
        self.entity_id = f"sensor.uba_gas_{slug}_bill_estimate_{which}"
        self._attr_name = f"Gas Plans {info['title']} - {'This Bill' if which == 'total' else 'Last Bill'}"
        self._attr_native_unit_of_measurement = runtime.hass.config.currency
        if which == "total":
            self._attr_state_class = SensorStateClass.TOTAL

    def _bill(self) -> dict[str, Any] | None:
        return (self.runtime.gas.plan_bills(self.which).get(self.plan_entry_id) or {}).get("bill")

    @property
    def native_value(self) -> float | None:
        bill = self._bill()
        return None if bill is None else bill["total"]

    @property
    def last_reset(self) -> datetime | None:
        bill = self._bill()
        if self.which != "total" or bill is None:
            return None
        return dt_util.start_of_local_day(date.fromisoformat(bill["from"]))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {k: v for k, v in (self._bill() or {}).items() if k != "total"}
