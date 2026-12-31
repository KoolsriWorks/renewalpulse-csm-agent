import io
import unittest
from contextlib import redirect_stdout
from copy import deepcopy

from agent.stats import print_summary, summarize


PRICES = {'fast': {'input': 2, 'output': 5, 'cached': .5}}


def row(seconds=1, ok=True, policy='default'):
    call = dict(input=100, cached=20, thinking=10, output=30, total=140, served='other')
    stage = dict(agent='planner', requested='fast', seconds=seconds / 2, calls=[call])
    return dict(policy=policy, ok=ok, seconds=seconds, error=None if ok else 'private',
                metrics=dict(agents=[stage], calls=1))


class StatsTests(unittest.TestCase):
    def test_policies_and_failed_attempts(self):
        rows = [row(3), row(7, False, 'alt'), row(1), row(100, False)]
        original = deepcopy(rows)
        stats, failed = summarize(rows, PRICES)
        self.assertEqual(rows, original)
        self.assertEqual((stats['policy'], stats['successful'], stats['failed']), ('default', 2, 1))
        self.assertEqual(stats['p50_seconds'], 2)
        self.assertAlmostEqual(stats['p95_seconds'], 2.9)
        self.assertEqual(stats['calls'], 3)
        self.assertEqual(stats['agents']['planner']['p50_seconds'], 1)
        self.assertEqual(stats['agents']['planner']['calls'], 3)
        self.assertEqual(stats['tokens'], dict(input=300, cached=60, thinking=30, output=90, total=420))
        self.assertAlmostEqual(stats['usd_per_success'], 370 * 3 / 2 / 1_000_000)
        self.assertIsNone(failed['usd_per_success'])
        self.assertIsNone(failed['p95_seconds'])
        self.assertEqual(failed['tokens']['total'], 140)
        output = io.StringIO()
        with redirect_stdout(output):
            print_summary([stats, failed])
        self.assertNotIn('private', output.getvalue())
        self.assertIn('alt', output.getvalue())

    def test_missing_metrics(self):
        stats, = summarize([row(), dict(row(ok=False), metrics=None)], PRICES)
        self.assertEqual(stats['p95_seconds'], 1)
        self.assertIsNone(stats['calls'])
        self.assertIsNone(stats['tokens']['total'])
        self.assertIsNone(stats['usd_per_success'])
        self.assertEqual(summarize([]), [])

    def test_unknown_or_inconsistent_usage(self):
        for change in (dict(cached=None), dict(cached=101), dict(total=150), dict(thinking=None)):
            failed = row(ok=False)
            failed['metrics']['agents'][0]['calls'][0].update(change)
            stats, = summarize([row(), failed], PRICES)
            self.assertIsNone(stats['usd_per_success'])

    def test_multiple_models_and_calls(self):
        review = row()
        metrics = review['metrics']
        planner = metrics['agents'][0]
        planner['calls'] *= 2
        metrics['agents'].append(dict(planner, agent='writer', requested='slow'))
        metrics['calls'] = 4
        for prices in (None, PRICES, dict(PRICES, slow={'input': 1, 'output': 3})):
            self.assertIsNone(summarize([review], prices)[0]['usd_per_success'])
        prices = dict(PRICES, slow={'input': 1, 'output': 3, 'cached': 0})
        stats, = summarize([review], prices)
        self.assertEqual(stats['calls'], 4)
        self.assertAlmostEqual(stats['usd_per_success'], 2 * (370 + 200) / 1_000_000)
