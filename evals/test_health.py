"""Offline regression checks against the synthetic snapshot."""

import json
from pathlib import Path
import unittest

from agent import health


class HealthTests(unittest.TestCase):
    def test_golden_reviews(self):
        cases = json.loads(Path(__file__).with_name("golden_cases.json").read_text())
        self.assertEqual(health.list_managed_accounts(), [c["account"] for c in cases if "risk" in c])
        for case in cases:
            with self.subTest(case=case):
                result = health.review_account(case["account"], case["discount"])
                self.assertEqual(json.loads(json.dumps(result)), result)
                if "error" in case:
                    self.assertEqual(case["error"], result["error"])
                    self.assertTrue(result["hint"])
                else:
                    self.assertEqual(case, {key: result[key] for key in case})
                    self.assertTrue(result["reasons"])
                    self.assertTrue(result["actions"])

    def test_strict_inputs(self):
        for value in (True, False, -1, 10.0, "10", None):
            with self.subTest(discount=value):
                result = health.review_account("Northwind Retail", value)
                self.assertEqual(result["error"], "invalid_input")
        self.assertEqual(health.review_account([])["error"], "invalid_input")

    def test_policy_boundary(self):
        plan = health.create_renewal_action_plan
        self.assertEqual(plan("Northwind Retail", 10)["discount"], 10)
        blocked = plan("Northwind Retail", 11)
        self.assertIn("VP approval", blocked["hint"])
        self.assertNotIn("actions", blocked)

    def test_lookups_and_recovery(self):
        account = "Northwind Retail"
        review = health.review_account(account)
        for tool, field in ((health.get_account_health_metrics, "metrics"),
                            (health.list_open_support_tickets, "tickets"),
                            (health.search_prior_meeting_notes, "notes")):
            with self.subTest(field=field):
                self.assertEqual(tool(account)[field], review[field])
                self.assertIn("list_managed_accounts", tool("UnknownCorp")["hint"])
        review["tickets"].clear()
        self.assertTrue(health.list_open_support_tickets(account)["tickets"])
