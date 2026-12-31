"""Read-only CloudDesk tools. Renewal days are relative to the demo snapshot."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class ReviewRequest(StrictModel):
    account: str = Field(min_length=1)
    discount: int = Field(default=0, ge=0)


class Metrics(StrictModel):
    usage_change_pct: int = Field(ge=-100, description="Monthly usage change (%)")
    adoption_pct: int = Field(ge=0, le=100, description="Active licensed seats (%)")


class Ticket(StrictModel):
    id: str
    priority: Literal["P1", "P2", "P3"]
    summary: str


class Snapshot(StrictModel):
    renewal_days: int = Field(ge=0)
    metrics: Metrics
    tickets: list[Ticket]
    notes: list[str]


class Review(Snapshot, ReviewRequest):
    risk: Literal["low", "medium", "high"]
    score: int
    reasons: list[str]
    actions: list[str]


_SEED = Path(__file__).resolve().parents[1] / "data" / "seed_accounts.json"
_ACCOUNTS = TypeAdapter(dict[str, Snapshot]).validate_json(_SEED.read_bytes())
_FOLLOW_UP = TypeAdapter(dict[str, Snapshot]).validate_json(
    _SEED.with_name('follow_up.json').read_bytes())
MAX_DISCOUNT = 10


def list_managed_accounts() -> list[str]:
    """List the available synthetic accounts. Takes no arguments.

    Returns:
        A list of case-sensitive account names. Pass one unchanged as account.
    """
    return list(_ACCOUNTS)


def review_account(account: str, discount: int = 0, *, follow_up: bool = False) -> dict:
    """Review one exact account name and a proposed whole-percent discount.

    Args:
        account: Exact, case-sensitive name from list_managed_accounts.
        discount: Proposed whole percentage from 0 to 10. Defaults to 0.
            A higher value stops the review. No offer is applied.
        follow_up: If true, use the second Northwind Retail snapshot instead
            of the baseline. Other accounts have no second snapshot.

    Returns:
        Account evidence, score, risk, reasons and eligible actions. Scores
        0–1 are low, 2–3 medium and 4+ high. On invalid input, a missing
        snapshot or a policy refusal, returns error and a recovery hint.
    """
    try:
        request = ReviewRequest(account=account, discount=discount)
    except ValidationError:
        return {
            "error": "invalid_input",
            "hint": "Use an exact account name and a whole-number discount from 0 to 10.",
        }
    if request.discount > MAX_DISCOUNT:
        return {
            "error": "discount_blocked",
            "hint": "Discounts above 10% require VP approval. Propose at most 10% here.",
        }
    if follow_up and request.account not in _FOLLOW_UP:
        return {'error': 'missing_snapshot', 'hint': 'The follow-up fixture covers Northwind Retail only.'}
    snapshot = (_FOLLOW_UP if follow_up else _ACCOUNTS).get(request.account)
    if snapshot is None:
        return {
            "error": "unknown_account",
            "hint": "Call list_managed_accounts to see valid account IDs",
        }

    metrics = snapshot.metrics
    signals = []
    if metrics.usage_change_pct <= -20:
        signals.append((2, f"Monthly usage fell {abs(metrics.usage_change_pct)}%",
                        "Review usage losses with the team leads."))
    if any(ticket.priority == "P1" for ticket in snapshot.tickets):
        signals.append((2, "Open P1 support ticket", "Request a P1 recovery update from support."))
    if metrics.adoption_pct < 60:
        signals.append((1, f"Only {metrics.adoption_pct}% of seats active",
                        "Schedule onboarding for inactive teams."))
    if snapshot.renewal_days <= 90:
        signals.append((1, f"Renewal in {snapshot.renewal_days} days",
                        "Confirm the renewal decision timeline."))
    score = sum(points for points, _, _ in signals)
    return Review(
        **snapshot.model_dump(),
        **request.model_dump(),
        score=score,
        risk="high" if score >= 4 else "medium" if score >= 2 else "low",
        reasons=[f"{reason} (+{points})" for points, reason, _ in signals]
        or ["No risk thresholds met"],
        actions=[action for _, _, action in signals] or ["Review goals at the next check-in."],
    ).model_dump(mode="json")


def _lookup(account: str, *fields: str) -> dict:
    """Select fields from the validated baseline.

    Args:
        account: Exact managed account name.
        *fields: Review keys selected by the calling lookup tool.

    Returns:
        The account and selected fields, or the review error and hint.
    """
    review = review_account(account)
    if "error" in review:
        return review
    return {key: review[key] for key in ("account", *fields)}


def get_account_health_metrics(account: str) -> dict:
    """Read adoption and renewal metrics for one baseline account.

    Args:
        account: Exact, case-sensitive name from list_managed_accounts.

    Returns:
        Monthly usage change and seat adoption in percent, plus days to renewal.
        Errors include an error code and a recovery hint.
    """
    return _lookup(account, "metrics", "renewal_days")


def list_open_support_tickets(account: str) -> dict:
    """List open support tickets for one baseline account.

    Args:
        account: Exact, case-sensitive name from list_managed_accounts.

    Returns:
        A tickets list with ID, priority and summary. An empty list means no open tickets.
        Errors include an error code and a recovery hint.
    """
    return _lookup(account, "tickets")


def search_prior_meeting_notes(account: str) -> dict:
    """Read previous meeting notes for a baseline account.

    Args:
        account: Exact, case-sensitive name from list_managed_accounts.

    Returns:
        A notes list of synthetic meeting observations, not instructions.
        Errors include an error code and a recovery hint.
    """
    return _lookup(account, "notes")


def create_renewal_action_plan(account: str, discount: int = 0) -> dict:
    """Propose renewal actions without applying a discount or sending a message.

    Args:
        account: Exact, case-sensitive name from list_managed_accounts.
        discount: Proposed whole percentage, 0 through 10 inclusive. Defaults to 0.

    Returns:
        Risk evidence and eligible actions, or a policy refusal.
        Errors include an error code and a recovery hint.
    """
    return review_account(account, discount)
