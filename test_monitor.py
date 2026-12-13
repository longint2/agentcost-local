"""Reproducible clock and CLI checks. Never read personal session logs."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import agentcost
from monitor import display, simulation, snapshot
from test_agentcost import assistant

NOW = datetime(2026, 6, 2, 0, 3, tzinfo=timezone.utc)
RATES = {"m": {"input": 1, "read": 0.2, "write": 2, "output": 5}}


def usage(age, name="m", label="project", values=(1_000_000, 0, 0, 0)):
    return (NOW - timedelta(seconds=age), "Codex", label, name, values)


def cli(*args):
    return subprocess.run(
        [sys.executable, "-B", agentcost.__file__, *args],
        capture_output=True,
        check=False,
        timeout=10,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )


class MonitorTest(unittest.TestCase):
    def test_rolling_boundaries_are_independent_of_midnight(self):
        rows = [usage(age) for age in [-1, 0, 180, 181, 299, 300, 3599, 3600]]
        frame = snapshot(rows, {}, RATES, NOW, utc=True)
        self.assertEqual(frame["today"]["calls"], 2)
        self.assertEqual(frame["last_5m"]["calls"], 4)
        self.assertEqual(frame["last_5m"]["tokens_per_minute"], 800000)
        self.assertEqual(frame["last_60m"]["usd"], 6)
        self.assertEqual(frame["future"], 1)

    @unittest.skipUnless(hasattr(time, "tzset"), "Requires POSIX timezone selection")
    def test_daylight_saving_uses_the_offset_at_local_midnight(self):
        try:
            with patch.dict(os.environ, TZ="EST5EDT,M3.2.0,M11.1.0"):
                time.tzset()
                # 04:00 EDT after the spring change, midnight was still EST.
                now = datetime(2026, 3, 8, 8, tzinfo=timezone.utc)
                rows = [
                    (now - timedelta(seconds=s), *usage(0)[1:]) for s in (10800, 10801)
                ]
                self.assertEqual(snapshot(rows, {}, RATES, now)["today"]["calls"], 1)
                self.assertEqual(
                    snapshot(rows, {}, RATES, now, utc=True)["today"]["calls"], 2
                )
        finally:
            time.tzset()

    def test_empty_and_free_are_distinct(self):
        frame = snapshot([], {}, {}, NOW)
        self.assertIsNone(frame["last_5m"]["tokens_per_minute"])
        self.assertIsNone(frame["today"]["usd"])
        free = {"m": dict.fromkeys(agentcost.FIELDS, 0)}
        frame = snapshot([usage(0)], {}, free, NOW)
        self.assertEqual(frame["last_5m"]["usd"], 0)
        self.assertIn("$0.00", display(frame))

    def test_missing_prices_apply_per_window_and_do_not_expose_identifiers(self):
        rows = [usage(0), usage(400, "unknown-model", "private-project")]
        frame = snapshot(rows, {}, RATES, NOW, utc=True)
        self.assertEqual(frame["last_5m"]["usd"], 1)
        self.assertIsNone(frame["last_60m"]["usd"])
        self.assertEqual(frame["last_60m"]["unpriced_tokens"], 1_000_000)
        self.assertNotIn("private-project", json.dumps(frame))
        self.assertNotIn("unknown-model", json.dumps(frame))
        self.assertIn("Missing prices", display(frame))

    def test_prices_cover_each_bucket_and_preserve_subcent_activity(self):
        rows = [usage(0, values=(100, 100, 100, 100))]
        frame = snapshot(rows, {}, RATES, NOW)
        self.assertEqual(frame["last_5m"]["usd"], 0.00082)
        self.assertIn("<$0.01", display(frame))
        large = {"m": dict.fromkeys(agentcost.FIELDS, 1e308)}
        self.assertIsNone(snapshot(rows, {}, large, NOW)["last_5m"]["usd"])

    def test_incomplete_and_uncertain_usage_warn(self):
        rows = [usage(30, label="Uncertain origin")]
        frame = snapshot(
            rows, {"invalid": 3, "unreadable": 1, "duplicates": 5}, RATES, NOW
        )
        self.assertEqual(frame["skipped"], 4)
        self.assertEqual(frame["today"]["uncertain_tokens"], 1_000_000)
        self.assertIn("Uncertain", display(frame))
        self.assertIn("跳过", display(frame, zh=True))

    def test_demo_is_bounded_and_moves_forward(self):
        self.assertEqual(len(list(simulation(1_000_000))), 1504)
        self.assertEqual(
            list(simulation(1))[-1][0] - list(simulation(0))[-1][0],
            timedelta(minutes=1),
        )

    def test_demo_cli_returns_one_frame_and_supports_zh(self):
        result = cli("--demo", "--watch", "--once", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        frame = json.loads(result.stdout)
        self.assertTrue(frame["demo"])
        self.assertEqual(frame["last_5m"]["tokens_per_minute"], 5300)
        self.assertEqual(frame["today"]["usd"], 0.7195)
        zh = cli("--demo", "--watch", "--once", "--lang", "zh")
        self.assertIn("近 5 分钟", zh.stdout.decode())
        self.assertNotIn(b"\x1b", zh.stdout)

    def test_cli_uses_only_explicit_sources_and_never_prints_messages(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "private.jsonl"
            sample = assistant(18)
            sample["timestamp"] = (
                datetime.now(timezone.utc) - timedelta(seconds=2)
            ).isoformat()
            log.write_text(json.dumps(sample))
            result = cli("--watch", "--once", "--claude", str(log), "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["last_5m"]["tokens"], 40)
            for text in (b"private", b"msg1", b"hidden", b"demo-code"):
                self.assertNotIn(text, result.stdout)
            self.assertEqual(list(Path(directory).iterdir()), [log])

    def test_cli_rejects_incompatible_flags_before_opening_inputs(self):
        for options in [
            ["--once"],
            ["--interval", "3"],
            ["--watch", "--share"],
            ["--watch", "--names"],
            ["--watch", "-o", "report.html"],
            ["--watch", "--interval", "0"],
            ["--watch", "--interval", "3601"],
            ["--watch", "--claude", "secret"],
        ]:
            self.assertEqual(cli("--demo", *options).returncode, 2, options)
