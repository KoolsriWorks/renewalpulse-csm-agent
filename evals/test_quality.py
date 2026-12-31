"""Regression cases for the strategist's deterministic evidence boundary."""
import unittest

from agent.health import list_managed_accounts, review_account
from agent.quality import QualityError, validate_plan


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.facts = review_account('Northwind Retail', discount=5)

    def test_offline_agendas(self):
        for name in list_managed_accounts():
            facts = review_account(name)
            agenda = ('Confirm the blocker, agree on a recovery owner and set a review date.'
                      if facts['risk'] == 'high' else
                      'Review adoption, confirm goals and agree on a next step.')
            with self.subTest(name=name):
                self.assertIsNone(validate_plan(facts, 0, agenda))

    def test_grounded_numbered_agenda(self):
        validate_plan(self.facts, 3, '1. Review Northwind Retail: usage fell 32%, adoption 48%.\n'
                      '2. Discuss P1 CD-101 and CD-102. 3. Confirm renewal in 42 days.')
        validate_plan(self.facts, 0, 'Review usage (-32%) and the 42-day renewal window.')

    def test_observed_agendas(self):
        validate_plan(self.facts, 1, 'Review P1 ticket CD-101 and P2 CD-102 recovery status. '
                      'Discuss the 32 percent drop and 48 percent adoption rate. '
                      'Align on procurement for the 42-day renewal deadline.')
        validate_plan(self.facts, 1, 'Review CD-101, 32% usage drop and 48% seat adoption. '
                      'Align on the 42-day renewal timeline.')

    def test_invalid_selection(self):
        for index in (-1, 4, True, 1.0, '0', None):
            with self.subTest(index=index), self.assertRaises(QualityError):
                validate_plan(self.facts, index, 'Review goals.')

    def test_unsupported_claims(self):
        for claim in ('Guaranteed fix', 'Support will resolve the sync issue', 'We’ll fix CD-101',
                      'Resolve within 24–48 hours', 'Deliver by Friday', 'Update tomorrow',
                      'Fix by 2027-01-10', 'ETA: Jan 5', 'Follow up at 4 pm',
                      'Offer the proposed 5% discount', 'Grant a service credit', 'Refund $500',
                      'Lock pricing for renewal', 'Promised resolution by next week',
                      'Review CD-101 and CD-999', 'Discuss INC-444', 'Ticket #999',
                      'Review adoption at 99%', 'Usage fell 20 percent', 'Growth of 48.5%',
                      'Compare with HARBOR  Logistics', 'Review Beacon Media’s tickets'):
            with self.subTest(claim=claim), self.assertRaises(QualityError) as error:
                validate_plan(self.facts, 0, 'private@example.org: ' + claim)
            self.assertNotIn('private', str(error.exception))
            self.assertNotIn(claim, str(error.exception))

    def test_follow_up_rechecks_current_snapshot(self):
        facts = review_account('Northwind Retail', follow_up=True)
        validate_plan(facts, 0, 'Review CD-102 and 55% adoption, 28 days until renewal.')
        for stale in ('CD-101', '48% adoption', 'renewal in 42 days'):
            with self.subTest(stale=stale), self.assertRaises(QualityError):
                validate_plan(facts, 0, 'Discuss ' + stale)
