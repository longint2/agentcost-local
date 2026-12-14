"""Build daily aggregates for an offline date range picker."""

import calendar
import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal


def cycle_start(last, renewal):
    def anchor(year, month):
        return date(year, month, min(renewal, calendar.monthrange(year, month)[1]))

    current = anchor(last.year, last.month)
    if current <= last:
        return current
    previous = current.replace(day=1) - timedelta(days=1)
    return anchor(previous.year, previous.month)


def monthly_fee(settings, plans):
    if not settings:
        return None
    annual = settings["billing"] == "year"
    plan = plans.get(settings["plan"])
    price = settings["fee"] or (plan[2 if annual else 1] if plan else None)
    if price is None:
        return None
    monthly = Decimal(str(price)) * int(settings["seats"]) / (12 if annual else 1)
    cents = int((monthly * 100).to_integral_value(rounding=ROUND_HALF_UP))
    return cents if 0 <= cents < 2**53 else None


def statement(data):
    shared = data.get("shared", False)
    settings = {} if shared else data.get("subscription", {})
    rows = [r for r in data.get("rows", []) if not settings or r["tool"] == settings["tool"]]
    if not rows:
        raise ValueError("No usage for this subscription")
    last = date.fromisoformat(max(r["day"] for r in rows))
    start = cycle_start(last, int(settings.get("renew", 1))).isoformat()
    # A reduced report must not disclose older activity through the picker.
    if shared:
        rows = [r for r in rows if r["day"] >= start]
    tools = sorted({r["tool"] for r in rows})
    by_tool = shared or len(tools) > 1
    rates = data.get("rates", {})
    fields = ("input", "read", "write", "output")
    days = defaultdict(list)
    for row in rows:
        days[row["day"]].append(row)

    # Never include projects, per-request rows, or model names in a tool breakdown.
    history = {}
    missing_ids = {}
    for day, entries in sorted(days.items()):
        counts = dict.fromkeys(fields, 0)
        costs = dict.fromkeys(fields, 0.0)
        usage = defaultdict(int)
        amounts = defaultdict(float)
        missing = set()
        unpriced = defaultdict(int)
        for r in entries:
            key = r["tool"] if by_tool else r["model"]
            size = sum(r[k] for k in fields)
            usage[key] += size
            if shared:
                continue
            rate = rates.get(r["model"])
            if rate is None or r.get("cost") is None:
                unpriced[key] += size
                missing.add(missing_ids.setdefault(r["model"], len(missing_ids)))
            else:
                amounts[key] += r["cost"]
            for k in fields:
                counts[k] += r[k]
                if rate is not None:
                    costs[k] += r[k] * rate[k] / 1e6
        item = {"usage": usage}
        history[day] = item
        if shared:
            continue
        item["counts"] = counts
        if any(r["tool"] == "Antigravity" for r in entries):
            item["antigravity"] = True
        if missing:
            item["missing"] = sorted(missing)
            item["unpriced"] = unpriced
        if any(r["project"] == "Uncertain origin" for r in entries):
            item["uncertain"] = True
        subtotal = sum(amounts.values())
        if not math.isfinite(subtotal) or subtotal >= (2**53 - 1) / 100:
            item["overflow"] = True
        elif amounts:
            item["amounts"] = amounts
            if not missing:
                item["costs"] = costs

    result = {
        "first": min(d for d in days if d >= start),
        "last": last.isoformat(),
        "earliest": min(days),
        "tools": tools,
        "byTool": by_tool,
        "history": history,
        "shared": shared,
        "demo": data.get("demo", False),
        "utc": data.get("utc", False),
    }
    if not shared:
        stats = data.get("stats", {})
        result.update(
            incomplete=bool(stats.get("invalid") or stats.get("unreadable")),
            skipped=stats.get("no_usage", 0),
            compressed=stats.get("compressed_unreadable", 0),
        )
        plans = data.get("catalog", {}).get("plans", {})
        if not result["incomplete"] and all(
            "costs" in item and not item.get("uncertain")
            for d, item in history.items()
            if d >= start
        ):
            result["fee"] = monthly_fee(settings, plans)
            if not by_tool and not result["demo"]:
                result["monthly"] = [
                    [name, monthly] for name, monthly, _ in plans.values() if monthly is not None
                ]
    return result
