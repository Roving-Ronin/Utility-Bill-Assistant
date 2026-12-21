"""An electricity bill line by line: a kWh box for each of the plan in use's periods, checked period by period.

The plan in use is Utility Tariff Assistant's (its Plan select, `plan_sensors.in_use_title`); its pinned plan names the
periods a retailer bills by (Peak, Off-peak, Free, Super FiT...). The kWh the meters counted for each come from the
plan comparison's meters for that plan (`comparison.Comparison`), as metered.
"""

from __future__ import annotations

from datetime import date
from typing import Any

#: Bill streams, as the plan names them, and how the form says them
STREAMS = {"import": "Bought", "export": "Sold"}


def _cents(rate: float) -> str:
    """A $/kWh rate as the bill prints it: 45.331c, 0c."""
    return f"{rate * 100:.3f}".rstrip("0").rstrip(".") + "c"


def _rate_text(period: dict[str, Any], names: dict[str, str]) -> str:
    if (tiers := period.get("tiers")) is None:
        return f"{_cents(float(period.get('rate') or 0))}/kWh"
    reset = {"day": "a day", "month": "a month", "bill": "a bill"}.get(period.get("tier_reset", "day"), "")
    parts = []
    for tier in tiers:
        if "use_period" in tier:
            parts.append(f"then {names.get(tier['use_period'], tier['use_period'])}'s rate")
        elif tier.get("up_to_kwh") is not None:
            parts.append(f"{_cents(float(tier['rate']))} for the first {tier['up_to_kwh']:g} kWh {reset}".rstrip())
        else:
            parts.append(f"then {_cents(float(tier['rate']))}")
    return ", ".join(parts)


def bill_fields(plan: dict[str, Any] | None) -> dict[str, tuple[str, str, str]]:
    """The form's kWh boxes for a plan: label -> (stream, period id, period name). Empty when the plan's periods
    can't be read (no plan in use, a plan with versions only): the form keeps its two totals then."""
    out: dict[str, tuple[str, str, str]] = {}
    for stream, word in STREAMS.items():
        periods = ((plan or {}).get(stream) or {}).get("periods") or []
        names = {p["id"]: p.get("name") or p["id"] for p in periods}
        for period in periods:
            name = names[period["id"]]
            out[f"{word}: {name} ({_rate_text(period, names)})"] = (stream, period["id"], name)
    return out


def read_fields(fields: dict[str, tuple[str, str, str]], user_input: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The boxes filled in: stream -> period id -> {name, kwh}. A box left empty isn't on the bill."""
    out: dict[str, dict[str, Any]] = {}
    for label, (stream, period_id, name) in fields.items():
        if (kwh := user_input.get(label)) is not None:
            out.setdefault(stream, {})[period_id] = {"name": name, "kwh": float(kwh)}
    return out


def counted_by_period(meter: Any, start: date, end: date) -> tuple[dict[str, dict[str, float]], int]:
    """What a plan's meter (`compare.PlanMeter`, as metered) counted per stream and period over `start`..`end`, and on
    how many of those days: finished days from each ledger's history, today from its day bucket."""
    out: dict[str, dict[str, float]] = {}
    covered: set[date] = set()
    for stream in STREAMS:
        ledger = meter.ledgers.get(stream)
        if ledger is None:
            continue
        buckets = list(ledger.history.values())
        if (today := ledger.buckets.get("day")) is not None:
            buckets.append(today)
        for bucket in buckets:
            if start <= bucket.start <= end:
                covered.add(bucket.start)
                for period_id, kwh in bucket.kwh.items():
                    out.setdefault(stream, {})[period_id] = out.get(stream, {}).get(period_id, 0.0) + kwh
    return out, len(covered)


def compare_periods(
    periods: dict[str, dict[str, Any]], counted: dict[str, dict[str, float]] | None
) -> list[dict[str, Any]]:
    """Each period on the bill beside what was counted: stream, period, name, bill kWh, counted kWh, difference."""
    rows = []
    for stream, by_period in periods.items():
        for period_id, item in by_period.items():
            mine = None if counted is None else round((counted.get(stream) or {}).get(period_id, 0.0), 2)
            rows.append({
                "stream": stream, "period": period_id, "name": item["name"], "bill_kwh": round(item["kwh"], 2),
                "counted_kwh": mine, "difference_kwh": None if mine is None else round(item["kwh"] - mine, 2),
            })
    return rows


def price_lines(plan: dict[str, Any], periods: dict[str, dict[str, Any]], days: int) -> float | None:
    """What the bill's lines come to on the plan (`priced_lines`' total)."""
    priced = priced_lines(plan, periods, days)
    return None if priced is None else priced["total"]


def priced_lines(plan: dict[str, Any], periods: dict[str, dict[str, Any]], days: int) -> dict[str, Any] | None:
    """The bill's lines on the plan, as a bill sets them out: each line's kWh at its period's rate (a capped period's
    first step up to the cap, per day x the bill's days or once a bill, then the next rate), each rounded to the cent,
    sold lines negative; the daily supply charge for the days; the total. None when a line's period isn't in the plan
    any more."""
    lines: list[dict[str, Any]] = []
    for stream, sign in (("import", 1.0), ("export", -1.0)):
        by_id = {p["id"]: p for p in ((plan.get(stream) or {}).get("periods") or [])}
        names = {p["id"]: p.get("name") or p["id"] for p in by_id.values()}
        for period_id, item in (periods.get(stream) or {}).items():
            if (period := by_id.get(period_id)) is None:
                return None
            kwh = float(item["kwh"])
            lines.append({
                "stream": stream, "period": period_id, "name": item.get("name") or names[period_id], "kwh": kwh,
                "rate": _rate_text(period, names), "cost": sign * round(_line_cost(period, by_id, kwh, days), 2),
            })
    supply = plan.get("supply_charge") or {}
    rate = float(supply.get("rate") or 0.0) if supply.get("unit", "per_day") == "per_day" else 0.0
    supply_cost = round(rate * days, 2)
    total = round(sum(line["cost"] for line in lines) + supply_cost, 2)
    return {"lines": lines, "supply": {"days": days, "rate": rate, "cost": supply_cost}, "total": total}


def _line_cost(period: dict[str, Any], by_id: dict[str, dict[str, Any]], kwh: float, days: int) -> float:
    tiers = period.get("tiers")
    if tiers is None:
        return kwh * float(period.get("rate") or 0.0)
    cost, left = 0.0, kwh
    per = days if period.get("tier_reset", "day") == "day" else 1
    for tier in tiers:
        if left <= 0:
            break
        if "use_period" in tier:
            other = by_id.get(tier["use_period"]) or {}
            return cost + left * float(other.get("rate") or 0.0)
        take = left if tier.get("up_to_kwh") is None else min(left, float(tier["up_to_kwh"]) * per)
        cost += take * float(tier["rate"])
        left -= take
    return cost


def counted_bill(meter: Any, start: date, end: date) -> float:
    """What a plan's meter (as metered) priced over `start`..`end`: bought less sold, plus each day's supply charge."""
    total = 0.0
    for stream, sign in (("import", 1.0), ("export", -1.0)):
        if (ledger := meter.ledgers.get(stream)) is None:
            continue
        buckets = list(ledger.history.values())
        if (today := ledger.buckets.get("day")) is not None:
            buckets.append(today)
        total += sign * sum(b.total_cost for b in buckets if start <= b.start <= end)
    day = start
    while day <= end:
        total += meter.resolver.plan_for(day).supply_charge
        day = date.fromordinal(day.toordinal() + 1)
    return round(total, 2)


def period_lines(rows: list[dict[str, Any]]) -> str:
    """The check, a line a period, for the form's closing message."""
    lines = []
    for row in rows:
        word = STREAMS[row["stream"]]
        if row["counted_kwh"] is None:
            lines.append(f"- {word} {row['name']}: bill {row['bill_kwh']:g} kWh (not counted on this plan)")
        else:
            lines.append(f"- {word} {row['name']}: bill {row['bill_kwh']:g} kWh, counted {row['counted_kwh']:g} kWh "
                         f"({row['difference_kwh']:+g})")
    return "\n".join(lines)

