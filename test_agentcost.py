"""Run with python3 -B -m unittest -v."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import agentcost as ac


def event(total, last=100):
    return {
        "type": "event_msg",
        "timestamp": "2026-12-03T00:03:00+08:00",
        "payload": {
            "type": "token_count",
            "info": {
                "last_token_usage": {
                    "input_tokens": last,
                    "cached_input_tokens": 20,
                    "output_tokens": 10,
                    "reasoning_output_tokens": 8,
                    "total_tokens": last + 10,
                },
                "total_token_usage": {"total_tokens": total},
            },
        },
    }


def assistant(out):
    return {
        "type": "assistant",
        "timestamp": "2026-12-02T16:01:00Z",
        "cwd": "/hidden/folder",
        "message": {
            "id": "msg1",
            "model": "demo-code",
            "content": "private-message",
            "usage": {
                "input_tokens": 10,
                "cache_read_input_tokens": 8,
                "cache_creation_input_tokens": 4,
                "output_tokens": out,
            },
        },
    }


class ReportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def save(self, name, *events):
        path = self.root / name
        path.write_text("".join(json.dumps(e) + "\n" for e in events))
        return path

    def test_codex_cumulative_and_copies(self):
        events = [
            {"type": "session_meta", "payload": {"id": "same", "cwd": "/hidden/folder"}},
            {"type": "turn_context", "payload": {"model": "demo-large"}},
            event(110),
            event(110),
            event(220),
        ]
        self.save("x.jsonl", *events)
        self.save("copy.jsonl", *events)
        records, stats = ac.load([("Codex", self.root)], utc=True)
        (row,) = ac.aggregate(records, {})
        self.assertEqual((row["day"], row["calls"], stats["duplicates"]), ("2026-12-02", 2, 4))
        self.assertEqual([row[f] for f in ac.FIELDS], [160, 40, 0, 20])
        self.assertIsNone(row["cost"])

    def test_claude_streamed_parts_pricing_privacy(self):
        path = self.save("claude.jsonl", assistant(5), assistant(12), assistant(3))
        records, stats = ac.load([("Claude Code", path)], utc=True)
        rates = ac.read_rates(Path(ac.__file__).with_name("rates.demo.json"))
        (row,) = ac.aggregate(records, rates)
        self.assertEqual(stats["duplicates"], 2)
        self.assertEqual([row[f] for f in ac.FIELDS], [10, 8, 4, 12])
        self.assertAlmostEqual(row["cost"], 153.6 / 1e6)
        html = ac.render({"rows": [row]})
        self.assertNotIn("private-message", html)
        self.assertNotIn("/hidden/folder", html)

    def test_codex_old_reasoning(self):
        self.assertEqual(
            ac.tokens(
                {
                    "input_tokens": 2,
                    "output_tokens": 3,
                    "reasoning_output_tokens": 4,
                    "total_tokens": 9,
                },
                True,
            ),
            (2, 0, 0, 7),
        )

    def test_bad_log_records(self):
        path = self.save("x.jsonl", event(110), event(111, 1))
        with path.open("a") as f:
            f.write('{"usage":')
        records, stats = ac.load([("Codex", path), ("Claude Code", path)])
        self.assertEqual(len(records), 1)
        self.assertEqual(stats["invalid"], 2)

    def test_rates_reject_invalid_numbers(self):
        path = self.save("rates.json", {"a": {"input": 1, "read": -1, "write": 3, "output": 8}})
        with self.assertRaises(ValueError):
            ac.read_rates(path)

    def test_html_escapes_model(self):
        self.assertNotIn("</script><svg", ac.render({"model": "</script><svg onload=1>"}))

    def test_report_is_exclusive(self):
        path = self.root / "report.json"
        cmd = [sys.executable, "-B", ac.__file__, "--demo", "--json", "-o", str(path)]
        subprocess.run(cmd, check=True, capture_output=True)
        self.assertTrue(json.loads(path.read_text())["demo"])
        path.write_text("keep")
        self.assertNotEqual(subprocess.run(cmd, check=False, capture_output=True).returncode, 0)
        self.assertEqual(path.read_text(), "keep")

    def test_cumulative_baseline_delta_and_reset(self):
        def snapshot(base, read, out):
            row = event(1)
            row["payload"]["info"] = {
                "total_token_usage": {
                    "input_tokens": base,
                    "output_tokens": out,
                    "cached_input_tokens": read,
                    "total_tokens": base + out,
                }
            }
            return row

        path = self.save(
            "log.jsonl",
            snapshot(100, 50, 5),
            snapshot(120, 60, 7),
            snapshot(120, 60, 7),
            snapshot(40, 5, 3),
            snapshot(60, 6, 8),
        )
        records, stats = ac.load([("Codex", path)])
        self.assertEqual([r[-1] for r in records], [(10, 10, 0, 2), (19, 1, 0, 5)])
        self.assertEqual(stats["duplicates"], 1)
        self.assertEqual(stats["no_usage"], 2)

    def test_undivided_total_alone_is_not_billable(self):
        x = event(200)
        del x["payload"]["info"]["last_token_usage"]
        records, stats = ac.load([("Codex", self.save("x.jsonl", x))])
        self.assertFalse(records)
        self.assertEqual(stats["no_usage"], 1)

    def test_cumulative_fallback_after_regular_record(self):
        x = event(110)
        x["payload"]["info"]["total_token_usage"] = {
            "input_tokens": 100,
            "output_tokens": 10,
            "cached_input_tokens": 20,
        }
        y = event(0)
        y["payload"]["info"] = {
            "total_token_usage": {
                "input_tokens": 130,
                "cached_input_tokens": 30,
                "output_tokens": 15,
            }
        }
        records, _ = ac.load([("Codex", self.save("x.jsonl", x, y))])
        (row,) = ac.aggregate(records, {})
        self.assertEqual([row[f] for f in ac.FIELDS], [100, 30, 0, 15])

    def test_markerless_and_reset(self):
        x = event(110)
        del x["payload"]["info"]["total_token_usage"]
        path = self.save("x.jsonl", x, x, event(110), event(220), event(110))
        records, stats = ac.load([("Codex", path)])
        self.assertEqual(len(records), 4)
        self.assertEqual(stats["duplicates"], 1)

    def test_bad_aggregate_with_good_last(self):
        x = event(110)
        x["payload"]["info"]["total_token_usage"].update(input_tokens=80, output_tokens=10)
        records, _ = ac.load([("Codex", self.save("x.jsonl", x))])
        self.assertEqual(len(records), 1)

    def test_nanosecond_timestamp_on_all_python_versions(self):
        x = assistant(5)
        x["timestamp"] = "2026-11-15T00:31:06.239012932+08:00"
        path = self.save("x.jsonl", x)
        records, _ = ac.load([("Claude Code", path)], utc=True)
        (row,) = ac.aggregate(records, {})
        self.assertEqual(row["day"], "2026-11-14")

    def test_cumulative_drop_in_one_bucket_only(self):
        x = event(100)
        y = event(120)
        for row, base, read in ((x, 100, 70), (y, 120, 60)):
            row["payload"]["info"] = {
                "total_token_usage": {
                    "input_tokens": base,
                    "output_tokens": 10,
                    "cached_input_tokens": read,
                }
            }
        records, stats = ac.load([("Codex", self.save("x.jsonl", x, y))])
        self.assertFalse(records)
        self.assertEqual(stats["no_usage"], 2)

    def test_bad_fields_do_not_hide_following_records(self):
        bad = assistant(123)
        bad["cwd"] = ["not", "text"]
        malformed = assistant(3)
        malformed["timestamp"] = "???"
        path = self.save("x.jsonl", bad, assistant(-5), assistant(True), malformed, assistant(5))
        records, stats = ac.load([("Claude Code", path)])
        (row,) = ac.aggregate(records, {})
        self.assertEqual(row["output"], 5)
        self.assertEqual(stats["invalid"], 4)

    def test_duplicate_claude_without_message_id(self):
        x = assistant(2)
        del x["message"]["id"]
        x["uuid"] = "response"
        path = self.save("x.jsonl", x, x)
        records, stats = ac.load([("Claude Code", path)])
        self.assertEqual(len(records), 1)
        self.assertEqual(stats["duplicates"], 1)

    def test_project_labels(self):
        for names in (True, False):
            a = ac.project("/secret/a/core", names)
            b = ac.project("/secret/b/core", names)
            self.assertNotEqual(a, b)
            self.assertNotIn("secret", a)
            self.assertEqual("core" in a, names)
        self.assertTrue(ac.project(r"C:\other\repo", True).startswith("repo · "))
        self.assertEqual(ac.project("", True), "Unknown project")

    def test_share_merges_private_dimensions(self):
        rows = [
            ("2026-01-01", "Codex", "personal", "secret-A", (7, 1, 0, 4)),
            ("2026-01-01", "Codex", "client", "secret-B", (5, 3, 0, 1)),
            ("2026-01-01", "Claude Code", "personal", "secret-A", (6, 3, 2, 1)),
        ]
        rates = {"secret-A": {"input": 2, "read": 0, "write": 0, "output": 10}}
        data = ac.report(rows, {"files": 555}, rates, shared=True)
        self.assertEqual(set(data), {"rows", "shared", "demo", "utc"})
        self.assertTrue(data["shared"])
        self.assertEqual(len(data["rows"]), 2)
        for row in data["rows"]:
            self.assertIsNone(row["cost"])
            self.assertEqual((row["project"], row["model"]), ("Hidden", "Hidden"))
        row = next(r for r in data["rows"] if r["tool"] == "Codex")
        self.assertEqual((row["calls"], row["input"], row["read"], row["output"]), (2, 12, 4, 5))
        for word in ("personal", "client", "secret-A", "secret-B"):
            self.assertNotIn(word, json.dumps(data))

    def test_unused_prices_omitted(self):
        rows = [
            ("2026-01-01", "Codex", "demo", "known", (10, 1, 0, 3)),
            ("2026-01-01", "Codex", "demo", "unknown", (10, 1, 0, 3)),
        ]
        prices = {"input": 0, "read": 0, "write": 0, "output": 0}
        data = ac.report(rows, {}, {"known": prices, "unused": prices})
        self.assertEqual(data["rates"], {"known": prices})
        self.assertFalse(data["shared"])
        self.assertEqual([r["cost"] for r in data["rows"]], [0, None])

    def test_share_cli_ignores_rate_file_and_names(self):
        path = self.save("input.jsonl", assistant(2))
        cmd = [
            sys.executable,
            "-B",
            ac.__file__,
            "--claude",
            str(path),
            "--share",
            "--json",
            "--names",
            "--rates",
            "does-not-exist",
        ]
        result = subprocess.run(cmd, cwd=self.root, check=True, capture_output=True, text=True)
        self.assertNotIn("Scan:", result.stdout)
        report = self.root / "agentcost-share.json"
        data = json.loads(report.read_text())
        self.assertTrue(data["shared"])
        self.assertEqual(data["rows"][0]["project"], "Hidden")
        self.assertNotIn("stats", data)
        if os.name == "posix":
            self.assertEqual(report.stat().st_mode & 0o077, 0)

    @unittest.skipUnless(os.name == "posix", "POSIX symlinks")
    def test_skip_symlink_and_refuse_output_link(self):
        path = self.save("input.jsonl", assistant(2))
        link = self.root / "link.jsonl"
        link.symlink_to(path)
        records, stats = ac.load([("Claude Code", self.root)])
        self.assertEqual(len(records), 1)
        self.assertEqual(stats["unreadable"], 1)
        with self.assertRaises(FileExistsError):
            ac.save_report(link, "bad")
        self.assertNotEqual(path.read_text(), "bad")


if __name__ == "__main__":
    unittest.main()
