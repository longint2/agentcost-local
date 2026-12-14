#!/usr/bin/env python3
"""Local Codex, Antigravity and Claude Code usage reports. Python 3.9+, standard library."""

import argparse
import gzip
import hashlib
import json
import math
import os
import random
import re
import shutil
import stat
import subprocess
import sys
import zlib
from collections import Counter
from contextlib import contextmanager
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
    if not codex and "cache_creation_input_tokens" not in usage:
        creation = usage.get("cache_creation")
        if isinstance(creation, dict):
            write = count(creation, "ephemeral_5m_input_tokens") + count(
                creation, "ephemeral_1h_input_tokens"
            )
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
        prior_marker = self.marker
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
            # Some Codex snapshots carry a positive last total, zero component
            # counters and exactly the previous cumulative usage. Only a
            # complete, unchanged baseline proves no new usage here.
            if (
                isinstance(last, dict)
                and previous is not None and any(previous)
                and self.previous == previous and marker == prior_marker
                and "input_tokens" in last and "output_tokens" in last
                and count(last, "total_tokens") > 0
                and not any(count(last, k) for k in (
                    "input_tokens", "cached_input_tokens", "cache_write_input_tokens",
                    "output_tokens", "reasoning_output_tokens",
                ))
            ):
                stats["duplicates"] += 1
                return None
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


def antigravity_files(root):
    """Read one canonical transcript per conversation, never attachments or chunks."""
    if root.is_file():
        yield root
        return
    for conversation in sorted(root.glob("*")):
        generated = conversation / ".system_generated"
        logs = generated / "logs"
        if any(part.is_symlink() or not part.is_dir() for part in (conversation, generated, logs)):
            continue
        transcript = logs / "transcript.jsonl"
        if transcript.is_file():
            yield transcript
        elif (logs / "transcript_full.jsonl").is_file():
            yield logs / "transcript_full.jsonl"


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def discover_logs(root, stats, tool):
    """Discover regular files without descending through links or junctions."""
    suffixes = (".jsonl", ".jsonl.gz", ".jsonl.zst")
    folders = [root]
    if tool == "Antigravity" and root.is_dir() and not root.is_symlink():
        folders = list(antigravity_files(root))
    files = []
    while folders:
        path = folders.pop()
        try:
            info = path.lstat()
            if _linked(info):
                stats["unreadable"] += 1
            elif stat.S_ISREG(info.st_mode):
                # A single explicit input may have any extension.
                files.append((path, info))
            elif stat.S_ISDIR(info.st_mode):
                with os.scandir(path) as entries:
                    for entry in entries:
                        if entry.is_dir(follow_symlinks=False) or entry.name.endswith(suffixes):
                            folders.append(Path(entry.path))
            else:
                stats["unreadable"] += 1
        except FileNotFoundError:
            # A rotating file or an optional source folder can disappear.
            continue
        except OSError:
            stats["unreadable"] += 1
    return sorted(files)


def claude_roots():
    """Prefer an explicitly configured profile. Otherwise include both common locations."""
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    if override:
        return [Path(override).expanduser() / "projects"]
    xdg = os.environ.get("XDG_CONFIG_HOME")
    config = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return [Path.home() / ".claude/projects", config / "claude/projects"]


def zstd_command():
    # Finder does not normally include Homebrew in PATH.
    binary = shutil.which("zstd")
    if not binary and sys.platform == "darwin":
        for path in ("/opt/homebrew/bin/zstd", "/usr/local/bin/zstd"):
            if os.access(path, os.X_OK):
                return path
    return binary


@contextmanager
def log_stream(handle, path):
    """Stream compressed logs without writing uncompressed user data to disk."""
    if path.name.endswith(".jsonl.gz"):
        try:
            with gzip.GzipFile(fileobj=handle) as stream:
                yield stream
        except (EOFError, zlib.error) as exc:
            raise OSError("Cannot decompress session") from exc
        return
    if not path.name.endswith(".jsonl.zst"):
        yield handle
        return
    binary = zstd_command()
    if not binary:
        raise OSError("Compressed logs require zstd")
    with subprocess.Popen(
        [binary, "-qdc"], stdin=handle, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        with proc.stdout as stream:
            yield stream
        if proc.wait():
            raise OSError("Cannot decompress session")


def scan(handle, path, tool, records, stats, names, utc, *, defer_forks=False, timed=False):
    codex = tool == "Codex"
    session = CodexSession(str(path))
    for index, line in enumerate(handle):
        # Fast path for non-usage records. Do not retain prompt or response data.
        if codex and not any(
            x in line for x in (b'"session_meta"', b'"turn_context"', b'"token_count"')
        ):
            continue
        if tool == "Claude Code" and b'"usage"' not in line:
            continue
        if tool == "Antigravity" and b'"input_tokens"' not in line:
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
            elif tool == "Antigravity":
                if obj.get("source") != "MODEL" or "input_tokens" not in obj:
                    continue
                step = ordinal(obj.get("step_index"))
                if step is None or "output_tokens" not in obj:
                    raise ValueError("Missing step or usage")
                ident = (str(path.parent), step)
                model = text(obj.get("model"))
                # Transcript inputs are separate from cache reads. Include
                # metered error responses with nonzero counters as well.
                values = tuple(count(obj, key) for key in (
                    "input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens"
                ))
                label = "Unknown project"
            elif tool != "Claude Code":
                # Explicit JSONL import. All four buckets are disjoint.
                usage = obj["usage"]
                if not isinstance(usage, dict) or set(usage) != set(FIELDS):
                    raise ValueError("Expected input, read, write, output")
                values = tuple(count(usage, k) for k in FIELDS)
                model = text(obj["model"])
                if not model or not text(obj["id"]) or not isinstance(obj["timestamp"], str):
                    raise ValueError("Missing usage metadata")
                ident = obj["id"]
                label = project(text(obj.get("project")), names)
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
            timestamp = text(obj["created_at" if tool == "Antigravity" else "timestamp"])
            if timestamp.endswith("Z"):
                timestamp = timestamp[:-1] + "+00:00"
            # Python 3.9 accepts exactly three or six fractional digits.
            timestamp = re.sub(
                r"(?<=\d{2}:\d{2}:\d{2}\.)\d+",
                lambda m: m[0][:6].ljust(6, "0"),
                timestamp,
            )
            ts = datetime.fromisoformat(timestamp)
            if tool not in ("Claude Code", "Codex") and ts.tzinfo is None:
                raise ValueError("Expected timezone")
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


def merge_records(records, batch, stats):
    """Merge snapshots the same way in reports and watch mode."""
    for key, row in batch.items():
        if key in records:
            stats["duplicates"] += 1
            if key[0] == "Codex" or sum(records[key][-1]) >= sum(row[-1]):
                continue
        records[key] = row


def load(roots, names=False, utc=False):
    records, stats = {}, Counter()
    seen = set()
    for tool, root in roots:
        for path, _ in discover_logs(root, stats, tool):
            source = (tool, path)
            if source in seen:
                continue
            seen.add(source)
            stats["files"] += 1
            try:
                # Only accept complete files. A corrupt archive can produce a
                # valid prefix before its decoder discovers a bad checksum.
                batch, info = {}, Counter()
                with path.open("rb") as handle, log_stream(handle, path) as stream:
                    scan(stream, path, tool, batch, info, names, utc, defer_forks=True)
                stats.update(info)
                merge_records(records, batch, stats)
            except OSError:
                if path.name.endswith((".jsonl.zst", ".jsonl.gz")):
                    stats["compressed_unreadable"] += 1
                stats["unreadable"] += 1
    resolve_forks(records, stats)
    return records.values(), stats


def check_sources(roots, utc=False):
    """Diagnose missing tools without reading prices or exposing paths or IDs."""
    for tool in dict.fromkeys(tool for tool, _ in roots):
        selected = [(name, root) for name, root in roots if name == tool]
        records, stats = load(selected, utc=utc)
        days = [row[0] for row in records]
        span = f"{min(days)} to {max(days)}" if days else "no metered records"
        tokens_used = sum(sum(row[-1]) for row in records)
        print(
            f"{tool} | {stats['files']} files | {len(records)} records | {span} | "
            f"{tokens_used} tokens | {stats['duplicates']} duplicates | "
            f"{stats['no_usage']} empty | {stats['invalid']} invalid | "
            f"{stats['unreadable']} unreadable"
        )
        if stats["compressed_unreadable"]:
            print("  Check compressed file integrity and the zstd command for .zst files.")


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
                day=day,
                tool=tool,
                project=proj,
                model=model,
                calls=0,
                **dict.fromkeys(FIELDS, 0),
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


def render(data, *, detailed=False):
    def asset(name):
        return Path(__file__).with_name(name).read_text(encoding="utf-8")

    if not detailed:
        from statement import statement

        data = statement(data)
        template = asset("statement.html").replace("/*STYLES*/", asset("statement.css"))
        project = ""
        if data["demo"] and not data["shared"]:
            project = '<a href="https://github.com/longint2/agentcost-local" rel="noreferrer">GitHub ↗</a>'
        template = template.replace("<!--PROJECT-->", project)
        template = template.replace("/*RANGES*/", asset("ranges.js"))
        template = template.replace("/*SCRIPT*/", asset("statement.js"))
    else:
        template = asset("report.html").replace("/*STYLES*/", asset("report.css"))
        links = asset("demo-nav.html") if data.get("demo") and not data.get("shared") else ""
        template = template.replace("  <!--DEMO-LINKS-->\n", links)
        template = template.replace("/*BUDGET*/", asset("budget.js"))
        template = template.replace("/*PRICING*/", asset("pricing.js"))
        template = template.replace("/*SUBSCRIPTION*/", asset("subscription.js"))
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
    p.add_argument("--check", action="store_true", help="Check log coverage by tool offline, without writing a report")
    p.add_argument("--demo", action="store_true", help="Use synthetic data only")
    p.add_argument("--rates", type=Path, help="USD per million tokens, keyed by model")
    p.add_argument(
        "--subscription",
        type=Path,
        help="Use a saved source, renewal day and subscription fee",
    )
    p.add_argument(
        "--updates",
        choices=("on", "off", "now"),
        help="Enable daily checks on startup, disable, or refresh prices once and exit",
    )
    p.add_argument(
        "--usage",
        nargs=2,
        action="append",
        metavar=("TOOL", "JSONL"),
        help="Import normalized usage from another tool (repeatable)",
    )
    p.add_argument("--codex", type=Path, help="Codex JSONL file or folder")
    p.add_argument("--codex-history", action="store_true", help="Codex sessions and archives under CODEX_HOME")
    p.add_argument("--antigravity", type=Path, help="Antigravity brain directory or transcript.jsonl")
    p.add_argument("--claude", type=Path, action="append", help="Claude Code file or folder (repeatable)")
    p.add_argument("--claude-history", action="store_true", help="Use discovered Claude Code projects")
    p.add_argument(
        "--names",
        action="store_true",
        help="Include project basenames in --detailed or --json",
    )
    p.add_argument(
        "--share",
        action="store_true",
        help="Keep only daily usage per tool. Omit project, model, pricing and scan details",
    )
    p.add_argument("--detailed", action="store_true", help="Include project analysis, rates and budgets")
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
    if args.updates:
        if sys.argv[1:] not in (
            ["--updates", args.updates],
            ["--updates=" + args.updates],
        ):
            p.error("Run --updates separately from reports")
        import catalog

        try:
            catalog.refresh(args.updates)
        except OSError as exc:
            p.error(str(exc))
        print("Automatic price checks " + ("on" if catalog.catalog()[1]["auto"] else "off"))
        return
    if args.check and any((args.demo, args.json, args.watch, args.detailed, args.out,
                           args.share, args.subscription, args.rates, args.names)):
        p.error("--check accepts only source options and --utc")
    if args.detailed and (args.json or args.watch):
        p.error("--detailed is for HTML reports only")
    if args.subscription and (args.demo or args.watch):
        p.error("--subscription is for full local reports")
    if not args.watch and (args.once or args.interval is not None or args.lang):
        p.error("--once, --interval and --lang require --watch")
    if args.watch and (args.share or args.names or args.out):
        p.error("--watch prints to stdout and cannot be combined with --share, --names or -o")
    if args.interval is not None and not 1 <= args.interval <= 3600:
        p.error("--interval must be between 1 and 3600 seconds")
    roots = []
    try:
        if args.demo:
            if args.codex or args.codex_history or args.antigravity or args.claude or args.claude_history or args.usage:
                p.error("--demo cannot be combined with log paths")
            records, stats = demo(), {}
            args.rates = args.rates or Path(__file__).with_name("rates.demo.json")
        else:
            roots = [
                (k, v.expanduser())
                for k, v in [("Codex", args.codex), ("Antigravity", args.antigravity)]
                if v
            ]
            roots.extend(("Claude Code", path.expanduser()) for path in args.claude or [])
            for tool, path in args.usage or []:
                if (
                    not tool.strip()
                    or tool != tool.strip()
                    or len(tool) > 80
                    or not tool.isprintable()
                    or tool in ("Codex", "Claude Code", "Antigravity")
                ):
                    p.error("Use a distinct label for an imported tool")
                roots.append((tool, Path(path).expanduser()))
            if roots and any(not path.exists() for _, path in roots):
                p.error("Input path does not exist")
            default = not roots and not args.codex_history and not args.claude_history
            if args.codex_history and args.codex:
                p.error("Choose --codex or --codex-history")
            if default or args.codex_history:
                codex = Path(os.getenv("CODEX_HOME", "~/.codex")).expanduser()
                roots.extend([("Codex", codex / "sessions"), ("Codex", codex / "archived_sessions")])
            if default or args.claude_history:
                roots.extend(("Claude Code", root) for root in claude_roots())
            if default:
                roots.append(("Antigravity", Path.home() / ".gemini/antigravity/brain"))
        if args.check:
            check_sources(roots, args.utc)
            return
        rates = read_rates(args.rates) if args.rates and not args.share else {}
        db, info = {}, {}
        if not args.share:
            import catalog

            if not args.demo:
                catalog.refresh()
            db, info = catalog.catalog(bundled=args.demo)
            if args.demo:
                db = {}
            info["manual"] = bool(args.rates) and not args.demo
        if args.watch:
            from monitor import watch

            try:
                watch(roots, rates, args, db)
            except KeyboardInterrupt:
                pass
            return
        if not args.demo:
            records, stats = load(roots, args.names and not args.share, args.utc)
        if stats.get("compressed_unreadable"):
            print("Skipped compressed logs. Check file integrity and zstd for .zst files.", file=sys.stderr)
        if db:
            records = list(catalog.priced_records(records, db, rates, set(rates)))
        data = report(records, stats, rates, demo=args.demo, utc=args.utc, shared=args.share)
        if not args.share:
            data["catalog"] = info
            if args.subscription:
                prefs = catalog.preferences(args.subscription)
                tools = {row["tool"] for row in data["rows"]}
                if prefs["tool"] not in tools or (
                    prefs["plan"] and prefs["plan"] not in info["plans"]
                ):
                    p.error("Saved subscription source or plan unavailable. Check --subscription.")
                data["subscription"] = prefs
        if not data["rows"]:
            p.error("No usage found. Check the input paths or try --demo.")
        stem = "agentcost-share" if args.share else "agentcost"
        out = args.out or Path(stem + (".json" if args.json else ".html"))
        content = (
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
            if args.json
            else render(data, detailed=args.detailed)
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
