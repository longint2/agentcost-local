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
from dataclasses import dataclass, field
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


def ordinal(value):
    return value if type(value) is int and value >= 0 else None


@dataclass(frozen=True)
class CodexKey:
    """Owner identity is separate from the evidence used to recover a fork."""

    owner: str
    epoch: int
    marker: object
    inherited: bool
    source: str
    # Different turns in a mixed prefix can have identical markers. Preserve
    # those candidates until reconciliation. Outside a fork, keep the original
    # per-session marker deduplication for repeated usage snapshots.
    candidate_turn: str
    turn: str = field(compare=False)
    project: str = field(compare=False)
    context: str = field(compare=False)
    home: str = field(compare=False)
    event: bytes = field(compare=False)
    segment: int = field(compare=False)
    nested_parent: str = field(compare=False)


class CodexSession:
    """Track cumulative counters locally, deduplicate across files by session."""

    def __init__(self, session, cwd=""):
        self.id = session
        self.cwd = cwd
        self.model = ""
        self.previous = None
        self.marker = None
        self.epoch = 0
        self.owner_cwd = cwd
        self.owner_meta = False
        self.source = ""
        self.source_cwd = ""
        self.parent = ""
        self.parent_seen = False
        self.boundary = None
        self.turn = ""
        self.context = ""
        self.in_prefix = False
        self.segment = 0

    def metadata(self, payload):
        self.segment += 1
        ident = text(payload.get("id") or payload.get("session_id"))
        cwd = text(payload.get("cwd"))
        if not self.owner_meta:
            self.owner_meta = True
            self.id = ident or self.id
            self.owner_cwd = cwd
            self.parent = text(payload.get("forked_from_id"))
            self.boundary = ordinal(payload.get("subagent_history_start_ordinal"))
        elif ident != self.id:
            # Later metadata can describe a copied prefix. It never takes
            # ownership of the file, even if no closing metadata is present.
            if ident and ident == self.parent:
                self.parent_seen = True
            self.source = ident or self.parent
            self.source_cwd = cwd
        else:
            self.parent_seen = False
            self.source = ""
        self.cwd = cwd
        self.model = self.turn = self.context = ""
        self.previous = None

    def advance(self, position):
        if self.boundary is None or position is None:
            return
        inherited = position < self.boundary
        if self.in_prefix and not inherited:
            # Copied turn metadata and cumulative deltas must not leak past
            # an explicit boundary, even if the child has no turn context.
            self.source = self.model = self.turn = self.context = ""
            self.cwd = self.owner_cwd
            self.previous = self.marker = None
            self.epoch = 0
        self.in_prefix = inherited

    def begin_turn(self, payload):
        self.turn = text(payload.get("turn_id"))
        self.model = text(payload.get("model"))
        self.context = text(payload.get("cwd"))
        self.cwd = self.context or self.cwd

    def key(self, ident, obj, names):
        owner, epoch, marker = ident
        source = self.source
        position = ordinal(obj.get("ordinal"))
        inherited = False
        cwd = self.cwd
        if self.boundary is not None and position is not None:
            # Compare persisted ordinals, never physical line numbers.
            inherited = position < self.boundary
            if inherited:
                source = source or self.parent
                cwd = self.context or self.source_cwd
            else:
                source = ""
                cwd = self.context or self.owner_cwd
        context = project(self.context, names) if self.context else ""
        # A fallback fingerprint contains no chat content. Re-serialized
        # events can acquire a new timestamp, so prefer a matching turn ID.
        signature = json.dumps([obj["timestamp"], obj["payload"]], sort_keys=True)
        return CodexKey(
            owner,
            epoch,
            marker,
            inherited,
            source,
            self.turn if source else "",
            self.turn,
            project(cwd, names),
            context,
            project(self.owner_cwd, names),
            hashlib.sha256(signature.encode()).digest(),
            self.segment,
            self.parent if self.parent_seen and source and source != self.parent else "",
        )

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


def resolve_forks(records, stats):
    """Reconcile candidate copies after collecting all owners, in either order."""
    native = {}
    candidates = []
    for key, row in records.items():
        tool, sample = key
        if tool != "Codex":
            continue
        if sample.source or sample.inherited:
            candidates.append((key, row))
        else:
            native[sample.owner, sample.epoch, sample.marker] = (sample, row)

    # C can copy B's entire file, including B's copy of A metadata.
    # A fresh B turn is then a candidate in both B and C, never a native
    # record in A. Index those turns before any replay deletion so file
    # order cannot affect the result. Counters alone are insufficient.
    needed = {sample.nested_parent for (_, sample), _ in candidates if sample.nested_parent}
    nested = {}
    available = {sample.owner for tool, sample in records if tool == "Codex"} if needed else set()
    for (_, sample), row in candidates:
        if sample.owner in needed and sample.turn:
            nested[sample.owner, sample.source, sample.epoch, sample.marker, sample.turn] = row[-1]

    ambiguous = 0
    diverged = set()
    for key, row in candidates:
        _, sample = key
        parent = native.get((sample.source, sample.epoch, sample.marker))
        label = "Uncertain origin"
        segment = (sample.owner, sample.segment, sample.source)
        # A copied history is a prefix. Once a distinct child turn has been
        # established, later records in this same segment belong to the child.
        if segment in diverged and not sample.inherited:
            label = sample.context or sample.home
        elif parent is not None:
            original, parent_row = parent
            turns = bool(sample.turn and original.turn)
            # No context-free fallback to equality of counters. Rewritten
            # timestamps require a matching turn. Without turns, require the
            # exact timestamp and payload as well as matching turn contexts.
            if turns:
                same_request = sample.turn == original.turn
            else:
                same_request = (
                    sample.event == original.event
                    and sample.project == original.project
                    and (
                        sample.inherited or (sample.context and sample.context == original.context)
                    )
                )
            if same_request and row[-1] == parent_row[-1]:
                del records[key]
                stats["duplicates"] += 1
                stats["replayed"] += 1
                continue
            # A new turn at the same cumulative position identifies an
            # independent request. A cwd change alone cannot prove this.
            if not sample.inherited and turns and sample.turn != original.turn:
                diverged.add(segment)
                label = sample.context or sample.home
        if sample.nested_parent and sample.nested_parent not in available:
            # A different turn from A could still have been inherited from
            # the missing B. Keep the amount without guessing the project.
            label = "Uncertain origin"
        elif sample.nested_parent and sample.turn:
            copied = nested.get(
                (sample.nested_parent, sample.source, sample.epoch, sample.marker, sample.turn)
            )
            if copied is not None:
                if copied == row[-1]:
                    del records[key]
                    stats["duplicates"] += 1
                    stats["replayed"] += 1
                    continue
                label = "Uncertain origin"
        if label == "Uncertain origin":
            ambiguous += 1
        day, tool, _, model, values = row
        records[key] = (day, tool, label, model, values)
    if ambiguous:
        stats["ambiguous"] = ambiguous
    else:
        stats.pop("ambiguous", None)


def scan(handle, path, tool, records, stats, names, utc, *, defer_forks=False, timed=False):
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
                    session.metadata(payload)
                    continue
                if kind in ("turn_context", "event_msg"):
                    session.advance(ordinal(obj.get("ordinal")))
                if kind == "turn_context":
                    session.begin_turn(payload)
                    continue
                if kind != "event_msg" or payload.get("type") != "token_count":
                    continue
                sample = session.sample(payload.get("info") or {}, obj["timestamp"], stats)
                if sample is None:
                    continue
                ident, values = sample
                ident = session.key(ident, obj, names)
                model = session.model
                label = ident.project
            else:
                if kind != "assistant":
                    continue
                msg = obj.get("message") or {}
                usage = msg.get("usage")
                if not usage:
                    stats["no_usage"] += 1
                    continue
                model = text(msg.get("model"))
                label = project(text(obj.get("cwd")), names)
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
            when = ts.astimezone(timezone.utc if utc or timed else None)
            day = when if timed else when.date().isoformat()
            key = (tool, ident)
            if key in records:
                stats["duplicates"] += 1
                # Claude stream fragments repeat the same message ID.
                if codex or sum(records[key][-1]) >= sum(values):
                    continue
            records[key] = (day, tool, label, model or "unknown", values)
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
    if codex and not defer_forks:
        resolve_forks(records, stats)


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
                    scan(handle, path, tool, records, stats, names, utc, defer_forks=True)
            except OSError:
                stats["unreadable"] += 1
    resolve_forks(records, stats)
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
        for bucket, value in zip(FIELDS, values):
            row[bucket] += value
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
            # Batch a day of large-model work into the preceding day so
            # the demo has a visible spike without changing weekly totals.
            batch = date.day == 3 and date.month == 12 and model == "demo-large"
            yield (
                (date - timedelta(days=int(batch))).isoformat(),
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
    links = asset("demo-nav.html") if data.get("demo") and not data.get("shared") else ""
    template = template.replace("  <!--DEMO-LINKS-->\n", links)
    template = template.replace("/*BUDGET*/", asset("budget.js"))
    template = template.replace("/*PRICING*/", asset("pricing.js"))
    template = template.replace("/*SPIKES*/", asset("spikes.js"))
    template = template.replace("/*WEEKLY*/", asset("weekly.js"))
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
    live = p.add_argument_group("Local monitor")
    live.add_argument(
        "--watch",
        action="store_true",
        help="Show live usage in the terminal. --json emits one JSON object per refresh",
    )
    live.add_argument(
        "--interval",
        type=int,
        metavar="SECONDS",
        help="Seconds between scans (1 to 3600, default 10)",
    )
    live.add_argument(
        "--once", action="store_true", help="Print a single monitor snapshot and exit"
    )
    live.add_argument("--lang", choices=("en", "zh"), help="Monitor language (default en)")
    args = p.parse_args()
    if not args.watch and (args.once or args.interval is not None or args.lang):
        p.error("--once, --interval and --lang require --watch")
    if args.watch and (args.share or args.names or args.out):
        p.error("--watch prints to stdout and cannot be combined with --share, --names or -o")
    if args.interval is not None and not 1 <= args.interval <= 3600:
        p.error("--interval must be between 1 and 3600 seconds")
    roots = []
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
        rates = read_rates(args.rates) if args.rates and not args.share else {}
        if args.watch:
            from monitor import watch

            try:
                watch(roots, rates, args)
            except KeyboardInterrupt:
                pass
            return
        if not args.demo:
            records, stats = load(roots, args.names and not args.share, args.utc)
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
