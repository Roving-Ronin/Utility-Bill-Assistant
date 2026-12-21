"""Plan comparison (Option 1 stage 4): every Utility Tariff Assistant electricity plan priced on this home's usage.

Each plan entry's pinned plan (`options.plan`, read at runtime: not UTA's code) gets the Utility Tariff Engine's
`compare.PlanMeter` three times, one per scenario, fed the same intervals the bills are counted from:
- `metered`: grid import and export as recorded;
- `without_battery`: the same solar and no battery (`Interval.without_battery`, the export limit applied);
- `without_der`: no solar or battery, everything the home used bought from the grid.

The comparison keeps its own pointer: fed alongside the bills when it's caught up, and on its own from the last bill's
start when the plans change (a plan added, replaced or removed in Utility Tariff Assistant, or its bill periods).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import hashlib
import json
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from utility_tariff_engine import BillingCycle, Resolver
from utility_tariff_engine.compare import PlanMeter

from .const import UTA_DOMAIN
from .engine.savings import Interval
from .sources import uta_active_options, uta_plans
from .utilities import build_resolver

_LOGGER = logging.getLogger(__name__)
SCENARIOS = ("metered", "without_battery", "without_der")
STREAMS = ("import", "export")


def _plan_entries(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """UTA's electricity plan entries with a pinned plan: entry id -> title, slug and plan."""
    out = {}
    for entry_id, title in uta_plans(hass).items():
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is not None and isinstance(entry.options.get("plan"), dict):
            out[entry_id] = {"title": title, "slug": str(entry.data.get("slug") or entry_id), "plan": entry.options["plan"]}
    return out


def _billing(hass: HomeAssistant, bill_day: int) -> tuple[BillingCycle, dict[str, Any]]:
    """The bill periods, as UTA's Active Tariff has them (else monthly on this entry's bill day), and what they came
    from (for the signature)."""
    options = {k: v for k, v in uta_active_options(hass).items() if k.startswith("billing_")}
    if options:
        return BillingCycle.from_options(options), options
    return BillingCycle(day=bill_day), {"bill_day": bill_day}


class Comparison:
    """Every UTA electricity plan's meters, by plan entry id and scenario."""

    def __init__(self, hass: HomeAssistant, bill_day: int) -> None:
        self.hass = hass
        self.bill_day = bill_day
        self.entries: dict[str, dict[str, Any]] = {}  # plan entry id -> title, slug, plan
        self.meters: dict[str, dict[str, PlanMeter]] = {}
        self.pointer: datetime | None = None  # counted up to here (UTC)
        self._resolvers: dict[str, Resolver] = {}
        self._billing: BillingCycle = BillingCycle(day=bill_day)
        self._billing_source: dict[str, Any] = {}

    # ----- set-up -----

    def current_signature(self) -> str:
        """Changes when a plan is added, replaced or removed, or the bill periods change: the meters start again."""
        _, billing = _billing(self.hass, self.bill_day)
        plans = {k: v["plan"] for k, v in _plan_entries(self.hass).items()}
        return hashlib.sha256(json.dumps([plans, billing], default=str, sort_keys=True).encode()).hexdigest()[:16]

    async def async_prepare(self) -> None:
        """Read UTA's plan entries and build their resolvers (in the executor: time zones and holidays are files)."""
        self.entries = _plan_entries(self.hass)
        self._billing, self._billing_source = _billing(self.hass, self.bill_day)
        self._resolvers = {}
        for entry_id, info in self.entries.items():
            try:
                self._resolvers[entry_id] = await self.hass.async_add_executor_job(build_resolver, info["plan"])
            except (ValueError, KeyError, TypeError) as err:
                _LOGGER.warning("Plan %s can't be priced: %s", info["title"], err)
        self.signature = self.current_signature()

    def reset(self, pointer: datetime | None) -> None:
        """Empty meters, counting from `pointer`."""
        self.meters = {
            entry_id: {s: PlanMeter(resolver, self._billing, STREAMS) for s in SCENARIOS}
            for entry_id, resolver in self._resolvers.items()
        }
        self.pointer = pointer

    def restore(self, saved: dict[str, Any]) -> bool:
        """What `to_dict` saved, when it was saved for these plans. False: they've changed, start again."""
        if not saved or saved.get("signature") != self.signature:
            return False
        self.reset(dt_util.parse_datetime(saved["pointer"]) if saved.get("pointer") else None)
        for entry_id, scenarios in (saved.get("meters") or {}).items():
            for scenario, data in scenarios.items():
                if (meter := self.meters.get(entry_id, {}).get(scenario)) is not None:
                    meter.restore(data)
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "signature": getattr(self, "signature", None),
            "pointer": self.pointer.isoformat() if self.pointer else None,
            "meters": {e: {s: m.to_dict() for s, m in scenarios.items()} for e, scenarios in self.meters.items()},
        }

    def last_bill_start(self, today: date) -> date:
        return self._billing.start_for(self._billing.start_for(today) - timedelta(days=1))

    # ----- counting -----

    def add(self, start: datetime, end: datetime, iv: Interval) -> None:
        """One interval for every plan, three ways."""
        grid_in, grid_out, _curtailed = iv.without_battery()
        usage = {
            "metered": {"import": iv.grid_in, "export": iv.grid_out},
            "without_battery": {"import": grid_in, "export": grid_out},
            "without_der": {"import": iv.home, "export": 0.0},
        }
        for scenarios in self.meters.values():
            for scenario, meter in scenarios.items():
                meter.add(start, end, usage[scenario])

    # ----- results -----

    def by_title(self, title: str | None) -> tuple[str, dict[str, Any], PlanMeter] | None:
        """A compared plan by its entry's title (the plan in use is named by title): entry id, its plan, its meter as
        metered."""
        for entry_id, info in self.entries.items():
            if title and info.get("title") == title and (meter := self.meters.get(entry_id, {}).get("metered")):
                return entry_id, info["plan"], meter
        return None

    def results(self, today: date) -> dict[str, dict[str, Any]]:
        """Each plan's bills: entry id -> title, slug, and per scenario this bill (`total`) and the last."""
        out: dict[str, dict[str, Any]] = {}
        for entry_id, scenarios in self.meters.items():
            info = self.entries.get(entry_id, {})
            out[entry_id] = {
                "title": info.get("title", entry_id),
                "slug": info.get("slug", entry_id),
                **{s: {"total": m.bill(today, "total"), "last_bill": m.bill(today, "last_bill")}
                   for s, m in scenarios.items()},
            }
        return out

    def ranking(self, today: date) -> list[dict[str, Any]]:
        """The plans cheapest first on this bill as metered: title, this bill, last bill, complete, and each other
        scenario's this-bill figure."""
        rows = []
        for entry_id, result in self.results(today).items():
            this = result["metered"]["total"]
            if this is None:
                continue
            last = result["metered"]["last_bill"]
            rows.append({
                "entry_id": entry_id,
                "title": result["title"],
                "this_bill": this["total"],
                "last_bill": last["total"] if last else None,
                "complete": this["complete"],
                "without_battery": (result["without_battery"]["total"] or {}).get("total"),
                "without_der": (result["without_der"]["total"] or {}).get("total"),
            })
        return sorted(rows, key=lambda r: r["this_bill"])


__all__ = ["SCENARIOS", "UTA_DOMAIN", "Comparison"]
