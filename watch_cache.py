"""In-memory JSONL snapshots for watch mode. No prompt text is cached."""

import os
import stat
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from agentcost import (
    _linked,
    discover_logs,
    log_stream,
    merge_records,
    resolve_forks,
    scan,
)


@dataclass(frozen=True)
class _Snapshot:
    version: tuple
    records: dict
    stats: Counter


def _version(info):
    # Size and mtime alone miss atomic replacements preserving both.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _lines(handle, length):
    # An active writer must not keep the scanner tailing the file forever.
    while length > 0:
        chunk = handle.readline(length)
        if not chunk:
            break
        length -= len(chunk)
        yield chunk


def _open_log(path, flags):
    # If a regular file is replaced between discovery and open, avoid following
    # a symlink or blocking on a FIFO. Verify the descriptor before scanning.
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))


def _read(tool, path):
    for _ in range(2):
        before = path.lstat()
        if _linked(before) or not stat.S_ISREG(before.st_mode):
            break
        version = _version(before)
        records, stats = {}, Counter()
        with open(path, "rb", opener=_open_log) as handle:
            opened = os.fstat(handle.fileno())
            # Path and descriptor timestamps (notably Windows st_ctime)
            # may use different conventions. Verify identity across APIs,
            # then compare the two versions from each API independently.
            if not os.path.samestat(before, opened) or opened.st_size != before.st_size:
                continue
            with log_stream(handle, path) as stream:
                scan(
                    _lines(handle, before.st_size) if stream is handle else stream,
                    path,
                    tool,
                    records,
                    stats,
                    names=False,
                    utc=True,
                    defer_forks=True,
                    timed=True,
                )
            after = os.fstat(handle.fileno())
        current = path.lstat()
        if _version(after) == _version(opened) and _version(current) == version:
            return _Snapshot(version, records, stats)
    # Skip a racing file for this refresh only. Never reuse an older snapshot
    # as if the file were current, or cache a partial read under a newer stat.
    raise OSError("Unstable usage log")


class WatchCache:
    """Cache parsed files; rebuild cross-file attribution on every refresh."""

    def __init__(self, roots):
        self._roots = [(tool, Path(path)) for tool, path in roots]
        self._files = {}
        self._lock = Lock()

    def refresh(self):
        """Return UTC usage tuples and scan counts for this snapshot only."""
        with self._lock:
            return self._refresh()

    def _refresh(self):
        current, records, stats = {}, {}, Counter()
        for tool, root in self._roots:
            for path, info in discover_logs(root, stats, tool):
                source = (tool, path)
                if source in current:
                    continue
                stats["files"] += 1
                snapshot = self._files.get(source)
                if snapshot is None or snapshot.version != _version(info):
                    try:
                        snapshot = _read(tool, path)
                    except OSError:
                        stats["unreadable"] += 1
                        continue
                current[source] = snapshot
                stats.update(snapshot.stats)
                merge_records(records, snapshot.records, stats)

        # Reconciliation deletes replay keys and relabels uncertain origins.
        # Only mutate the merged mapping, so a parent log can appear or vanish.
        resolve_forks(records, stats)
        self._files = current
        return tuple(records.values()), stats
