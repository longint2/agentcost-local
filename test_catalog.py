"""Synthetic usage and mocked price feeds only."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import agentcost as ac
import catalog


class CatalogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        mocked = patch.object(catalog, "CACHE", self.root / "cache")
        mocked.start()
        self.addCleanup(mocked.stop)

    def run_cli(self, *args):
        with (
            patch("sys.argv", ["agentcost.py", *map(str, args)]),
            redirect_stdout(io.StringIO()),
        ):
            ac.main()

    def test_daily_refresh_and_failure_retains_last_good_copy(self):
        sample = {
            "currency": "USD",
            "lastChecked": "2026-12-13",
            "plans": [
                {
                    "id": "chatgpt-plus",
                    "vendorName": "ChatGPT",
                    "plan": "Plus",
                    "monthlyUSD": 23,
                }
            ],
        }
        with (
            patch.object(catalog, "fetch", return_value=sample) as fetch,
            patch.object(catalog, "SOURCES", {"personal": "https://example.invalid"}),
            patch.object(catalog, "read_part", return_value={"date": "2026-01-01", "items": {}}),
            redirect_stdout(io.StringIO()),
        ):
            catalog.refresh()
            fetch.assert_not_called()
            catalog.refresh("on")
            path = catalog.CACHE / "personal.json"
            self.assertEqual(json.loads(path.read_text())["items"]["chatgpt-plus"][1], 23)
            catalog.refresh()
            fetch.assert_called_once_with("personal")
            old = path.read_bytes()
            for data in [
                OSError(),
                ValueError(),
                {"currency": "CNY"},
                {"currency": "USD", "plans": []},
            ]:
                fetch.side_effect = [data]
                with redirect_stderr(io.StringIO()) as err:
                    catalog.refresh("now")
                self.assertIn("offline", err.getvalue())
                self.assertEqual(path.read_bytes(), old)
            catalog.refresh("off")
            self.assertFalse((catalog.CACHE / "enabled").exists())

    def test_price_validation(self):
        for invalid in (-1, True, float("inf"), float("nan"), None, "2"):
            self.assertIsNone(catalog.rates({"input": invalid, "output": 2}))
        self.assertEqual(catalog.rates({"input": 1, "output": 4}), [1, 1, 1, 4])
        with self.assertRaises(ValueError):
            catalog.plans({"currency": "USD", "lastChecked": "2026-01-01", "plans": []})
        with self.assertRaises(ValueError):
            catalog.models({})
        with self.assertRaises(ValueError):
            catalog.plans(
                {
                    "currency": "USD",
                    "lastChecked": "2026-01-01",
                    "plans": [{"id": "a", "vendorName": "v", "plan": "t", "monthlyUSD": -1}],
                }
            )

    def test_long_context_per_request_and_explicit_overrides(self):
        db, meta = catalog.catalog()
        self.assertIsNone(meta["plans"]["chatgpt-enterprise"][1])
        m = "gpt-6.3-astra"
        self.assertEqual(db[m], db["openai/" + m])
        entries = [
            ("2026-12-10", "Codex", "a", m, (n, 200000, 0, 1000)) for n in (72000, 72000, 72001)
        ]
        prices = {}
        records = list(catalog.priced_records(entries, db, prices, {}))
        rows = ac.aggregate(records, prices)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["calls"], 2)
        self.assertAlmostEqual(rows[0]["cost"], 1.392)
        self.assertAlmostEqual(rows[1]["cost"], 1.372016)
        manual = {m: dict.fromkeys(ac.FIELDS, 1)}
        self.assertEqual(list(catalog.priced_records(entries, db, manual.copy(), manual)), entries)
        self.assertEqual(list(catalog.priced_records(entries, db, prices.copy(), prices)), records)

    def test_private_import_custom_provider_and_settings(self):
        usage = {
            "id": "private-id",
            "timestamp": "2026-12-14T09:00:00Z",
            "model": "gpt-6.3-astra",
            "project": "private-path",
            "text": "private-text",
            "usage": {"input": 20000, "read": 80000, "write": 0, "output": 10000},
        }
        path = self.root / "input.jsonl"
        bad = [
            dict(usage, timestamp="2026-12-12"),
            dict(usage, usage={"input": 1}),
            dict(usage, id=123),
        ]
        path.write_text("".join(json.dumps(x) + "\n" for x in [usage, usage, *bad]))
        config = self.root / "subscription.json"
        prefs = {
            "tool": "Example",
            "plan": "chatgpt-plus",
            "fee": "",
            "billing": "month",
            "fx": "7.1",
            "seats": "1",
            "renew": "31",
        }
        config.write_text(json.dumps(prefs))
        report = self.root / "report.json"
        self.run_cli("--usage", "Example", path, "--subscription", config, "--json", "-o", report)
        raw = report.read_text()
        self.assertNotIn("private-", raw)
        data = json.loads(raw)
        self.assertEqual(data["subscription"], prefs)
        self.assertEqual(data["stats"]["invalid"], 3)
        self.assertEqual(data["stats"]["duplicates"], 1)
        self.assertEqual(data["rows"][0]["cost"], 0.592)
        shared = self.root / "share.json"
        with patch.object(catalog, "refresh", side_effect=AssertionError()):
            self.run_cli(
                "--usage",
                "Example",
                path,
                "--subscription",
                self.root / "absent",
                "--share",
                "--json",
                "-o",
                shared,
            )
        self.assertEqual(set(json.loads(shared.read_text())), {"rows", "utc", "demo", "shared"})
        config.write_text(json.dumps(dict(prefs, extra="1000")))
        with self.assertRaises(ValueError):
            catalog.preferences(config)

    def test_developer_price_changes_and_incomplete_pages(self):
        gh = "| Copilot Free | Free |\n| Copilot Student | Free |\n" + "".join(
            f"| Copilot {tier} | $21 USD per month |\n"
            for tier in ("Pro", "Pro+", "Max", "Enterprise", "Business")
        )
        kiro = "".join(
            f"<p>{title}</p><b>$41</b><i>per user / month</i>"
            for title in [
                "KIRO FREE",
                "KIRO PRO",
                "KIRO PRO+",
                "KIRO PRO MAX",
                "KIRO POWER",
                "Credit pooling for teams of 2 or more",
            ]
        )
        self.assertEqual(catalog.developer_plans("github", gh)["items"]["github-Pro+"][1], 21)
        self.assertEqual(catalog.developer_plans("kiro", kiro)["items"]["kiro-Pro Max"][1], 41)
        for key, page in [("github", gh + gh), ("kiro", kiro.replace("month", "year"))]:
            with self.assertRaises(ValueError):
                catalog.developer_plans(key, page)

    def test_offline_bundled_and_corrupt_cache(self):
        catalog.CACHE.mkdir()
        (catalog.CACHE / "models.json").write_text("{broken")
        self.assertEqual(catalog.catalog(), catalog.catalog(bundled=True))
        db, info = catalog.catalog()
        self.assertIn("gpt-6.3-astra", db)
        self.assertIn("claude-opus-4-6", db)
        self.assertIn("kiro-Pro", info["plans"])
        self.assertIn("github-Pro", info["plans"])
