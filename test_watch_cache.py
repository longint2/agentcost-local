"""Synthetic watch-mode input tests. No default log paths are used."""

import json
import os
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import agentcost
import watch_cache
from test_agentcost import assistant, event, fork, meta, totals, turn
from watch_cache import WatchCache


def encoded(*events):
    return b"".join(json.dumps(e).encode() + b"\n" for e in events)


class WatchCacheTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = WatchCache([("Codex", self.root)])

    def save(self, name, *events):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encoded(*events))
        return path

    def test_incremental_add_append_delete_and_nested_discovery(self):
        first = self.save("a.jsonl", meta("A"), event(110))
        self.save("unrelated.txt", event(110))
        with patch.object(watch_cache, "scan", wraps=agentcost.scan) as scanner:
            rows, stats = self.cache.refresh()
            self.assertEqual(stats, Counter(files=1))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][0], datetime(2026, 12, 2, 16, 3, tzinfo=timezone.utc))
            self.assertIs(rows[0][0].tzinfo, timezone.utc)
            self.assertEqual(rows[0][2], agentcost.project("/A", False))
            self.assertEqual(self.cache.refresh(), (rows, stats))
            self.assertEqual(scanner.call_count, 1)

            second = self.save("nested/b.jsonl", meta("B"), event(110))
            self.assertEqual(len(self.cache.refresh()[0]), 2)
            self.assertEqual(scanner.call_count, 2)
            self.assertEqual(scanner.call_args.args[1], second)

            with first.open("ab") as stream:
                stream.write(encoded(event(220)))
            self.assertEqual(len(self.cache.refresh()[0]), 3)
            self.assertEqual(scanner.call_count, 3)
            self.assertEqual(scanner.call_args.args[1], first)

            first.unlink()
            self.assertEqual(len(self.cache.refresh()[0]), 1)
            second.unlink()
            self.assertEqual(self.cache.refresh(), ((), Counter()))
            self.assertEqual(scanner.call_count, 3)
            self.assertEqual(len(rows), 1)  # Older snapshots are independent.

    def test_atomic_replacement_with_same_length_and_mtime(self):
        path = self.save("x.jsonl", meta("A"), event(110))
        original = path.stat()
        self.cache.refresh()
        replacement = self.save("incoming", meta("B"), event(110))
        os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
        replacement.replace(path)
        rows, _ = self.cache.refresh()
        self.assertEqual(totals(rows), {agentcost.project("/B", False): 110})

    def test_explicit_single_file_truncation_and_partial_line_recovery(self):
        path = self.save("events.log")
        cache = WatchCache([("Claude Code", path)])
        self.assertEqual(cache.refresh(), ((), Counter(files=1)))
        message = encoded(assistant(12))
        path.write_bytes(message[:-4])
        rows, stats = cache.refresh()
        self.assertFalse(rows)
        self.assertEqual(stats["invalid"], 1)
        self.assertEqual(cache.refresh(), (rows, stats))
        with path.open("ab") as stream:
            stream.write(message[-4:])
        rows, stats = cache.refresh()
        self.assertEqual(rows[0][-1], (10, 8, 4, 12))
        self.assertEqual(stats, Counter(files=1))
        path.write_bytes(b"")
        self.assertEqual(cache.refresh(), ((), Counter(files=1)))
        path.unlink()
        self.assertEqual(cache.refresh(), ((), Counter()))
        path.write_bytes(message.rstrip())
        self.assertEqual(len(cache.refresh()[0]), 1)

    def test_claude_largest_snapshot_wins_only_while_present(self):
        self.save("a.jsonl", assistant(2), assistant(3))
        larger = self.save("b.jsonl", assistant(7), assistant(5))
        cache = WatchCache([("Claude Code", self.root)])
        rows, stats = cache.refresh()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][-1][-1], 7)
        self.assertEqual(stats, Counter(files=2, duplicates=3))
        self.assertNotIn("private-message", repr(cache._files))
        self.assertNotIn("/hidden/folder", repr(cache._files))
        stats["duplicates"] = 200
        self.assertEqual(cache.refresh()[1]["duplicates"], 3)
        larger.unlink()
        rows, stats = cache.refresh()
        self.assertEqual(rows[0][-1][-1], 3)
        self.assertEqual(stats, Counter(files=1, duplicates=1))

    def test_codex_first_wins_even_when_newer_file_was_cached_first(self):
        self.save("z.jsonl", meta("A"), turn("one", "A", model="old"), event(110))
        self.cache.refresh()
        earlier = self.save("a.jsonl", meta("A"), turn("one", "A", model="first"), event(110))
        rows, stats = self.cache.refresh()
        self.assertEqual([row[3] for row in rows], ["first"])
        self.assertEqual(stats["duplicates"], 1)
        earlier.unlink()
        self.assertEqual(self.cache.refresh()[0][0][3], "old")

    def test_fork_resolution_never_removes_cached_child_or_locks_in_labels(self):
        parent, child = fork()
        self.save("child.jsonl", *child)
        before = self.cache.refresh()
        self.assertEqual(totals(before[0]), {"Uncertain origin": 330})
        self.assertEqual(before[1]["ambiguous"], 3)
        with patch.object(watch_cache, "scan", wraps=agentcost.scan) as scanner:
            path = self.save("parent.jsonl", *parent)
            resolved = self.cache.refresh()
            self.assertEqual(
                totals(resolved[0]),
                {agentcost.project("/A", False): 330, agentcost.project("/B", False): 110},
            )
            self.assertEqual(resolved[1], Counter(files=2, duplicates=2, replayed=2))
            self.assertEqual(self.cache.refresh(), resolved)
            path.unlink()
            self.assertEqual(self.cache.refresh(), before)
            self.assertEqual(scanner.call_count, 1)

    def test_nested_replay_is_recomputed_when_direct_parent_arrives(self):
        a, b = fork()
        c = [meta("C", forked_from_id="B"), *b, turn("third", "C"), event(440)]
        self.save("c.jsonl", *c)
        self.save("a.jsonl", *a)
        before = self.cache.refresh()
        self.assertEqual(totals(before[0])["Uncertain origin"], 220)
        self.assertEqual(before[1]["replayed"], 2)
        path = self.save("b.jsonl", *b)
        rows, stats = self.cache.refresh()
        self.assertEqual(sum(totals(rows).values()), 550)
        self.assertEqual(totals(rows)[agentcost.project("/B", False)], 110)
        self.assertEqual(stats["replayed"], 5)
        path.unlink()
        self.assertEqual(self.cache.refresh(), before)

    def test_tool_name_is_part_of_the_cache_key(self):
        path = self.save("input.jsonl", assistant(7), meta("A"), event(110))
        cache = WatchCache([("Codex", path), ("Claude Code", path)])
        rows, stats = cache.refresh()
        self.assertEqual([row[1] for row in rows], ["Codex", "Claude Code"])
        self.assertEqual(stats, Counter(files=2))
        self.assertEqual(cache.refresh(), (rows, stats))

    def test_descriptor_and_path_can_report_different_change_times(self):
        self.save("a.jsonl", meta("A"), event(110))
        fstat = os.fstat

        def different_clock(fd):
            info = fstat(fd)
            return Mock(
                st_dev=info.st_dev,
                st_ino=info.st_ino,
                st_size=info.st_size,
                st_mtime_ns=info.st_mtime_ns,
                st_ctime_ns=info.st_ctime_ns + 123,
            )

        with patch.object(watch_cache.os, "fstat", side_effect=different_clock):
            rows, stats = self.cache.refresh()
        self.assertEqual(len(rows), 1)
        self.assertEqual(stats, Counter(files=1))

    def test_concurrent_append_retries_without_counting_partial_read(self):
        path = self.save("a.jsonl", meta("A"), event(110))
        attempts = []

        def scan_then_append(*args, **kwargs):
            agentcost.scan(*args, **kwargs)
            if not attempts:
                with path.open("ab") as stream:
                    stream.write(encoded(event(220)))
            attempts.append(True)

        with patch.object(watch_cache, "scan", side_effect=scan_then_append):
            rows, stats = self.cache.refresh()
            self.assertEqual(len(rows), 2)
            self.assertEqual(stats, Counter(files=1))
            self.assertEqual(self.cache.refresh(), (rows, stats))
            self.assertEqual(len(attempts), 2)

    def test_unstable_file_is_retried_on_next_refresh(self):
        path = self.save("a.jsonl", meta("A"), event(110))
        self.cache.refresh()
        path.write_bytes(encoded(meta("A"), event(110), event(220)))

        def append_during_scan(*args, **kwargs):
            agentcost.scan(*args, **kwargs)
            with path.open("ab") as stream:
                stream.write(b"\n")

        with patch.object(watch_cache, "scan", side_effect=append_during_scan):
            self.assertEqual(self.cache.refresh(), ((), Counter(files=1, unreadable=1)))
        rows, stats = self.cache.refresh()
        self.assertEqual(len(rows), 2)
        self.assertEqual(stats, Counter(files=1))

    def test_read_error_discards_partial_results(self):
        self.save("a.jsonl", meta("A"), event(110))

        def fail_after_scan(*args, **kwargs):
            agentcost.scan(*args, **kwargs)
            raise OSError("synthetic read error")

        with patch.object(watch_cache, "scan", side_effect=fail_after_scan):
            self.assertEqual(self.cache.refresh(), ((), Counter(files=1, unreadable=1)))
        self.assertEqual(len(self.cache.refresh()[0]), 1)

    def test_overlapping_refreshes_share_stable_file_scans(self):
        self.save("a.jsonl", meta("A"), event(110))
        with patch.object(watch_cache, "scan", wraps=agentcost.scan) as scanner:
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(lambda _: self.cache.refresh(), range(6)))
            self.assertEqual(scanner.call_count, 1)
            self.assertTrue(all(r == results[0] for r in results))

    @unittest.skipUnless(os.name == "posix", "POSIX symlinks and FIFO")
    def test_reject_symlinks_and_special_files(self):
        watched = self.root / "observed"
        source = self.save("elsewhere/other.jsonl", meta("B"), event(110))
        path = self.save("observed/regular.jsonl", meta("A"), event(110))
        cache = WatchCache([("Codex", watched)])
        cache.refresh()
        path.unlink()
        path.symlink_to(source)
        (watched / "dir-link").symlink_to(source.parent, target_is_directory=True)
        os.mkfifo(watched / "pipe.jsonl")
        with patch.object(watch_cache, "scan") as scanner:
            rows, stats = cache.refresh()
            self.assertFalse(rows)
            self.assertGreaterEqual(stats["unreadable"], 2)
            self.assertEqual(WatchCache([("Codex", path)]).refresh()[1]["unreadable"], 1)
            scanner.assert_not_called()


if __name__ == "__main__":
    unittest.main()
