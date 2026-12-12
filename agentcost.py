#!/usr/bin/env python3
"""Local Codex and Claude Code usage reports. Python 3.9+, standard library."""

import argparse
import hashlib
import json
import math
import os
import random
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath

FIELDS = ("input", "read", "write", "output")


def count(usage, key):
    value = usage.get(key, 0)
    if type(value) is not int or value < 0 or value > 2**53 - 1:
        raise ValueError("bad counter")
    return value


def tokens(usage, codex):
    if not isinstance(usage, dict):
        raise TypeError("invalid usage")
    base = count(usage, "input_tokens")
    read = count(usage, "cached_input_tokens" if codex else "cache_read_input_tokens")
    write = count(usage, "cache_write_input_tokens" if codex else "cache_creation_input_tokens")
    # Codex includes cached input in input_tokens. Claude splits the buckets.
    if codex:
        base -= read + write
    if base < 0:
        raise ValueError("inconsistent input")
    out = count(usage, "output_tokens")
    if codex and "total_tokens" in usage:
        # Older records may account for reasoning separately.
        extra = count(usage, "total_tokens") - base - read - write - out
        if extra and extra == count(usage, "reasoning_output_tokens"):
            out += extra
        elif extra:
            raise ValueError("inconsistent total")
    return base, read, write, out


def project(cwd, names):
    if not cwd:
        return "Unknown project"
    label = hashlib.sha256(cwd.encode()).hexdigest()[:10]
    if names:
        # Logs may have originated on another OS.
        name = PureWindowsPath(cwd).name if "\\" in cwd else Path(cwd).name
        return (name or "Root") + " · " + label
    return "P-" + label


def text(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise TypeError("expected a text field")
    value.encode("utf-8")
    return value


class CodexSession:
    """Track cumulative counters locally, deduplicate across files by session."""

    def __init__(self, session, cwd=""):
        self.id = session
        self.cwd = cwd
        self.model = ""
        self.previous = None
        self.marker = None
        self.epoch = 0

    def sample(self, info, timestamp, stats):
        last = info.get("last_token_usage")
        total = info.get("total_token_usage") or {}
        if not last and not total:
            self.previous = None
            stats["no_usage"] += 1
            return None
        marker = count(total, "total_tokens") if "total_tokens" in total else None
        previous = self.previous
        self.previous = None
        # Some clients only report total_tokens, without the input/output split.
        if "input_tokens" in total and "output_tokens" in total:
            try:
                self.previous = tokens(total, True)
            except ValueError:
                # A malformed aggregate cannot seed the next delta, but a
                # complete per-call sample is still independently useful.
                if not last:
                    raise
            if marker is None and self.previous is not None:
                marker = sum(self.previous)
        if marker is not None:
            if self.marker is not None and marker < self.marker:
                self.epoch += 1
                previous = None
            self.marker = marker

        if last:
            values = tokens(last, True)
        elif self.previous is not None and previous is not None:
            values = tuple(a - b for a, b in zip(self.previous, previous))
            if min(values) < 0:
                stats["no_usage"] += 1
                return None
            if not any(values):
                stats["duplicates"] += 1
                return None
        else:
            # The first cumulative sample may contain inherited usage from
            # before the log starts. Never charge it to the current day.
            stats["no_usage"] += 1
            return None

        if marker is None:
            marker = (timestamp, values)
        return (self.id, self.epoch, marker), values


def scan(handle, path, tool, records, stats, names, utc):
    codex = tool == "Codex"
    session = CodexSession(str(path))
    for index, line in enumerate(handle):
        # Fast path for non-usage records. Do not retain prompt or response data.
        if codex and not any(
            x in line for x in (b'"session_meta"', b'"turn_context"', b'"token_count"')
        ):
            continue
        if not codex and b'"usage"' not in line:
            continue
        try:
            obj = json.loads(line)
            kind = obj.get("type")
            if codex:
                payload = obj.get("payload") or {}
                if kind == "session_meta":
                    ident = text(payload.get("id") or payload.get("session_id"))
                    session = CodexSession(ident or str(path), text(payload.get("cwd")))
                    continue
                if kind == "turn_context":
                    session.model = text(payload.get("model"))
                    session.cwd = text(payload.get("cwd")) or session.cwd
                    continue
                if kind != "event_msg" or payload.get("type") != "token_count":
                    continue
                sample = session.sample(payload.get("info") or {}, obj["timestamp"], stats)
                if sample is None:
                    continue
                ident, values = sample
                model, cwd = session.model, session.cwd
            else:
                if kind != "assistant":
                    continue
                msg = obj.get("message") or {}
                usage = msg.get("usage")
                if not usage:
                    stats["no_usage"] += 1
                    continue
                model = text(msg.get("model"))
                cwd = text(obj.get("cwd"))
                ident = text(msg.get("id") or obj.get("uuid")) or (str(path), index)
                values = tokens(usage, False)

            if not sum(values):
                stats["no_usage"] += 1
                continue
            timestamp = text(obj["timestamp"])
            if timestamp.endswith("Z"):
                timestamp = timestamp[:-1] + "+00:00"
            # Python 3.9 accepts exactly three or six fractional digits.
            timestamp = re.sub(
                r"(?<=\d{2}:\d{2}:\d{2}\.)\d+", lambda m: m[0][:6].ljust(6, "0"), timestamp
            )
            ts = datetime.fromisoformat(timestamp)
            day = ts.astimezone(timezone.utc if utc else None).date().isoformat()
            key = (tool, ident)
            if key in records:
                stats["duplicates"] += 1
                # Claude stream fragments repeat the same message ID.
                if codex or sum(records[key][-1]) >= sum(values):
                    continue
            records[key] = (day, tool, project(cwd, names), model or "unknown", values)
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
            RecursionError,
            OSError,
        ):
            if codex:
                session.previous = None
            stats["invalid"] += 1


def load(roots, names=False, utc=False):
    records, stats = {}, Counter()
    for tool, root in roots:
        if root.is_symlink():
            stats["unreadable"] += 1
            continue
        files = [root] if root.is_file() else sorted(root.rglob("*.jsonl"))
        for path in files:
            if path.is_symlink() or not path.is_file():
                stats["unreadable"] += 1
                continue
            stats["files"] += 1
            try:
                with path.open("rb") as handle:
                    scan(handle, path, tool, records, stats, names, utc)
            except OSError:
                stats["unreadable"] += 1
    return records.values(), stats


def read_rates(path):
    rates = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rates, dict):
        raise TypeError("Expected a JSON object for rates")
    for model, prices in rates.items():
        if not text(model).strip():
            raise ValueError("A rate must have a model name")
        if not isinstance(prices, dict) or set(prices) != set(FIELDS):
            raise ValueError("Each model needs input, read, write and output rates")
        if any(
            type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in prices.values()
        ):
            raise ValueError("Rates must be finite nonnegative numbers")
    return rates


def aggregate(records, rates):
    grouped = {}
    for day, tool, proj, model, values in records:
        key = (day, tool, proj, model)
        row = grouped.setdefault(
            key,
            dict(
                day=day, tool=tool, project=proj, model=model, calls=0, **dict.fromkeys(FIELDS, 0)
            ),
        )
        for field, value in zip(FIELDS, values):
            row[field] += value
        row["calls"] += 1
    for row in grouped.values():
        price = rates.get(row["model"])
        row["cost"] = sum(row[k] * price[k] for k in FIELDS) / 1e6 if price else None
    return [grouped[key] for key in sorted(grouped)]


def demo():
    rng = random.Random(682)
    for i in range(30):
        date = (datetime(2026, 11, 13, tzinfo=timezone.utc) + timedelta(days=i)).date()
        for _ in range(rng.randint(38, 150) // (3 if date.weekday() > 4 else 1)):
            proj = rng.choice(["atlas", "atlas", "atlas", "ember", "mint", "mint", "dot"])
            tool = rng.choice(["Codex", "Codex", "Claude Code"])
            model = rng.choice(["demo-large", "demo-fast"]) if tool == "Codex" else "demo-code"
            yield (
                date.isoformat(),
                tool,
                proj,
                model,
                (
                    rng.randint(500, 6500),
                    rng.randint(0, 18000),
                    rng.randint(0, 1400) if tool == "Claude Code" else 0,
                    rng.randint(150, 2200),
                ),
            )


def render(data):
    def asset(name):
        return Path(__file__).with_name(name).read_text(encoding="utf-8")

    template = asset("report.html").replace("/*STYLES*/", asset("report.css"))
    template = template.replace("/*SCRIPT*/", asset("report.js"))
    payload = json.dumps(data, allow_nan=False).replace("<", r"\u003c")
    if template.count("/*DATA*/null") != 1:
        raise ValueError("Missing or ambiguous report data slot")
    return template.replace("/*DATA*/null", payload)


def report(records, stats, rates, *, demo=False, utc=False, shared=False):
    if shared:
        records = ((day, tool, "Hidden", "Hidden", values) for day, tool, _, _, values in records)
        rates = {}
    rows = aggregate(records, rates)
    data = {"rows": rows, "demo": demo, "utc": utc, "shared": shared}
    if not shared:
        models = {row["model"] for row in rows}
        data["stats"] = dict(stats)
        data["rates"] = {k: v for k, v in rates.items() if k in models}
    return data


def save_report(out, content):
    # Exclusive creation and owner-only permissions from the first byte.
    def private_open(path, flags):
        return os.open(path, flags, 0o600)

    with open(out, "x", encoding="utf-8", opener=private_open) as f:
        f.write(content)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--demo", action="store_true", help="Use synthetic data only")
    p.add_argument("--rates", type=Path, help="USD per million tokens, keyed by model")
    p.add_argument("--codex", type=Path, help="Codex JSONL file or folder")
    p.add_argument("--claude", type=Path, help="Claude Code JSONL file or folder")
    p.add_argument(
        "--names", action="store_true", help="Include project basenames with a short path hash"
    )
    p.add_argument(
        "--share",
        action="store_true",
        help="Keep only daily usage per tool. Omit project, model, pricing and scan details",
    )
    p.add_argument("--utc", action="store_true", help="Group by UTC day")
    p.add_argument("--json", action="store_true", help="Export aggregated JSON")
    p.add_argument("-o", "--out", type=Path)
    args = p.parse_args()
    try:
        if args.demo:
            if args.codex or args.claude:
                p.error("--demo cannot be combined with log paths")
            records, stats = demo(), {}
            args.rates = args.rates or Path(__file__).with_name("rates.demo.json")
        else:
            roots = [
                (k, v.expanduser())
                for k, v in [("Codex", args.codex), ("Claude Code", args.claude)]
                if v
            ]
            if roots and any(not path.exists() for _, path in roots):
                p.error("Input path does not exist")
            if not roots:
                codex = Path(os.getenv("CODEX_HOME", "~/.codex")).expanduser()
                roots = [
                    ("Codex", codex / "sessions"),
                    ("Claude Code", Path.home() / ".claude/projects"),
                ]
            records, stats = load(roots, args.names and not args.share, args.utc)
        rates = read_rates(args.rates) if args.rates and not args.share else {}
        data = report(records, stats, rates, demo=args.demo, utc=args.utc, shared=args.share)
        if not data["rows"]:
            p.error("No usage found. Check the input paths or try --demo.")
        stem = "agentcost-share" if args.share else "agentcost"
        out = args.out or Path(stem + (".json" if args.json else ".html"))
        content = (
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
            if args.json
            else render(data)
        )
        save_report(out, content)
        print(f"Created {out.name} with {sum(x['calls'] for x in data['rows'])} usage records.")
        if not args.share:
            print(f"Scan: {dict(stats)}")
    except FileExistsError:
        p.error("Output already exists. Choose a different path with -o.")
    except (ValueError, TypeError, OSError, OverflowError, RecursionError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
