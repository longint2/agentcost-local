"""Run with python3 -B -m unittest -v."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from itertools import permutations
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


def meta(owner, **fields):
    return {"type": "session_meta", "payload": {"id": owner, "cwd": "/" + owner, **fields}}


def turn(name, cwd, **fields):
    return {"type": "turn_context", "payload": {"turn_id": name, "cwd": "/" + cwd, **fields}}


def fork():
    prefix = [meta("A"), turn("one", "A"), event(110), turn("two", "A"), event(220)]
    parent = [*prefix, turn("three", "A"), event(330)]
    child = [meta("B", forked_from_id="A"), *prefix, turn("new", "B"), event(330)]
    return parent, child


def totals(records):
    amounts = Counter()
    for _, _, label, _, values in records:
        amounts[label] += sum(values)
    return dict(amounts)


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

    def test_fork_direct_scan_both_orders(self):
        parent, child = fork()
        a = self.save("a.jsonl", *parent)
        b = self.save("b.jsonl", *child)
        for paths in ((a, b), (b, a)):
            records, stats = {}, Counter()
            for path in paths:
                with path.open("rb") as handle:
                    ac.scan(handle, path, "Codex", records, stats, False, True)
            self.assertEqual(
                totals(records.values()),
                {ac.project("/A", False): 330, ac.project("/B", False): 110},
            )
            self.assertEqual(stats["replayed"], 2)
            self.assertEqual(stats["ambiguous"], 0)

    def test_nested_fork_replays_parent_once_in_every_file_order(self):
        a, b = fork()
        c = [meta("C", forked_from_id="B"), *b, turn("third", "C"), event(440)]
        # Copied B has the same new turn but an independently written timestamp.
        c[-3] = dict(c[-3], timestamp="2026-12-05T00:00:00Z")
        expected = {ac.project("/" + name, False): n for name, n in zip("ABC", (330, 110, 110))}
        for order in permutations([a, b, c]):
            for name, events in zip("abc", order):
                self.save(name + ".jsonl", *events)
            rows, stats = ac.load([("Codex", self.root)], utc=True)
            self.assertEqual(totals(rows), expected)
            self.assertEqual(stats["replayed"], 5)
            self.assertEqual(stats["ambiguous"], 0)
            self.assertEqual({row[0] for row in rows}, {"2026-12-02"})

    def test_nested_fork_independent_turn_at_same_counter_survives(self):
        a, b = fork()
        c = [meta("C", forked_from_id="B"), *b[:-2], turn("other", "C"), event(330)]
        for name, events in zip("abc", [a, b, c]):
            self.save(name + ".jsonl", *events)
        rows, stats = ac.load([("Codex", self.root)])
        self.assertEqual(sum(totals(rows).values()), 550)
        self.assertEqual(totals(rows)[ac.project("/C", False)], 110)
        self.assertEqual(stats["replayed"], 4)

    def test_nested_fork_changed_usage_is_not_silently_removed(self):
        a, b = fork()
        c = [meta("C", forked_from_id="B"), *b[:-1], event(330, 99)]
        for name, events in zip("abc", [a, b, c]):
            self.save(name + ".jsonl", *events)
        rows, stats = ac.load([("Codex", self.root)])
        self.assertEqual(totals(rows)["Uncertain origin"], 109)
        self.assertEqual(stats["ambiguous"], 1)
        self.assertEqual(stats["replayed"], 4)

    def test_fork_new_timestamps_and_duplicate_rollouts(self):
        parent, child = fork()
        for i in (3, 5):
            child[i] = dict(child[i], timestamp="2026-12-05T00:00:00Z")
        self.save("a-child.jsonl", *child)
        self.save("b-child-copy.jsonl", *child)
        self.save("c-parent.jsonl", *parent)
        self.save("d-parent-copy.jsonl", *parent)
        records, stats = ac.load([("Codex", self.root)], names=True, utc=True)
        self.assertEqual(
            totals(records), {ac.project("/A", True): 330, ac.project("/B", True): 110}
        )
        self.assertEqual({r[0] for r in records}, {"2026-12-02"})
        self.assertEqual((stats["replayed"], stats["duplicates"]), (2, 8))

    def test_fork_divergence_continues_beyond_parent_log(self):
        parent, child = fork()
        self.save(
            "b.jsonl", *child, turn("four", "B"), event(440), turn("five", "next"), event(550)
        )
        self.save("z-parent.jsonl", *parent)
        records, stats = ac.load([("Codex", self.root)])
        self.assertEqual(
            totals(records),
            {
                ac.project("/A", False): 330,
                ac.project("/B", False): 220,
                ac.project("/next", False): 110,
            },
        )
        self.assertEqual(stats["ambiguous"], 0)

    def test_fork_single_metadata_is_not_a_replay(self):
        for owner in ("B", "C"):
            self.save(owner + ".jsonl", meta(owner, forked_from_id="A"), event(110))
        records, stats = ac.load([("Codex", self.root)])
        self.assertEqual(
            totals(records), {ac.project("/B", False): 110, ac.project("/C", False): 110}
        )
        self.assertEqual(stats["ambiguous"], 0)

    def test_fork_without_a_matching_source(self):
        _, child = fork()
        self.save("b.jsonl", *child)
        self.save("copy.jsonl", *child)
        records, stats = ac.load([("Codex", self.root)])
        self.assertEqual(totals(records), {"Uncertain origin": 330})
        self.assertEqual((stats["ambiguous"], stats["replayed"]), (3, 0))
        shared = ac.report(records, stats, {}, shared=True)
        self.assertNotIn("stats", shared)
        self.assertNotIn("Uncertain origin", json.dumps(shared))

    def test_fork_counter_alone_cannot_prove_replay(self):
        self.save("a.jsonl", meta("A"), event(110))
        self.save("b.jsonl", meta("B"), meta("A"), event(110))
        records, stats = ac.load([("Codex", self.root)])
        self.assertEqual(totals(records), {ac.project("/A", False): 110, "Uncertain origin": 110})
        self.assertEqual((stats["ambiguous"], stats["duplicates"]), (1, 0))

    def test_fork_without_turn_ids_requires_matching_context(self):
        prefix = [meta("A"), turn(None, "A"), event(110)]
        self.save("a.jsonl", *prefix, event(220))
        self.save("b.jsonl", meta("B"), *prefix, turn(None, "B"), event(220))
        records, stats = ac.load([("Codex", self.root)])
        self.assertEqual(totals(records), {ac.project("/A", False): 220, "Uncertain origin": 110})
        self.assertEqual((stats["ambiguous"], stats["replayed"]), (1, 1))

    def test_fork_explicit_ordinal_uses_stored_position(self):
        self.save("a.jsonl", meta("A"), turn("old", "A"), event(110))
        self.save(
            "b.jsonl",
            meta("B", subagent_history_start_ordinal=710, forked_from_id="A"),
            meta("A"),
            turn("old", "A"),
            dict(event(110), ordinal=709),
            dict(event(110), ordinal=710),
        )
        records, stats = ac.load([("Codex", self.root)])
        self.assertEqual(
            totals(records), {ac.project("/A", False): 110, ac.project("/B", False): 110}
        )
        self.assertEqual((stats["ambiguous"], stats["replayed"]), (0, 1))

    def test_explicit_inheritance_without_parent_remains_visible(self):
        for owner in ("B", "C"):
            self.save(
                owner + ".jsonl",
                meta(owner, subagent_history_start_ordinal=710, forked_from_id="A"),
                meta("A"),
                turn("old", "A"),
                dict(event(110), ordinal=709),
                dict(event(220), ordinal=710),
            )
        records, stats = ac.load([("Codex", self.root)])
        self.assertEqual(
            totals(records),
            {ac.project("/B", False): 110, ac.project("/C", False): 110, "Uncertain origin": 220},
        )
        self.assertEqual(stats["ambiguous"], 2)

    def test_fork_changed_count_with_same_turn_is_not_a_copy(self):
        parent, child = fork()
        child[3] = event(110, 99)
        self.save("a.jsonl", *parent)
        self.save("b.jsonl", *child)
        records, stats = ac.load([("Codex", self.root)])
        self.assertEqual((stats["ambiguous"], stats["replayed"]), (1, 1))
        self.assertEqual(totals(records)["Uncertain origin"], 109)

    def test_fork_same_project_new_turn_charged_again(self):
        parent, child = fork()
        child[-2] = turn("independent", "A")
        self.save("a.jsonl", *parent)
        self.save("b.jsonl", *child)
        records, _ = ac.load([("Codex", self.root)])
        self.assertEqual(totals(records), {ac.project("/A", False): 440})

    def test_claude_streamed_parts_pricing_privacy(self):
        path = self.save("claude.jsonl", assistant(5), assistant(12), assistant(3))
        records, stats = ac.load([("Claude Code", path)], utc=True)
        rates = ac.read_rates(Path(ac.__file__).with_name("rates.demo.json"))
        (row,) = ac.aggregate(records, rates)
        self.assertEqual(stats["duplicates"], 2)
        self.assertEqual([row[f] for f in ac.FIELDS], [10, 8, 4, 12])
        self.assertAlmostEqual(row["cost"], 153.6 / 1e6)
        html = ac.render({"rows": [row], "rates": rates})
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
        records = [("2026-01-01", "tool", "project", "</script><svg onload=1>", (1, 2, 3, 4))]
        for detailed in (True, False):
            html = ac.render(ac.report(records, {}, {}), detailed=detailed)
            self.assertNotIn("</script><svg", html)
            self.assertIn(r"\u003c/script>", html)

    def test_detailed_report_opens_analysis(self):
        html = ac.render(ac.report(ac.demo(), {}, {}, demo=True), detailed=True)
        overview, analysis = html.split('<details id="analysis" open>')
        self.assertIn('id="headline"', overview)
        self.assertIn('id="fee"', overview)
        self.assertIn('id="subEditor" hidden', overview)
        for key in ("days", "project", "model", "budget", "weekly", "spikes"):
            self.assertIn(f'id="{key}"', analysis)
            self.assertNotIn(f'id="{key}"', overview)

    def test_offline_report_contains_weekly_comparison(self):
        for shared in (True, False):
            html = ac.render(ac.report(ac.demo(), {}, {}, demo=True, shared=shared), detailed=True)
            for placeholder in ("/*DATA*/null", "/*WEEKLY*/", "/*STYLES*/", "/*SCRIPT*/"):
                self.assertNotIn(placeholder, html)
            self.assertEqual(html.count("function compareWeeks("), 1)
            self.assertIn('id="weekly"', html)
            self.assertNotIn("<script src=", html)

    def test_budget_is_embedded_and_opt_in(self):
        for shared in (False, True):
            html = ac.render(ac.report(ac.demo(), {}, {}, demo=True, shared=shared), detailed=True)
            self.assertNotIn("/*BUDGET*/", html)
            self.assertEqual(html.count("function checkBudget("), 1)
            self.assertIn('id="budget" hidden', html)
            self.assertIn('id="budgetEditor"', html)
            self.assertNotIn("localStorage", html)

    def test_offline_cost_analysis_uses_embedded_modules(self):
        for shared in (True, False):
            html = ac.render(ac.report(ac.demo(), {}, {}, demo=True, shared=shared), detailed=True)
            for placeholder in ("/*PRICING*/", "/*SPIKES*/"):
                self.assertNotIn(placeholder, html)
            for fn in ("priceUsage", "compareRates", "detectSpikes"):
                self.assertEqual(html.count("function " + fn + "("), 1)
            for name in ("spikes", "scenarios"):
                self.assertIn('id="' + name + '" hidden', html)
            self.assertNotIn("<script src=", html)

    def test_external_links_only_appear_in_full_demo(self):
        for demo, shared in ((True, False), (False, False), (True, True), (False, True)):
            html = ac.render(ac.report(ac.demo(), {}, {}, demo=demo, shared=shared))
            self.assertEqual("https://github.com/longint2/" in html, demo and not shared)
            self.assertNotIn("<!--DEMO-LINKS-->", html)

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

    def test_codex_empty_snapshot_needs_matching_cumulative_evidence(self):
        def sample(base, empty=False):
            row = event(base + 10)
            info = row["payload"]["info"]
            info["total_token_usage"].update(
                input_tokens=base, output_tokens=10, cached_input_tokens=20
            )
            if empty:
                info["last_token_usage"] = {
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cached_input_tokens": 0,
                    "cache_write_input_tokens": 0,
                    "reasoning_output_tokens": 0,
                    "total_tokens": 123,
                }
            return row

        next_row = sample(120)
        del next_row["payload"]["info"]["last_token_usage"]
        path = self.save("same.jsonl", sample(100), sample(100, True), next_row)
        rows, stats = ac.load([("Codex", path)])
        self.assertEqual([x[-1] for x in rows], [(80, 20, 0, 10), (20, 0, 0, 0)])
        self.assertEqual((stats["duplicates"], stats["invalid"]), (1, 0))

    def test_codex_zero_components_with_unproven_totals_still_invalid(self):
        def bad(n):
            row = event(n)
            row["payload"]["info"] = {
                "last_token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 123},
                "total_token_usage": {"input_tokens": n, "output_tokens": 0, "total_tokens": n},
            }
            return row

        path = self.save("changed.jsonl", bad(100), event(110), bad(120))
        rows, stats = ac.load([("Codex", path)])
        self.assertEqual(len(rows), 1)
        self.assertEqual((stats["duplicates"], stats["invalid"]), (0, 2))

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
