"""Only synthetic transcripts, with all configuration paths isolated."""

import gzip
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import agentcost as ac
import catalog
from test_agentcost import assistant
from test_history import lines, transcript
from watch_cache import WatchCache


class ClaudeSourceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.default = self.home / ".claude/projects"
        self.config = self.home / "config"
        self.alternate = self.config / "claude/projects"
        self.custom = self.home / "custom"
        for path in (self.default, self.alternate, self.custom / "projects"):
            path.mkdir(parents=True)
        for context in (
            patch.object(Path, "home", return_value=self.home),
            patch.dict(
                os.environ,
                {
                    "CLAUDE_CONFIG_DIR": "",
                    "XDG_CONFIG_HOME": str(self.config),
                    "CODEX_HOME": str(self.home / ".codex"),
                },
            ),
            patch.object(catalog, "refresh", side_effect=AssertionError("unexpected update")),
        ):
            context.start()
            self.addCleanup(context.stop)

    def command(self, *args):
        output = io.StringIO()
        with patch("sys.argv", ["agentcost.py", *map(str, args)]), redirect_stdout(output):
            ac.main()
        return output.getvalue()

    def test_discovery_nested_agents_and_multiple_profiles(self):
        sub = self.default / "project/id/subagents"
        sub.mkdir(parents=True)
        (sub / "agent.jsonl").write_bytes(lines(assistant(3)))
        more = assistant(5)
        more["message"]["id"] = "second"
        (self.alternate / "another.jsonl").write_bytes(lines(assistant(8), more))
        (self.custom / "projects" / "custom.jsonl").write_bytes(lines(assistant(10)))
        self.assertEqual(ac.claude_roots(), [self.default, self.alternate])
        out = self.command("--check")
        self.assertIn("Claude Code | 2 files | 2 records", out)
        self.assertIn("1 duplicates", out)
        self.assertNotIn(str(self.home), out)
        self.assertNotIn("private-message", out)
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.custom)}):
            self.assertEqual(ac.claude_roots(), [self.custom / "projects"])
            self.assertIn("1 files | 1 records", self.command("--check", "--claude-history"))
            out = self.command(
                "--check", "--claude", self.default, "--claude", self.alternate, "--claude", sub
            )
            self.assertIn("2 files | 2 records", out)
            self.assertNotIn("Codex", out)

    def test_gzip_largest_snapshot_stream_parity_and_bad_checksum(self):
        (self.default / "a.jsonl").write_bytes(lines(assistant(2)))
        compressed = gzip.compress(lines(assistant(50)))
        archive = self.default / "old.jsonl.gz"
        archive.write_bytes(compressed)
        roots = [("Claude Code", self.default)]
        cache = WatchCache(roots)
        for expected in [50, 2]:
            rows, stats = ac.load(roots)
            timed, observed = cache.refresh()
            self.assertEqual(len(rows), 1)
            self.assertEqual(next(iter(rows))[-1][-1], expected)
            self.assertEqual(timed[0][-1][-1], expected)
            self.assertEqual(stats["unreadable"], observed["unreadable"])
            self.assertEqual(stats["unreadable"], int(expected == 2))
            archive.write_bytes(compressed[:-6])

    def test_cache_duration_fallback_never_counts_twice(self):
        usage = {
            "cache_creation": {"ephemeral_5m_input_tokens": 5, "ephemeral_1h_input_tokens": 12}
        }
        self.assertEqual(ac.tokens(usage, False), (0, 0, 17, 0))
        usage["cache_creation_input_tokens"] = 19
        self.assertEqual(ac.tokens(usage, False), (0, 0, 19, 0))

    def test_full_antigravity_transcript_only_when_canonical_missing(self):
        brain = self.home / "brain"
        folder = brain / "id/.system_generated/logs"
        folder.mkdir(parents=True)
        (folder / "transcript_full.jsonl").write_bytes(lines(transcript(1, 3)))
        self.assertEqual(len(ac.load([("Antigravity", brain)])[0]), 1)
        (folder / "transcript.jsonl").write_bytes(lines(transcript(2, 4)))
        self.assertEqual(len(ac.load([("Antigravity", brain)])[0]), 1)

    def test_check_empty_profile_is_offline(self):
        self.assertIn(
            "0 files | 0 records | no metered records", self.command("--check", "--claude-history")
        )
        self.assertFalse((self.home / "agentcost.html").exists())

    def test_report_keeps_all_three_tools(self):
        from test_agentcost import event, meta

        path = self.home / ".codex/archived_sessions"
        path.mkdir(parents=True)
        (path / "old.jsonl").write_bytes(lines(meta("id"), event(110)))
        path = self.home / ".gemini/antigravity/brain/id/.system_generated/logs"
        path.mkdir(parents=True)
        (path / "transcript.jsonl").write_bytes(lines(transcript(0, 5)))
        (self.default / "abc.jsonl").write_bytes(lines(assistant(9)))
        out = self.home / "combined.json"
        self.command("--json", "--share", "-o", out)
        self.assertEqual(
            {r["tool"] for r in json.loads(out.read_text())["rows"]},
            {"Codex", "Claude Code", "Antigravity"},
        )
