"""Offline checks for account isolation, redaction and tracing."""

import asyncio
from contextlib import redirect_stderr
from datetime import datetime
import io
import json
import tempfile
import unittest

from agent.memory import Memory, operation, scrub


class MemoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.memory = Memory(":memory:")
        self.addCleanup(self.memory.close)

    async def test_review_summary_and_legacy_history(self):
        await self.memory.remember('A', '{"risk":"high","action":"Call support"}')
        await self.memory.remember('A', '{"risk":"low","action":')
        await self.memory.remember('A', '{"risk":[],"action":"invalid"}')
        self.assertEqual(await self.memory.review_summary('B', 'low'), '')
        summary = await self.memory.review_summary('A', 'medium')
        self.assertIn('high → medium (improved)', summary)
        self.assertIn('Call support', summary)
        await self.memory.remember_review('A', 'medium', 'Check adoption')
        self.assertIn('medium → high (worsened)', await self.memory.review_summary('A', 'high'))
        self.assertIn('medium → medium (unchanged)', await self.memory.review_summary('A', 'medium'))

    async def test_consecutive_reviews_only(self):
        await self.memory.remember('A', '{"risk":"high","action":"Call"}')
        await asyncio.gather(*(self.memory.remember_review('A', 'high', 'Call') for _ in range(4)))
        self.assertIn('5 consecutive reviews', await self.memory.review_summary('A', 'low'))
        await self.memory.remember_review('A', 'high', 'Email alice@example.com')
        await self.memory.remember_review('A', 'high', 'Call')
        rows = list(map(json.loads, (await self.memory.recall('A')).splitlines()))
        self.assertEqual([r['count'] for r in rows], [5, 1, 1])
        self.assertEqual(rows[1]['action'], 'Email [EMAIL_REDACTED]')
        for row in rows:
            self.assertIsNotNone(datetime.fromisoformat(row['last_seen']).utcoffset())

    async def test_review_survives_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Memory(f'{directory}/history.db')
            try:
                await db.remember_review('A', 'low', 'Follow up')
                first = json.loads(await db.recall('A'))['first_seen']
                db.close()
                await db.remember_review('A', 'low', 'Follow up')
                review = json.loads(await db.recall('A'))
                self.assertEqual(review['first_seen'], first)
                self.assertIsNotNone(datetime.fromisoformat(first).utcoffset())
                self.assertEqual(review['count'], 2)
            finally:
                db.close()

    async def test_bounded_complete_review_records(self):
        for i in range(12):
            await self.memory.remember_review('A', 'low', f'{i}:' + 'x' * 250)
        rows = list(map(json.loads, (await self.memory.recall('A')).splitlines()))
        self.assertEqual([r['action'] for r in rows], [f'{i}:' + 'x' * 250 for i in range(2, 12)])

    async def test_compaction(self):
        for i in range(12):
            await self.memory.remember("Northwind", f"{i}:" + "x" * 2000)
        turns = (await self.memory.recall("Northwind")).splitlines()
        self.assertEqual([int(t.split(":")[0]) for t in turns], list(range(2, 12)))
        self.assertEqual(list(map(len, turns)), [128] * 4 + [1024] * 6)
        self.assertEqual(await self.memory.recall("Harbor"), "")

    async def test_concurrent_consolidation(self):
        await asyncio.gather(*(self.memory.remember("A", str(i)) for i in range(8)))
        self.assertCountEqual((await self.memory.recall("A")).splitlines(), map(str, range(8)))

    async def test_redaction_before_persistence(self):
        text = "alice@northwind.example +1 (555) 123-4567; 4111 1111 1111 1111; acct_xyz"
        await self.memory.remember("A", text)
        expected = "[EMAIL_REDACTED] [PHONE_REDACTED]; [TOKEN_REDACTED]; [TOKEN_REDACTED]"
        self.assertEqual(await self.memory.recall("A"), expected)
        self.assertEqual(scrub(expected), expected)
        self.assertEqual(scrub('"human_approval_token": "abc123"'), '"[TOKEN_REDACTED]"')


class OperationTests(unittest.TestCase):
    def test_nested_spans_and_safe_error(self):
        output = io.StringIO()
        with redirect_stderr(output), operation("review") as outer:
            with self.assertRaises(ValueError), operation("lookup") as inner:
                raise ValueError("alice@northwind.example")
        self.assertEqual(inner.parent.span_id, outer.get_span_context().span_id)
        self.assertFalse(inner.events)
        self.assertIsNone(inner.status.description)
        self.assertNotIn("alice", output.getvalue())
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([e["event"] for e in events], ["intent", "intent", "outcome", "outcome"])
        self.assertEqual([e["status"] for e in events[2:]], ["error", "success"])
        self.assertEqual(len({e["trace_id"] for e in events}), 1)
        self.assertEqual(events[1]["span_id"], events[2]["span_id"])
