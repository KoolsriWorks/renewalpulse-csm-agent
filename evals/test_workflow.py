"""Exercise the real ADK runner without cloud credentials or inference."""
import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from agent.health import list_managed_accounts, review_account
from agent.workflow import advise, live_client, SetupError, Message
from main import approve_preview


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_pipeline(self):
        for name in list_managed_accounts():
            with self.subTest(name=name), patch('agent.workflow.genai.Client') as sdk:
                facts = review_account(name)
                facts['notes'].append('alex@example.org')
                logs = io.StringIO()
                with redirect_stderr(logs):
                    result = await advise(facts, 'Previous review', live_client('offline'))
                sdk.assert_not_called()
                self.assertIn('get_review_evidence', logs.getvalue())
                self.assertIn(result['action'], facts['actions'])
                self.assertIn(name, result['draft'])
                self.assertNotIn('alex', result['draft'] + logs.getvalue())
                self.assertNotIn('risk', result['draft'])

    def test_confirmation(self):
        for reply in ('', 'yes', 'APPROVE', 'approve'):
            out = io.StringIO()
            def read(prompt):
                self.assertEqual(out.getvalue(), 'exact preview\n')
                return reply
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                result = approve_preview('exact preview', read)
            self.assertEqual(result == 'cancelled', reply != 'APPROVE')

    def test_model_cannot_authorize(self):
        with self.assertRaises(ValueError):
            Message(tone='check-in', question='goal', approved=True)

    @patch.dict(os.environ, {'FAST_MODEL':'quick', 'PLAN_MODEL':'planner'}, clear=True)
    @patch('agent.workflow.genai.Client')
    def test_provider_selection(self, sdk):
        for mode in ('studio', 'vertex'):
            with self.assertRaises(SetupError):
                live_client(mode)
        sdk.assert_not_called()
        os.environ['GEMINI_API_KEY'] = 'not-a-real-key'
        live_client('studio')
        sdk.assert_called_once_with(vertexai=False, api_key='not-a-real-key')
        with self.assertRaises(SetupError):
            live_client('vertex')
        del os.environ['GEMINI_API_KEY']
        os.environ.update(GOOGLE_CLOUD_PROJECT='example', GOOGLE_CLOUD_LOCATION='global')
        live_client('vertex')
        sdk.assert_called_with(vertexai=True, project='example', location='global')
