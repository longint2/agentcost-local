"""Local rolling usage summaries. No paths or log identifiers in the output."""

import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from agentcost import FIELDS


def summarize(rows, rates):
    totals = Counter()
    tokens = calls = unpriced = uncertain = 0
    for _, _, project, model, usage in rows:
        calls += 1
        size = sum(usage)
        tokens += size
        if project == "Uncertain origin":
            uncertain += size
        if model not in rates:
            unpriced += size
            continue
        for key, amount in zip(FIELDS, usage):
            totals[model, key] += amount

    # A missing price must not look like a free call. Retain fractional cents
    # for low-volume windows and round only when formatting for a person.
    cost = None
    if calls and not unpriced:
        amount = (
            sum(Decimal(str(rates[m][k])) * n for (m, k), n in totals.items()) / 10**6
        )
        if amount * 100 <= 2**53 - 1:
            cost = float(amount)
    return {
        "tokens": tokens,
        "calls": calls,
        "usd": cost,
        "unpriced_tokens": unpriced,
        "uncertain_tokens": uncertain,
    }


def snapshot(records, stats, rates, now, *, utc=False, demo=False):
    """Rolling windows are (start, now]. Today includes local or UTC midnight."""
    if now.tzinfo is None:
        raise ValueError("Expected a timezone-aware clock")
    clock = now.astimezone(timezone.utc if utc else None)
    # Local midnight can have a different UTC offset than the current instant.
    midnight = datetime.combine(clock.date(), datetime.min.time())
    if utc:
        midnight = midnight.replace(tzinfo=timezone.utc)
    midnight = midnight.astimezone(timezone.utc)
    now = now.astimezone(timezone.utc)
    five = now - timedelta(minutes=5)
    hour = now - timedelta(hours=1)
    recent, hourly, today = [], [], []
    future = 0
    for row in records:
        stamp = row[0]
        if stamp > now:
            future += 1
            continue
        if stamp >= midnight:
            today.append(row)
        if stamp > hour:
            hourly.append(row)
        if stamp > five:
            recent.append(row)

    short = summarize(recent, rates)
    short["tokens_per_minute"] = short["tokens"] / 5 if recent else None
    return {
        "as_of": clock.isoformat(timespec="seconds"),
        "utc": utc,
        "demo": demo,
        "last_5m": short,
        "last_60m": summarize(hourly, rates),
        "today": summarize(today, rates),
        "skipped": sum(stats.get(k, 0) for k in ("invalid", "no_usage", "unreadable")),
        "future": future,
    }


def simulation(tick):
    # Advance one virtual minute per refresh. Never open a log in demo mode.
    start = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    for offset, model, values in [
        (-90, "demo-code", (140000, 90000, 8000, 12000)),
        (-20, "demo-large", (32000, 60000, 0, 8000)),
        (-4, "demo-code", (4500, 11000, 500, 500)),
    ]:
        yield start + timedelta(minutes=offset), "Demo", "sample", model, values
    # Limit the replay to today's records plus the previous hour.
    for n in range(max(0, tick - 1500), tick + 1):
        scale = n % 5 + 1
        values = (3000 * scale, 6000, 0, 1000 * scale)
        yield start + timedelta(minutes=n), "Demo", "sample", "demo-large", values


def display(frame, zh=False):
    def tr(en, cn):
        return cn if zh else en

    def money(usd):
        if usd is None:
            return "--"
        if 0 < usd < 0.005:
            return "<$0.01"
        amount = Decimal(str(usd)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        return f"${amount:,.2f}"

    mode = (
        tr("Demo / synthetic usage", "演示 · 虚构用量")
        if frame["demo"]
        else tr("Local", "本地")
    )
    stamp = frame["as_of"].replace("T", " ")
    lines = [f"AgentCost  /  {mode}  /  {stamp}", ""]
    labels = [
        tr("Last 5m ", "近 5 分钟"),
        tr("Last 60m", "近 1 小时"),
        tr("Today   ", "今天     "),
    ]
    lines.append(
        tr(
            "Period          Tokens    Records    Est. USD",
            "时段             Token     记录数    估算费用",
        )
    )
    windows = [frame[k] for k in ("last_5m", "last_60m", "today")]
    for name, item in zip(labels, windows):
        volume = f"{item['tokens']:,}" if item["calls"] else "--"
        lines.append(
            f"{name}  {volume:>12}  {item['calls']:>9,}  {money(item['usd']):>10}"
        )
    speed = frame["last_5m"]["tokens_per_minute"]
    lines.append("")
    if speed is not None:
        lines.append(
            tr(
                f"5 min average   {speed:,.1f} tokens/min",
                f"近 5 分钟平均   {speed:,.1f} Token/分钟",
            )
        )
    else:
        lines.append(tr("Waiting for recent usage.", "最近 5 分钟暂无记录。"))
    if any(w["unpriced_tokens"] for w in windows):
        lines.append(
            tr(
                "Missing prices. Supply --rates for USD estimates.",
                "部分模型缺少费率，请通过 --rates 配置单价。",
            )
        )
    if any(w["uncertain_tokens"] for w in windows):
        lines.append(
            tr(
                "Uncertain origins may inflate totals.",
                "来源未确定的记录可能导致重复计数。",
            )
        )
    if frame["skipped"] or frame["future"]:
        lines.append(
            tr(
                "Skipped samples/files or future timestamps. Totals may be incomplete.",
                "有样本、文件或未来时间的记录被跳过，合计可能不完整。",
            )
        )
    return "\n".join(lines)


def watch(roots, rates, args, db=None):
    if not args.demo:
        from watch_cache import WatchCache

        cache = WatchCache(roots)
    interval = args.interval or 10
    tick = 0
    redraw = (
        not args.once
        and not args.json
        and sys.stdout.isatty()
        and os.name != "nt"
        and os.environ.get("TERM") != "dumb"
    )
    try:
        if redraw:
            print("\033[?1049h", end="", flush=True)
        while True:
            if args.demo:
                records, stats = list(simulation(tick)), {}
                now = records[-1][0]
            else:
                records, stats = cache.refresh()
                now = datetime.now(timezone.utc)
            current_rates = rates
            if db:
                from catalog import priced_records

                current_rates = rates.copy()
                records = priced_records(records, db, current_rates, rates)
            frame = snapshot(
                records,
                stats,
                current_rates,
                now,
                utc=args.utc or args.demo,
                demo=args.demo,
            )
            if args.json:
                print(json.dumps(frame, allow_nan=False), flush=True)
            else:
                zh = args.lang == "zh"
                output = display(frame, zh)
                if not args.once:
                    hint = (
                        f"每 {interval} 秒刷新 · Ctrl+C 退出"
                        if zh
                        else f"Every {interval}s / Ctrl+C to exit"
                    )
                    output += "\n" + hint + "\n"
                print(("\033[H\033[J" if redraw else "") + output, flush=True)
            if args.once:
                return
            tick += 1
            time.sleep(interval)
    finally:
        if redraw:
            print("\033[?1049l", end="", flush=True)
