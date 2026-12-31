"""Dated, account-scoped comparisons of validated CloudDesk reviews."""

from contextlib import closing
from datetime import date
import json
import sqlite3

from .health import Review


class OutcomeTracker:
    """Store one recommendation and its baseline measurements per account/day."""

    def __init__(self, path: str):
        self._path = path

    def record(self, facts: dict, action: str, as_of: str, completed: bool = False) -> str:
        """Compare to the previous review day; completed refers to that day's action."""
        review = Review.model_validate(facts)
        if action not in review.actions:
            raise ValueError('Choose a recommended action from the review.')
        if not isinstance(completed, bool):
            raise ValueError('Completion must be a boolean.')
        if not isinstance(as_of, str) or date.fromisoformat(as_of).isoformat() != as_of:
            raise ValueError('Use YYYY-MM-DD for the review date.')

        adoption = review.metrics.adoption_pct
        usage = review.metrics.usage_change_pct
        p1 = {ticket.id for ticket in review.tickets if ticket.priority == 'P1'}
        with closing(sqlite3.connect(self._path)) as db, db:
            db.row_factory = sqlite3.Row
            # Serialize the date check and write even across separate CLI processes.
            db.execute('BEGIN IMMEDIATE')
            db.execute('''CREATE TABLE IF NOT EXISTS outcomes (
                account TEXT, as_of TEXT, risk TEXT, action TEXT,
                adoption_pct INTEGER, usage_change_pct INTEGER, p1_ids TEXT,
                previous_completed INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (account, as_of))''')
            previous = db.execute('''SELECT * FROM outcomes
                WHERE account = ? AND as_of != ? ORDER BY as_of DESC LIMIT 1''',
                (review.account, as_of)).fetchone()
            if previous and previous['as_of'] > as_of:
                raise ValueError(f"Review date is older than the latest snapshot ({previous['as_of']}).")
            if completed and previous is None:
                raise ValueError('Record a baseline before confirming a previous action.')
            existing = db.execute('SELECT previous_completed FROM outcomes WHERE account=? AND as_of=?',
                                  (review.account, as_of)).fetchone()
            completed = completed or bool(existing and existing[0])
            db.execute('''INSERT OR REPLACE INTO outcomes
                (account, as_of, risk, action, adoption_pct, usage_change_pct, p1_ids, previous_completed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                (review.account, as_of, review.risk, action, adoption, usage, json.dumps(sorted(p1)), completed))

        lines = [f'{review.account} as of {as_of}']
        if previous is None:
            lines.append(f'Baseline: risk {review.risk}, adoption {adoption}%, '
                         f'monthly usage change {usage:+d}%. No previous recommendation.')
        else:
            status = 'caller confirmed completion' if completed else 'completion not confirmed'
            lines.extend([
                f"Previous recommendation ({previous['as_of']}): {previous['action']} ({status})",
                f"Risk: {previous['risk']} → {review.risk}.",
                f"Adoption: {previous['adoption_pct']}% → {adoption}% "
                f"({adoption - previous['adoption_pct']:+d} percentage points).",
                f"Monthly usage change: {previous['usage_change_pct']:+d}% → {usage:+d}% "
                f"({usage - previous['usage_change_pct']:+d} percentage points).",
                'These observations do not establish what caused the changes.',
            ])
            prior_p1 = set(json.loads(previous['p1_ids']))
            if prior_p1 - p1:
                lines.append('No longer listed as open P1: ' + ', '.join(sorted(prior_p1 - p1)))
            if p1 - prior_p1:
                lines.append('Newly listed as open P1: ' + ', '.join(sorted(p1 - prior_p1)))
        lines.append('Open P1 now: ' + (', '.join(sorted(p1)) or 'none'))
        lines.append(f'Gap to 60% adoption: {max(0, 60 - adoption)} percentage points.')
        lines.append(f'Follow-up: {action}')
        return '\n'.join(lines)
