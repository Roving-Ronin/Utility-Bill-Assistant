"""What solar and a battery saved: the same home priced three ways.

Each interval (5 minutes live, an hour in a backfill) has the energy the meters recorded and the prices in force.
The home's own use is what came in less what went out:

    home = grid import + solar + battery discharge - grid export - battery charge

and it is priced three ways:

- **actual**: grid import and export as metered, at the plan in use;
- **without battery**: the same solar, no battery. Solar covers the home first and the rest is exported;
- **without solar or battery**: everything the home used comes from the grid, at the plan the household would be on
  without them (often a different plan: no feed-in, maybe a flat rate), which defaults to the plan in use.

Battery saving = without battery - actual (same plan, same supply charge). Solar saving = without solar or battery
(with that plan's supply charge) - without battery (with the actual supply charge). They add up to the total saving,
so the bill without solar or battery is always the actual bill plus the total saving.

A grid export limit (a fixed cap, or a dynamic one under CSIP-AUS) caps what "without battery" can export: the
rest of the spare solar is curtailed and earns nothing. Where the battery soaked up solar the limit would have
spilled, that's part of the battery's saving. The actual bill needs no cap: the meters already show it.

Interval-level only: the battery is judged by what the grid would have done in the same interval without it. At an
hour's resolution, solar that covered the home in one half of the hour and was exported in the other counts as having
covered it, so backfilled hours slightly favour solar. Tiered prices and caps are priced at the rate the price
sensors showed for the actual usage.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from dataclasses import asdict, dataclass, field, fields
from datetime import date, timedelta

#: Readings this far below zero (in kWh) are meter timing, not a household exporting more than it has.
HOME_TOLERANCE = 0.05


@dataclass(frozen=True)
class Interval:
    """One interval's energy (kWh) and prices ($/kWh, None when no price was recorded)."""

    grid_in: float = 0.0
    grid_out: float = 0.0
    solar: float = 0.0
    charge: float = 0.0
    discharge: float = 0.0
    import_price: float | None = None
    export_price: float | None = None
    #: The plan without solar or battery; None = the plan in use
    alt_import_price: float | None = None
    #: kWh the grid connection could take in this interval (the export limit x its length); None = no limit
    export_cap: float | None = None

    @property
    def home(self) -> float:
        """What the home used. Clamped at zero: meters reporting at slightly different moments can dip below it."""
        return max(0.0, self.grid_in + self.solar + self.discharge - self.grid_out - self.charge)

    @property
    def mismatch(self) -> float:
        """kWh the meters disagree by, when the home would come out negative."""
        raw = self.grid_in + self.solar + self.discharge - self.grid_out - self.charge
        return -raw if raw < 0 else 0.0

    def without_battery(self) -> tuple[float, float, float]:
        """(grid import, grid export, solar curtailed) with the same solar and no battery."""
        net = self.home - self.solar
        if net >= 0:
            return net, 0.0, 0.0
        spare = -net
        if self.export_cap is None or spare <= self.export_cap:
            return 0.0, spare, 0.0
        cap = max(0.0, self.export_cap)
        return 0.0, cap, spare - cap


@dataclass
class Day:
    """One local day's totals. Energy in kWh, money in the plan's currency."""

    home: float = 0.0
    grid_in: float = 0.0
    grid_out: float = 0.0
    solar: float = 0.0
    charge: float = 0.0
    discharge: float = 0.0
    #: Energy cost (import less feed-in), no supply charge
    cost_actual: float = 0.0
    cost_no_battery: float = 0.0
    cost_no_solar: float = 0.0
    #: Daily supply charge: the plan in use, and the plan without solar or battery
    supply_actual: float = 0.0
    supply_alt: float = 0.0
    #: kWh in intervals with no price recorded (left out of the costs), and meter disagreement
    unpriced: float = 0.0
    mismatch: float = 0.0
    #: Solar the export limit would have curtailed without the battery (kWh)
    curtailed_no_battery: float = 0.0
    #: What the actual export earned (in the bill as a credit; shown apart)
    export_earned: float = 0.0
    #: The home's use in each local hour (kWh), for the always-on use
    hours: list[float] = field(default_factory=lambda: [0.0] * 24)
    #: Investments that replace something (an EV for petrol, a heat pump for gas): id -> [kWh used, saving]
    extras: dict[str, list[float]] = field(default_factory=dict)

    def add_extra(self, key: str, kwh: float, saving: float) -> None:
        kwh_so_far, saving_so_far = self.extras.get(key, [0.0, 0.0])
        self.extras[key] = [kwh_so_far + kwh, saving_so_far + saving]

    def add(self, iv: Interval, hour: int | None = None) -> None:
        """Count one interval (`hour`: the local hour it starts in)."""
        home = iv.home
        self.home += home
        if hour is not None:
            self.hours[hour] += home
        self.grid_in += iv.grid_in
        self.grid_out += iv.grid_out
        self.solar += iv.solar
        self.charge += iv.charge
        self.discharge += iv.discharge
        self.mismatch += iv.mismatch if iv.mismatch > HOME_TOLERANCE else 0.0
        nb_in, nb_out, curtailed = iv.without_battery()
        self.curtailed_no_battery += curtailed
        if iv.import_price is None:
            self.unpriced += home
            return
        export = iv.export_price or 0.0
        alt = iv.import_price if iv.alt_import_price is None else iv.alt_import_price
        self.cost_actual += iv.grid_in * iv.import_price - iv.grid_out * export
        self.export_earned += iv.grid_out * export
        self.cost_no_battery += nb_in * iv.import_price - nb_out * export
        self.cost_no_solar += home * alt

    # Bills and savings
    @property
    def bill_actual(self) -> float:
        return self.cost_actual + self.supply_actual

    @property
    def bill_no_battery(self) -> float:
        return self.cost_no_battery + self.supply_actual

    @property
    def bill_no_solar(self) -> float:
        return self.cost_no_solar + self.supply_alt

    @property
    def saving_battery(self) -> float:
        return self.bill_no_battery - self.bill_actual

    @property
    def saving_solar(self) -> float:
        return self.bill_no_solar - self.bill_no_battery

    @property
    def saving_total(self) -> float:
        return self.bill_no_solar - self.bill_actual

    def merge(self, other: Day) -> None:
        for f in fields(self):
            if f.name == "hours":
                self.hours = [a + b for a, b in zip(self.hours, other.hours, strict=True)]
            elif f.name == "extras":
                for key, (kwh, saving) in other.extras.items():
                    self.add_extra(key, kwh, saving)
            else:
                setattr(self, f.name, getattr(self, f.name) + getattr(other, f.name))

    @property
    def always_on(self) -> float | None:
        """The day's quietest hour (kWh in an hour = average kW): what's always on. None with no hour counted."""
        counted = [h for h in self.hours if h > 0]
        return min(counted) if len(counted) == 24 else None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {k: round(v, 6) for k, v in asdict(self).items() if k not in ("hours", "extras")}
        out["hours"] = [round(h, 6) for h in self.hours]
        if self.extras:
            out["extras"] = {k: [round(a, 6), round(b, 6)] for k, (a, b) in self.extras.items()}
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Day:
        names = {f.name for f in fields(cls)} - {"hours", "extras"}
        day = cls(**{k: float(v) for k, v in data.items() if k in names})
        hours = data.get("hours")
        if isinstance(hours, list) and len(hours) == 24:
            day.hours = [float(h) for h in hours]
        day.extras = {k: [float(v[0]), float(v[1])] for k, v in (data.get("extras") or {}).items()}
        return day


@dataclass
class Ledger:
    """Day totals by local date (ISO string keys, so it saves as JSON as it is)."""

    days: dict[str, Day] = field(default_factory=dict)

    def day(self, day: date) -> Day:
        return self.days.setdefault(day.isoformat(), Day())

    def total(self, start: date | None = None, end: date | None = None) -> Day:
        """Sum of the days from `start` to `end`, both included (None = open)."""
        out = Day()
        for key, d in self.days.items():
            if (start is None or key >= start.isoformat()) and (end is None or key <= end.isoformat()):
                out.merge(d)
        return out

    def first_day(self) -> date | None:
        return date.fromisoformat(min(self.days)) if self.days else None

    def as_dict(self) -> dict[str, dict[str, Any]]:
        return {k: self.days[k].as_dict() for k in sorted(self.days)}

    def always_on(self, end: date, days: int = 7) -> float | None:
        """Average of the quietest hour of each full day in the `days` days to `end` (kW)."""
        values = []
        for n in range(days):
            day = self.days.get((end - timedelta(days=n)).isoformat())
            if day and (v := day.always_on) is not None:
                values.append(v)
        return sum(values) / len(values) if values else None

    @classmethod
    def from_dict(cls, data: dict[str, dict[str, Any]]) -> Ledger:
        return cls({k: Day.from_dict(v) for k, v in data.items()})


SAVINGS = {"solar": "saving_solar", "battery": "saving_battery", "total": "saving_total"}


@dataclass(frozen=True)
class Payback:
    """How far an installation has paid for itself."""

    cost: float
    saved: float
    #: Average saving a day over the recent stretch (None: too little history)
    per_day: float | None
    #: Projected date it's paid for (None: not paying back, or no estimate)
    paid_on: date | None

    @property
    def percent(self) -> float | None:
        return None if self.cost <= 0 else 100 * self.saved / self.cost

    @property
    def remaining(self) -> float:
        return max(0.0, self.cost - self.saved)


#: Days of history the payback projection averages over, and the fewest it needs
PAYBACK_WINDOW = 365
PAYBACK_MIN_DAYS = 7


def payback(
    ledger: Ledger,
    which: str,
    cost: float,
    installed: date | None,
    today: date,
    saved_before: float = 0.0,
) -> Payback:
    """Payback of `which` ("solar", "battery", "total", or an investment's id) from its install date: saved so far (plus what it saved
    before the history starts) and the projected date, from the average of the last `PAYBACK_WINDOW` days counted
    (up to yesterday, as today is still running)."""
    attr = SAVINGS.get(which)
    def value(d: Day) -> float:
        if attr:
            return getattr(d, attr)
        return d.extras.get(which, [0.0, 0.0])[1]

    counted = [
        (date.fromisoformat(k), value(d))
        for k, d in ledger.days.items()
        if installed is None or k >= installed.isoformat()
    ]
    saved = saved_before + sum(v for _, v in counted)
    recent = [v for day, v in counted if today - timedelta(days=PAYBACK_WINDOW) <= day < today]
    per_day = sum(recent) / len(recent) if len(recent) >= PAYBACK_MIN_DAYS else None
    paid_on: date | None = None
    if cost > 0 and per_day is not None:
        if saved >= cost:
            paid_on = _paid_on(counted, cost - saved_before)
        elif per_day > 0:
            paid_on = today + timedelta(days=int(-(-(cost - saved) // per_day)))
    return Payback(cost=cost, saved=saved, per_day=per_day, paid_on=paid_on)


def _paid_on(counted: Iterable[tuple[date, float]], cost: float) -> date | None:
    """The day the running total first reached `cost` (an installation that has already paid for itself)."""
    running = 0.0
    for day, value in sorted(counted):
        running += value
        if running >= cost:
            return day
    return None
