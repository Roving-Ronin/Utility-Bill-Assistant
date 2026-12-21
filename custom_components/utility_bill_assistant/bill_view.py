"""What the dashboard's This bill page reads off the Bill sensors (This Bill and Last Bill): the bill line by line, day
by day and bill by bill.

The days and bills are UBA's own count (each day's bill, as the Bill sensors add it up). The lines are the plan in
use's periods (Peak, Off-peak, a feed-in...) from the plan comparison's meter for it, as metered, at the plan's rates:
the price sensors don't say which period a kWh was in. So the lines' total is the bill at the plan's rates, which can
differ a little from the Bill (priced from the price sensors) when they don't agree.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .runtime import Runtime

#: How many bills Bill by bill goes back
MAX_BILLS = 12
SUPPLY = "Supply charge"


def _names(plan: dict[str, Any], stream: str) -> dict[str, str]:
    return {p["id"]: p.get("name") or p["id"] for p in ((plan.get(stream) or {}).get("periods") or [])}


def lines_by_day(runtime: Runtime, start: date, end: date) -> dict[date, dict[str, float]] | None:
    """Each day's cost per line on the plan in use: a bought period's cost, a sold period's (negative, "Feed-in:
    ..."), the supply charge. None without a plan in use the comparison prices."""
    from .plan_sensors import in_use_title  # noqa: PLC0415

    found = runtime.comparison.by_title(in_use_title(runtime))
    if found is None:
        return None
    _entry, plan, meter = found
    out: dict[date, dict[str, float]] = {}
    for stream, sign, prefix in (("import", 1.0, ""), ("export", -1.0, "Feed-in: ")):
        if (ledger := meter.ledgers.get(stream)) is None:
            continue
        names = _names(plan, stream)
        buckets = list(ledger.history.values())
        if (today := ledger.buckets.get("day")) is not None:
            buckets.append(today)
        for bucket in buckets:
            if not start <= bucket.start <= end:
                continue
            day = out.setdefault(bucket.start, {})
            for period_id, cost in bucket.cost.items():
                if abs(cost) < 0.00005 and bucket.kwh.get(period_id, 0) < 0.0005:
                    continue
                name = prefix + names.get(period_id, period_id)
                day[name] = day.get(name, 0.0) + sign * cost
    for day in list(out):
        out[day][SUPPLY] = meter.resolver.plan_for(day).supply_charge
    return out


def _sum(by_day: dict[date, dict[str, float]]) -> dict[str, float]:
    total: dict[str, float] = {}
    for lines in by_day.values():
        for name, cost in lines.items():
            total[name] = total.get(name, 0.0) + cost
    return total


def _days(runtime: Runtime, start: date, end: date, by_day: dict[date, dict[str, float]] | None) -> list[dict[str, Any]]:
    """Each counted day: its date, its bill (UBA's count) and its lines on the plan."""
    out = []
    day = start
    while day <= end:
        if (counted := runtime.ledger.days.get(day.isoformat())) is not None:
            lines = (by_day or {}).get(day, {})
            out.append({"date": day.isoformat(), "total": round(counted.bill_actual, 2),
                        "lines": {k: round(v, 2) for k, v in lines.items()}})
        day += timedelta(days=1)
    return out


def this_bill(runtime: Runtime) -> dict[str, Any]:
    """This Bill's attributes for the page: the period and its days, the lines so far, where they're heading and the
    last bill's, each line's change, each day."""
    from homeassistant.util import dt as dt_util  # noqa: PLC0415

    cycle = runtime.cycle()
    today = dt_util.now().date()
    start = cycle.start(today)
    nxt = cycle.next_start(start)
    in_period = (nxt - start).days
    last_start, last_end = cycle.previous_start(start), start - timedelta(days=1)
    now_lines = lines_by_day(runtime, start, today)
    last_lines = lines_by_day(runtime, last_start, last_end)
    days = _days(runtime, start, today, now_lines)
    priced = len(days)
    out: dict[str, Any] = {
        "period_start": start.isoformat(), "next_period_start": nxt.isoformat(), "days_in_period": in_period,
        "days_left": max((nxt - today).days - 1, 0), "days_priced": priced, "days": days,
        "projected_bill": _round(runtime.estimate().get("estimate")),
    }
    if now_lines is None:
        out |= {"rows": [], "lines": []}
        return out
    paid = _sum(now_lines)
    priced = len(now_lines)  # the days the lines cover
    last = _sum(last_lines) if last_lines else {}
    last_whole = bool(last_lines) and len(last_lines) == (start - last_start).days
    rows = []
    for name in sorted(set(paid) | set(last), key=lambda n: (n == SUPPLY, n.startswith("Feed-in"), n)):
        so_far = paid.get(name, 0.0)
        projected = so_far / priced * in_period if priced else None
        before = last.get(name, 0.0) if last_whole else None
        rows.append({"line": name, "paid": round(so_far, 2), "projected": _round(projected), "last": _round(before),
                     "change": _round(projected - before) if projected is not None and before is not None else None})
    total_paid = sum(r["paid"] for r in rows)
    total_projected = sum(r["projected"] for r in rows) if priced else None
    total_last = sum(last.values()) if last_whole else None
    rows.append({"line": "Total at your plan's rates", "total": True, "paid": round(total_paid, 2),
                 "projected": _round(total_projected), "last": _round(total_last),
                 "change": _round(total_projected - total_last)
                 if total_projected is not None and total_last is not None else None})
    out["rows"] = rows
    out["lines"] = [{"line": name, "paid": round(cost, 2)} for name, cost in sorted(paid.items(), key=lambda x: -x[1])]
    return out


def last_bill(runtime: Runtime) -> dict[str, Any]:
    """Last Bill's attributes for the page: its days, and the bills before it (up to twelve, oldest first) with what
    they came to a day."""
    from homeassistant.util import dt as dt_util  # noqa: PLC0415

    cycle = runtime.cycle()
    today = dt_util.now().date()
    start = cycle.previous_start(cycle.start(today))
    end = cycle.start(today) - timedelta(days=1)
    bills = []
    first = runtime.ledger.first_day()
    b_start, b_end = start, end
    while first is not None and b_end >= first and len(bills) < MAX_BILLS:
        span = (b_end - b_start).days + 1
        recorded = sum(1 for k in runtime.ledger.days if b_start.isoformat() <= k <= b_end.isoformat())
        if recorded:
            total = runtime.ledger.total(start=b_start, end=b_end).bill_actual
            bills.append({"period_start": b_start.isoformat(), "period_end": b_end.isoformat(),
                          "total": round(total, 2), "days_recorded": recorded, "days_in_period": span,
                          "whole": recorded == span, "per_day": round(total / span, 2)})
        b_end = b_start - timedelta(days=1)
        b_start = cycle.previous_start(b_start)
    bills.reverse()
    whole = [b for b in bills if b["whole"]]
    days = sum(b["days_in_period"] for b in whole)
    return {
        "period_start": start.isoformat(),
        "days": _days(runtime, start, end, lines_by_day(runtime, start, end)),
        "bills": bills,
        "bills_per_day": {"cost": round(sum(b["total"] for b in whole) / days, 2), "days": days} if days else None,
    }


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 2)
