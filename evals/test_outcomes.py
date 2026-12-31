"""Offline outcome comparisons across synthetic account reviews."""

from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from agent.health import review_account
from agent.outcomes import OutcomeTracker


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / 'reviews.db')
        self.tracker = OutcomeTracker(self.path)
        self.facts = review_account('Northwind Retail')
        self.action = self.facts['actions'][0]

    def test_minimal_baseline(self):
        report = self.tracker.record(self.facts, self.action, '2026-03-01')
        self.assertIn('Baseline', report)
        self.assertIn('Gap to 60% adoption: 12 percentage points', report)
        self.assertIn('Open P1 now: CD-101', report)
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute('SELECT * FROM outcomes').fetchall()
        self.assertEqual(rows, [('Northwind Retail', '2026-03-01', 'high', self.action,
                                 48, -32, '["CD-101"]', 0)])

    def test_change_and_confirmation_across_instances(self):
        self.tracker.record(self.facts, self.action, '2026-03-01')
        self.facts['metrics'].update(adoption_pct=62, usage_change_pct=-10)
        self.facts['tickets'][0]['priority'] = 'P2'
        self.facts['risk'] = 'low'
        follow_up = self.facts['actions'][-1]
        self.facts['actions'] = [follow_up]
        report = OutcomeTracker(self.path).record(self.facts, follow_up, '2026-04-01', True)
        for text in ('high → low', '48% → 62% (+14 percentage points)',
                     '-32% → -10% (+22 percentage points)', 'Gap to 60% adoption: 0',
                     'No longer listed as open P1: CD-101', 'Open P1 now: none',
                     self.action, 'caller confirmed completion', f'Follow-up: {follow_up}',
                     'do not establish'):
            self.assertIn(text, report)
        self.assertNotIn('resolved', report)
        self.assertEqual(report, self.tracker.record(self.facts, follow_up, '2026-04-01'))

    def test_same_day_replacements_compare_only_to_latest_earlier_day(self):
        first = self.tracker.record(self.facts, self.action, '2026-03-01')
        self.assertEqual(first, self.tracker.record(self.facts, self.action, '2026-03-01'))
        self.tracker.record(self.facts, self.action, '2026-03-02')
        self.facts['metrics']['adoption_pct'] = 40
        self.facts['tickets'][0]['id'] = 'CD-103'
        replacement = self.facts['actions'][1]
        report = self.tracker.record(self.facts, replacement, '2026-03-02')
        self.assertIn('2026-03-01', report)
        self.assertIn('-8 percentage points', report)
        self.assertIn('Newly listed as open P1: CD-103', report)
        self.assertIn('completion not confirmed', report)
        next_day = self.tracker.record(self.facts, self.action, '2026-03-03')
        self.assertIn(f'Previous recommendation (2026-03-02): {replacement}', next_day)
        self.assertIn('40% → 40%', next_day)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM outcomes').fetchone()[0], 3)

    def test_reject_backdating_per_account(self):
        self.tracker.record(self.facts, self.action, '2026-03-03')
        with self.assertRaisesRegex(ValueError, 'older'):
            self.tracker.record(self.facts, self.action, '2026-03-02')
        other = review_account('Cedar Health')
        report = self.tracker.record(other, other['actions'][0], '2026-03-02')
        self.assertIn('Baseline', report)
        self.assertNotIn('CD-101', report)

    def test_invalid_inputs_leave_no_baseline(self):
        for day in ('20260301', '2026-02-29', '2026-03-01T12:00:00'):
            with self.assertRaises(ValueError):
                self.tracker.record(self.facts, self.action, day)
        with self.assertRaises(ValueError):
            self.tracker.record(self.facts, self.facts['notes'][0], '2026-03-01')
        with self.assertRaises(ValueError):
            self.tracker.record(self.facts, self.action, '2026-03-01', 'false')
        self.assertIn('Baseline', self.tracker.record(self.facts, self.action, '2026-03-02'))


class OutcomeIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_sequential_follow_up(self):
        from agent.workflow import advise
        with tempfile.TemporaryDirectory() as folder:
            tracking = dict(database=str(Path(folder)/'demo.sqlite'), as_of='2026-12-01', completed=False)
            baseline = await advise(review_account('Northwind Retail'), '', tracking=tracking)
            self.assertIn('Baseline', baseline['outcome'])
            tracking.update(as_of='2026-12-15', completed=True)
            later = await advise(review_account('Northwind Retail', follow_up=True), '', tracking=tracking)
            for text in (baseline['action'], 'high → medium', '+18 percentage points', '55%',
                         'caller confirmed completion', 'Schedule onboarding'):
                self.assertIn(text, later['outcome'])
