"""Model failure diagnostics must not include request or response bodies."""
import unittest
from unittest.mock import patch

from google.adk.models import Gemini
from google.genai.errors import ClientError

from agent import workflow


class DiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_model_error_is_scoped_and_redacted(self):
        async def rejected(*args, **kwargs):
            raise ClientError(429, {'error': {'status': 'RESOURCE_EXHAUSTED',
                                              'message': 'private request contents'}})
            yield

        with patch.object(Gemini, 'generate_content_async', rejected):
            self.assertTrue(hasattr(workflow, 'ReviewGemini'))
            model = workflow.ReviewGemini(model='gemini-pro-latest', stage='strategist')
            with self.assertRaises(workflow.SetupError) as error:
                await anext(model.generate_content_async(None))
            text = str(error.exception)
            for item in ('strategist', 'gemini-pro-latest', '429', 'RESOURCE_EXHAUSTED'):
                self.assertIn(item, text)
            self.assertNotIn('private', text)


class TerminalTests(unittest.TestCase):
    def test_error_after_evidence_lookup(self):
        import io
        import os
        from contextlib import redirect_stderr, redirect_stdout
        from google.genai import types
        from google.adk.models import LlmResponse
        import main

        async def simulate(model, llm_request, stream=False):
            if model.stage == 'strategist':
                raise ClientError(400, {'error': {'status': 'INVALID_ARGUMENT',
                    'message': 'response_schema private body'}})
            if any(p.function_response for c in llm_request.contents for p in c.parts or []):
                part = types.Part.from_text(text='Usage fell.')
            else:
                part = types.Part.from_function_call(name='get_review_evidence', args={})
            yield LlmResponse(content=types.Content(role='model', parts=[part]))

        output = io.StringIO()
        with (patch.dict(os.environ, {'FAST_MODEL':'gemini-flash-latest',
                    'PLAN_MODEL':'gemini-pro-latest','GEMINI_API_KEY':'fake-local-only'}, clear=True),
              patch('sys.argv', ['main.py', '--mode','studio','--db',':memory:']),
              patch.object(Gemini, 'generate_content_async', simulate),
              redirect_stderr(output), redirect_stdout(output)):
            self.assertEqual(main.main(), 1)
        text = output.getvalue()
        self.assertIn('get_review_evidence', text)
        self.assertIn('strategist (gemini-pro-latest), HTTP 400 INVALID_ARGUMENT', text)
        self.assertIn('response_schema', text)
        import json
        report = next(json.loads(line) for line in text.splitlines() if '"event": "review_metrics"' in line)
        self.assertEqual(report['status'], 'error')
        self.assertIsNone(report['tokens']['total'])
        self.assertEqual(report['agents'][1]['status'], 'interrupted')
        self.assertEqual(report['agents'][2]['status'], 'pending')
        self.assertNotIn('private body', text)
        self.assertNotIn('fake-local-only', text)
