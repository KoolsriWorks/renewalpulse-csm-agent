import unittest
from agent.routing import planner_route
from agent.health import review_account


class RoutingTests(unittest.TestCase):
    def test_risk_tiers(self):
        for name, role in [('Northwind Retail','PLAN_MODEL'), ('Cedar Health','LITE_MODEL'),
                           ('Harbor Logistics','FAST_MODEL'), ('Beacon Media','FAST_MODEL')]:
            self.assertEqual(planner_route(review_account(name), 'dynamic', True)[0], role)

    def test_overrides_and_fallback(self):
        low = review_account('Cedar Health')
        self.assertEqual(planner_route(low,'dynamic',False)[0], 'FAST_MODEL')
        self.assertEqual(planner_route(low,'mixed',True)[0], 'PLAN_MODEL')
        self.assertEqual(planner_route(review_account('Cedar Health', 5),'dynamic',True)[0], 'PLAN_MODEL')
        self.assertEqual(planner_route(review_account('Northwind Retail'),'flash',True)[0], 'FAST_MODEL')
        low['tickets'] = [{'priority':'P1'}]
        self.assertEqual(planner_route(low,'dynamic',True)[0], 'PLAN_MODEL')
        with self.assertRaises(ValueError):
            planner_route(low,'bad',True)
