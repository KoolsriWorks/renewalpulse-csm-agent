"""Local, bounded account history and content-free operation traces."""

import asyncio
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import re
import sqlite3
import sys
from threading import Lock

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import StatusCode

_TRACER = TracerProvider().get_tracer("renewalpulse")
_EMAIL = re.compile(r"[\w.+%'-]{1,128}@[\w.-]+")
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,}(?!\d)")
_TOKEN = re.compile(
    r"\b(?!token_redacted\])(?:[\w-]*token|card|acct|account)(?:[ _-]?(?:number|id|no\.?))?"
    r"[\"']?\s*(?:[:=#_-]\s*|(?<=token)\s+|\s+(?=\d))[\"']?[\w./+=-]+"
    r"|\b(?:bearer\s+|tok[_-]|sk[_-]|acc[_-])[\w./+=-]+", re.I,
)
_PHONE = re.compile(r"(?<!\d)(?:\+|\()?\d(?:[ ().-]*\d){6,}(?!\d)")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def scrub(text: str) -> str:
    """Mask synthetic email, card/account token and phone formats before storage."""
    text = _EMAIL.sub("[EMAIL_REDACTED]", text)
    text = _CARD.sub("[TOKEN_REDACTED]", text)
    text = _TOKEN.sub("[TOKEN_REDACTED]", text)
    return _PHONE.sub(
        lambda m: m[0] if _DATE.fullmatch(m[0]) else "[PHONE_REDACTED]", text
    )


@contextmanager
def operation(name: str):
    """Trace a static operation identifier, never arguments or exception text."""
    if not re.fullmatch(r"[a-zA-Z_][\w.-]{0,79}", name) or scrub(name) != name:
        name = "unknown"
    with _TRACER.start_as_current_span(
        name, record_exception=False, set_status_on_exception=False
    ) as span:
        context = span.get_span_context()
        fields = {
            "operation": name,
            "trace_id": f"{context.trace_id:032x}",
            "span_id": f"{context.span_id:016x}",
        }
        print(json.dumps(dict(fields, event="intent")), file=sys.stderr)
        status = "error"
        try:
            yield span
            outcome = (span.attributes or {}).get("outcome", "success")
            if outcome in ("success", "blocked", "awaiting_human_approval"):
                status = outcome
        finally:
            span.set_status(StatusCode.ERROR if status == "error" else StatusCode.OK)
            print(json.dumps(dict(fields, event="outcome", status=status)), file=sys.stderr)


_RISKS = ('low', 'medium', 'high')


def _review(turn: str) -> dict | None:
    """Read both structured reviews and legacy risk/action JSON notes."""
    try:
        data = json.loads(turn)
    except ValueError:
        return None  # Older notes may have been truncated during compaction.
    if not isinstance(data, dict) or data.get('risk') not in _RISKS:
        return None
    action = data.get('action')
    count = data.get('count', 1)
    if not isinstance(action, str) or not action.strip() or type(count) is not int or count < 1:
        return None
    return data


class Memory:
    """Keep ten turns per account, shortening older free text but not JSON reviews."""

    def __init__(self, path: str):
        self._path = path
        self._lock = Lock()
        self._db = None

    async def remember(self, account: str, text: str) -> None:
        """Consolidate a completed turn off the event loop."""
        await asyncio.to_thread(self._history, account, text)

    async def recall(self, account: str) -> str:
        """Return the bounded, chronological history or an empty string."""
        return '\n'.join(await asyncio.to_thread(self._history, account, None))

    async def remember_review(self, account: str, risk: str, action: str) -> None:
        """Store a recommendation or refresh the latest identical one atomically."""
        if risk not in _RISKS or not action.strip():
            raise ValueError('Expected low, medium or high risk and a nonempty action')
        review = {'risk': risk, 'action': scrub(action.strip())[:512]}
        await asyncio.to_thread(self._history, account, review)

    async def review_summary(self, account: str, risk: str) -> str:
        """Compare the current risk with the last valid recommendation, if any."""
        turns = await asyncio.to_thread(self._history, account, None)
        for turn in reversed(turns):
            previous = _review(turn)
            if previous is None:
                continue
            old = previous['risk']
            delta = _RISKS.index(risk) - _RISKS.index(old)
            trend = 'improved' if delta < 0 else 'worsened' if delta > 0 else 'unchanged'
            count = previous.get('count', 1)
            repeated = f' ({count} consecutive reviews)' if count > 1 else ''
            return (f'Risk: {old} → {risk} ({trend}). '
                    f"Previous recommendation{repeated}: {scrub(previous['action'])}")
        return ''

    def _history(self, account: str, text: str | dict | None) -> list[str]:
        key = hashlib.sha256(account.encode()).hexdigest()
        with self._lock:
            if self._db is None:
                self._db = sqlite3.connect(self._path, check_same_thread=False)
                self._db.execute("CREATE TABLE IF NOT EXISTS history (id TEXT PRIMARY KEY, turns TEXT)")
            with self._db as db:
                if text is not None:
                    # Serialize read-modify-write across separate CLI processes too.
                    db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT turns FROM history WHERE id = ?", (key,)).fetchone()
                turns = json.loads(row[0]) if row else []
                if text is not None:
                    if isinstance(text, dict):
                        previous = _review(turns[-1]) if turns else None
                        now = datetime.now(timezone.utc).isoformat()
                        entry = dict(text, first_seen=now, last_seen=now, count=1)
                        if previous and all(previous[k] == v for k, v in text.items()):
                            turns.pop()
                            entry['count'] += previous.get('count', 1)
                            # Legacy notes have no recorded start time.
                            entry['first_seen'] = previous.get('first_seen')
                        turns.append(json.dumps(entry))
                    else:
                        turns.append(scrub(text)[:1024])
                    older = [turn if _review(turn) else turn[:128] for turn in turns[-10:-6]]
                    turns = older + turns[-6:]
                    db.execute("INSERT OR REPLACE INTO history VALUES (?, ?)", (key, json.dumps(turns)))
                return turns

    def close(self) -> None:
        """Close the connection after draining pending writes."""
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None
