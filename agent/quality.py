"""Deterministic checks on the strategist's internal agenda, not a semantic verifier."""
import re
import unicodedata

from .health import list_managed_accounts


class QualityError(ValueError):
    """A rejected plan. Reasons must never contain model or customer text."""


_COMMITMENT = re.compile(
    r"\b(?:guarantee[ds]?|promis(?:e[ds]?|ing)|commit(?:s|ted)? to|assure[ds]?)\b|"
    r"(?:\bwill|\bshall|'ll|\bgoing to)\b.{0,45}\b(?:fix(?:ed)?|resolv(?:e|ed)|"
    r"deliver(?:ed)?|ship(?:ped)?|patch(?:ed)?|repair(?:ed)?|deploy(?:ed)?|close[ds]?)\b|"
    r"\b(?:fix|resolution|patch) (?:is )?(?:confirmed|scheduled|approved|assured)\b"
)
_COMMERCIAL = re.compile(
    r'[$€£₹]|\b(?:discounts?|refunds?|credits?|rebates?|concessions?|free of charge|'
    r'no (?:extra )?cost|free (?:months?|extensions?|seats?|upgrades?)|waiv\w*|'
    r'price (?:lock|freeze|cut|reduction)|locked pricing|(?:lock|freeze|reduce|lower) (?:the )?'
    r'(?:price|pricing|rate)s?|usd|dollars?)\b|%\s*off\b'
)
_MONTH = (r'(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|'
          r'aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)')
_DEADLINE = re.compile(
    r'\b(?:today|tomorrow|tonight|eod|cob|eow|next (?:week|month|quarter)|'
    r'mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|'
    r'(?:within|in|by) (?:a|an|one|two|three|a few) (?:business )?(?:hours?|days?|weeks?))\b|'
    r'\d[ -]*(?:business )?(?:minutes?|mins?|hours?|hrs?|h|days?|d|weeks?|months?|am|pm)\b|'
    r'\b\d{1,4}[:/]\d{1,2}\b|\b\d{4}-\d{1,2}-\d{1,2}\b|'
    rf'\b{_MONTH}\.? +\d|\d(?:st|nd|rd|th)? {_MONTH}\b'
)
_TICKET = re.compile(r'\b[a-z]{2,10}-\d+\b|\bcd ?\d+\b|(?:\b(?:ticket|case|issue) *|#)\d+\b')
_PERCENT = re.compile(r'([+-]?\d+(?:\.\d+)?)\s*(?:%|percent\b|pct\b)')


def validate_plan(facts: dict, index: int, agenda: str) -> None:
    """Check the selected action and explicit claims against this review only."""
    if type(index) is not int or not 0 <= index < len(facts['actions']):
        raise QualityError('Invalid action index')
    if not isinstance(agenda, str) or not agenda.strip() or len(agenda) > 400:
        raise QualityError('Invalid agenda')
    text = ' '.join(unicodedata.normalize('NFKC', agenda).casefold().split())
    text = re.sub('[‐‑–—−]', '-', text).replace('’', "'")
    if _COMMITMENT.search(text) or _COMMERCIAL.search(text):
        raise QualityError('Unsupported commitment')

    # The snapshot supports a renewal countdown, never a delivery deadline.
    days = facts['renewal_days']
    remaining = re.sub(rf'\b(?:renewal (?:is )?in {days} days?|{days} days? (?:until|to) renewal|'
                       rf'{days}-day renewal (?:window|timeline|deadline))\b', '', text)
    if _DEADLINE.search(remaining):
        raise QualityError('Unsupported timeline')

    for name in list_managed_accounts():
        if name != facts['account'] and re.search(rf'\b{re.escape(name.casefold())}\b', text):
            raise QualityError('Other account referenced')
    tickets = {ticket['id'].casefold() for ticket in facts['tickets']}
    if any(ticket not in tickets for ticket in _TICKET.findall(text)):
        raise QualityError('Unsupported ticket')

    metrics = facts['metrics']
    usage = metrics['usage_change_pct']
    # A decline may be written as either "-32%" or "fell 32%".
    allowed = {usage, abs(usage), metrics['adoption_pct']}
    if any(float(value) not in allowed for value in _PERCENT.findall(text)):
        raise QualityError('Unsupported percentage')
