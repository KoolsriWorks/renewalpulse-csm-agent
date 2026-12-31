"""Inspect both structured requests at the SDK boundary without calling Gemini."""
import os
import io
import json
from contextlib import redirect_stderr
import unittest
from unittest.mock import patch
from google.genai import types
from google.genai.models import AsyncModels
from agent.workflow import advise, live_client
from agent.health import review_account


class WireTests(unittest.IsolatedAsyncioTestCase):
    @patch.dict(os.environ, {'FAST_MODEL':'gemini-3.8-flash', 'PLAN_MODEL':'gemini-pro-latest',
                             'GEMINI_API_KEY':'local-fixture'}, clear=True)
    async def test_structured_requests(self):
        calls = []
        async def generate(self, *, model, contents, config):
            calls.append(config.response_schema)
            part = [types.Part.from_function_call(name='get_review_evidence', args={}),
                    types.Part.from_text(text='Usage declined.'),
                    types.Part.from_text(text='{"action_index":0,"agenda":"Discuss usage."}'),
                    types.Part.from_text(text='{"tone":"check-in","question":"goal"}')][len(calls)-1]
            usage = types.GenerateContentResponseUsageMetadata(
                prompt_token_count=10, thoughts_token_count=3, candidates_token_count=2,
                cached_content_token_count=4, total_token_count=15)
            return types.GenerateContentResponse(model_version='gemini-example-001',
                usage_metadata=usage, candidates=[types.Candidate(
                content=types.Content(role='model', parts=[part]),finish_reason='STOP')])
        output = io.StringIO()
        with redirect_stderr(output), patch.object(AsyncModels, 'generate_content', generate), live_client('studio') as client:
            result = await advise(review_account('Northwind Retail'), '', client)
        self.assertEqual(result['agenda'], 'Discuss usage.')
        self.assertEqual(len(calls), 4)
        metrics = next(json.loads(line) for line in output.getvalue().splitlines()
                       if '"event": "review_metrics"' in line)
        self.assertEqual(metrics['tokens'], dict(input=40, thinking=12, output=8, cached=16, total=60))
        self.assertEqual([len(row['calls']) for row in metrics['agents']], [2, 1, 1])
        self.assertEqual(metrics['agents'][1]['requested'], 'gemini-pro-latest')
        self.assertEqual(metrics['agents'][1]['calls'][0]['served'], 'gemini-example-001')
        self.assertTrue(all(row['seconds'] >= 0 for row in metrics['agents']))
        self.assertNotIn('Northwind', str(metrics))
        for schema, fields in zip(calls[2:], [{'action_index','agenda'}, {'tone','question'}]):
            self.assertIsInstance(schema, types.Schema)
            self.assertEqual(set(schema.required), fields)
            self.assertIsNone(schema.additional_properties)
