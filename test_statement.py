"""Date range reports keep daily summaries and a default billing cycle."""

import json
import unittest
from datetime import date

import agentcost as ac
from statement import cycle_start, monthly_fee, statement


def record(day="2026-02-02", tool="Example", model="vendor/custom", project="private-project"):
    return (day, tool, project, model, (1000000, 500000, 100000, 200000))


RATES = {"vendor/custom": {"input": 2, "read": 0.2, "write": 3, "output": 5}}
PREFS = {
    "tool": "Example",
    "billing": "month",
    "seats": "1",
    "fee": "",
    "plan": "",
    "renew": "1",
    "fx": "",
}


class StatementTests(unittest.TestCase):
    def test_snapshot_omits_unrelated_data_and_old_dashboard(self):
        rows = [record("2026-01-31", model="older-model"), record()]
        data = ac.report(rows, {"files": 5}, RATES)
        data["catalog"] = {"plans": {"irrelevant-plan": ["Not selected", 1, 2]}}
        html = ac.render(data)
        for text in (
            "private-project",
            "irrelevant-plan",
            "<details",
            'id="project"',
            'id="budget"',
            'id="analysis"',
            "/*DATA*/",
            "localStorage",
        ):
            self.assertNotIn(text, html)
        snapshot = json.loads(html.split('type="application/json">')[1].split("</script>")[0])
        self.assertEqual(snapshot, statement(data))
        self.assertIsNone(snapshot["fee"])
        self.assertEqual(snapshot["earliest"], "2026-01-31")
        self.assertEqual(snapshot["first"], "2026-02-02")
        day = snapshot["history"][snapshot["first"]]
        self.assertEqual(sum(day["usage"].values()), 1800000)
        self.assertEqual(day["costs"], {"input": 2, "read": 0.1, "write": 0.3, "output": 1})
        self.assertAlmostEqual(day["amounts"]["vendor/custom"], 3.4)
        self.assertIn("older-model", snapshot["history"]["2026-01-31"]["usage"])
        self.assertFalse(snapshot["byTool"])

    def test_reference_monthly_prices_require_one_tool_and_do_not_choose_a_tier(self):
        data = ac.report([record()], {}, RATES)
        data["catalog"] = {
            "plans": {
                "basic": ["Example Basic", 0, None],
                "pro": ["Example Pro", 11, 100],
                "custom": ["Enterprise", None, None],
            }
        }
        view = statement(data)
        self.assertIsNone(view["fee"])
        self.assertEqual(view["monthly"], [["Example Basic", 0], ["Example Pro", 11]])
        data["rows"].append(dict(data["rows"][0], tool="Other"))
        self.assertNotIn("monthly", statement(data))
        self.assertNotIn("monthly", statement(dict(data, shared=True)))

    def test_group_by_tool_preserves_full_total(self):
        rows = [record(), record(tool="Custom app"), record(project="another")]
        view = statement(ac.report(rows, {}, RATES))
        self.assertTrue(view["byTool"])
        day = view["history"]["2026-02-02"]
        self.assertEqual(sum(day["usage"].values()), sum(day["counts"].values()))
        self.assertAlmostEqual(day["amounts"]["Example"], 6.8)
        self.assertAlmostEqual(sum(day["costs"].values()), 10.2)
        self.assertNotIn("vendor/custom", json.dumps(view))

    def test_shared_snapshot_has_no_settings_pricing_or_model(self):
        data = ac.report(
            [record("2026-01-15", tool="Private"), record()], {"invalid": 4}, RATES, shared=True
        )
        data["subscription"] = dict(PREFS, fee="999.99")
        view = statement(data)
        self.assertEqual(view["history"], {"2026-02-02": {"usage": {"Example": 1800000}}})
        self.assertEqual(view["earliest"], "2026-02-02")
        self.assertNotIn("Private", json.dumps(view))
        self.assertTrue(view["byTool"])
        self.assertTrue(
            {"fee", "counts", "costs", "stats", "catalog", "missing", "subtotal"}.isdisjoint(view)
        )
        self.assertNotIn("vendor/custom", ac.render(data))
        self.assertNotIn("999.99", ac.render(data))

    def test_partial_rate_coverage_never_implies_total(self):
        rows = [record(), record(model="unpriced"), record(model="unpriced")]
        data = ac.report(rows, {}, RATES)
        data["subscription"] = dict(PREFS, fee="12")
        view = statement(data)
        day = view["history"][view["last"]]
        self.assertEqual(len(day["missing"]), 1)
        self.assertAlmostEqual(sum(day["amounts"].values()), 3.4)
        self.assertEqual(sum(day["usage"].values()), 5400000)
        self.assertNotIn("fee", view)
        self.assertNotIn("costs", day)
        self.assertNotIn("amounts", statement(ac.report(rows, {}, {}))["history"][view["last"]])

    def test_free_rates_and_missing_rates_differ(self):
        view = statement(ac.report([record()], {}, {"vendor/custom": dict.fromkeys(ac.FIELDS, 0)}))
        day = view["history"][view["last"]]
        self.assertNotIn("missing", day)
        self.assertEqual(sum(day["costs"].values()), 0)

    def test_subscription_uses_only_its_own_source_and_last_record(self):
        rows = [
            record("2026-01-30"),
            record("2026-01-31"),
            record(),
            record("2026-03-20", "Elsewhere"),
        ]
        data = ac.report(rows, {}, RATES)
        data["subscription"] = dict(PREFS, renew="31", billing="year", seats="3", plan="tier")
        data["catalog"] = {"plans": {"tier": ["Test", 8, 71.99]}}
        view = statement(data)
        self.assertEqual((view["first"], view["last"]), ("2026-01-31", "2026-02-02"))
        self.assertEqual(view["tools"], ["Example"])
        self.assertEqual(view["earliest"], "2026-01-30")
        self.assertEqual(
            sum(
                sum(item["usage"].values())
                for day, item in view["history"].items()
                if day >= view["first"]
            ),
            3600000,
        )
        self.assertEqual(view["fee"], 1800)
        data["catalog"]["plans"]["tier"][2] = 120
        self.assertEqual(statement(data)["fee"], 3000)

    def test_monthly_fee_defaults_overrides_and_zero(self):
        self.assertIsNone(monthly_fee(PREFS, {}))
        plans = {"tier": ["Test", 10, None]}
        self.assertIsNone(monthly_fee(dict(PREFS, plan="tier", billing="year"), plans))
        self.assertEqual(monthly_fee(dict(PREFS, plan="tier", fee="0"), plans), 0)
        self.assertEqual(monthly_fee(dict(PREFS, plan="tier", fee="12.34", seats="2"), plans), 2468)

    def test_cycle_clamps_independently_every_month(self):
        self.assertEqual(cycle_start(date(2024, 3, 30), 31), date(2024, 2, 29))
        self.assertEqual(cycle_start(date(2024, 3, 31), 31), date(2024, 3, 31))
        self.assertEqual(cycle_start(date(2026, 1, 2), 15), date(2025, 12, 15))

    def test_incomplete_logs_warn_and_suppress_multiple(self):
        for stats, project in [
            ({"invalid": 1}, "x"),
            ({"unreadable": 1}, "x"),
            ({}, "Uncertain origin"),
        ]:
            data = ac.report([record(project=project)], stats, RATES)
            data["subscription"] = dict(PREFS, fee="12")
            view = statement(data)
            self.assertTrue(view["incomplete"] or view["history"][view["last"]].get("uncertain"))
            self.assertNotIn("fee", view)
