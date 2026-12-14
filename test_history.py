"""Compact Antigravity fixtures and compressed Codex archives, never live data."""

import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import agentcost as ac
import catalog
from test_agentcost import event, meta
from watch_cache import WatchCache


def transcript(index, output):
    return {
        "source": "MODEL",
        "type": "PLANNER_RESPONSE",
        "step_index": index,
        "created_at": "2026-11-30T23:04:05Z",
        "model": "example-tiered-high",
        "input_tokens": 100,
        "cache_read_tokens": 900,
        "output_tokens": output,
        "thinking": "private-reasoning",
        "content": "private-content",
    }


def lines(*rows):
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.brain = self.home / ".gemini/antigravity/brain"
        self.logs = self.brain / "example/.system_generated/logs"
        self.logs.mkdir(parents=True)
        self.codex = self.home / ".codex"
        self.archives = self.codex / "archived_sessions"
        self.archives.mkdir(parents=True)
        self.roots = [("Codex", self.archives), ("Antigravity", self.brain)]

    def test_single_transcript_no_copies_or_content(self):
        body = lines(transcript(1, 4), transcript(1, 6), dict(transcript(2, 1), source="USER"))
        for name in ["transcript.jsonl", "transcript_full.jsonl", "00000000.jsonl"]:
            (self.logs / name).write_bytes(body)
        other = self.brain / "second/.system_generated/logs"
        other.mkdir(parents=True)
        (other / "transcript.jsonl").write_bytes(lines(transcript(1, 5)))
        rows, stats = ac.load(self.roots, utc=True)
        self.assertEqual(stats, {"files": 2, "duplicates": 1})
        self.assertEqual(sorted(r[-1] for r in rows), [(100, 900, 0, 5), (100, 900, 0, 6)])
        self.assertEqual(sum(sum(r[-1]) for r in rows), 2011)
        self.assertNotIn("private-", ac.render(ac.report(rows, stats, {})))
        watch, stats2 = WatchCache(self.roots).refresh()
        self.assertEqual(stats, stats2)
        self.assertEqual(sorted(r[-1] for r in rows), sorted(r[-1] for r in watch))

    def test_default_sources_include_archives(self):
        (self.logs / "transcript.jsonl").write_bytes(lines(transcript(0, 5)))
        (self.archives / "saved.jsonl").write_bytes(lines(meta("id1"), event(110)))
        path = self.home / "test.json"
        with (
            patch.dict(os.environ, {"CODEX_HOME": str(self.codex)}),
            patch.object(Path, "home", return_value=self.home),
            patch("sys.argv", ["agentcost.py", "--share", "--json", "-o", str(path)]),
            redirect_stdout(io.StringIO()),
        ):
            ac.main()
        self.assertEqual(
            {r["tool"] for r in json.loads(path.read_text())["rows"]}, {"Codex", "Antigravity"}
        )

    def test_unavailable_decoder_reports_incomplete_scan(self):
        (self.archives / "old.jsonl.zst").write_bytes(b"invalid")
        with patch.object(ac, "zstd_command", return_value=None):
            rows, stats = ac.load(self.roots)
            self.assertFalse(rows)
            self.assertEqual(stats["compressed_unreadable"], 1)
            self.assertEqual(WatchCache(self.roots).refresh()[1]["unreadable"], 1)

    @unittest.skipUnless(ac.zstd_command(), "requires zstd command")
    def test_compressed_archives_deduplicate_and_reject_corruption(self):
        raw = lines(meta("shared-id"), event(110))
        path = self.archives / "archived.jsonl.zst"
        compressed = subprocess.check_output([ac.zstd_command(), "-qc"], input=raw)
        path.write_bytes(compressed)
        rows, stats = ac.load(self.roots)
        self.assertEqual(len(rows), 1)
        self.assertEqual(stats, {"files": 1})
        (self.archives / "duplicate.jsonl").write_bytes(raw)
        rows, stats = ac.load(self.roots)
        self.assertEqual(len(rows), 1)
        self.assertEqual(stats["duplicates"], 1)
        self.assertEqual(len(WatchCache(self.roots).refresh()[0]), 1)
        path.write_bytes(compressed[:-4])
        rows, stats = ac.load([("Codex", path)])
        self.assertFalse(rows)
        self.assertEqual(stats["unreadable"], 1)

    def test_base_rate_only_when_exact_price_missing(self):
        name = "example-tiered-high"
        entry = ("2026-11-30", "Antigravity", "project", name, (100, 900, 0, 1))
        db = {"example": ([1, 2, 3, 4], [])}
        prices = {}
        list(catalog.priced_records([entry], db, prices, set()))
        self.assertEqual(prices[name]["read"], 2)
        db[name] = ([3, 4, 5, 6], [])
        prices = {}
        list(catalog.priced_records([entry], db, prices, set()))
        self.assertEqual(prices[name]["read"], 4)
