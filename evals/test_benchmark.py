import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
import main


class BenchmarkTests(unittest.TestCase):
    def invoke(self, *args):
        out, log = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(log), patch('sys.argv',['main.py',*args]):
            code = main.main()
        events = [json.loads(line) for line in log.getvalue().splitlines() if line.startswith('{')]
        return code, out.getvalue(), events

    def test_trace_and_memory(self):
        with tempfile.TemporaryDirectory() as d:
            db = str(Path(d)/'test.db')
            self.invoke('--db', db)
            code, text, events = self.invoke('--db',db,'--follow-up')
            self.assertEqual(code, 0)
            self.assertIn('improved',text)
            self.assertEqual(len({e['trace_id'] for e in events}),1)
            self.assertTrue({'memory_save','review_account','validate_plan','adk.review'} <=
                            {e.get('operation') for e in events})

    def test_live_requires_explicit_opt_in(self):
        with self.assertRaises(SystemExit) as err:
            self.invoke('--benchmark','--mode','studio')
        self.assertEqual(err.exception.code,2)

    @patch.dict(os.environ, {'LITE_MODEL':'gemini-example-lite'}, clear=True)
    def test_benchmark_offline(self):
        with tempfile.TemporaryDirectory() as d, patch('agent.workflow.genai.Client') as sdk:
            report = Path(d)/'report.json'
            code, text, _ = self.invoke('--benchmark','--report',str(report))
            self.assertEqual(code,0,text)
            sdk.assert_not_called()
            data = json.loads(report.read_text())
            self.assertEqual(len(data['trials']),15)
            self.assertEqual({t['metrics']['route']['role'] for t in data['trials']},
                             {'LITE_MODEL','PLAN_MODEL','FAST_MODEL'})
            for s in data['summary']:
                self.assertEqual(s['successful'],5)
                self.assertEqual(s['calls'],20)
                self.assertIsNone(s['usd_per_success'])
            self.assertNotIn('agenda',report.read_text())
            self.assertNotEqual(self.invoke('--benchmark','--report',str(report))[0],0)

    def test_unsafe_agenda_stops_before_draft_and_tracking(self):
        from agent.workflow import ScriptedModel
        from google.adk.models import LlmResponse
        from google.genai import types
        original = ScriptedModel.generate_content_async

        async def bad_plan(model, llm_request, stream=False):
            if 'action_index' in model.reply:
                part = types.Part.from_text(text='{"action_index":0,"agenda":"Resolve within 24 hours"}')
                yield LlmResponse(content=types.Content(role='model', parts=[part]))
            else:
                async for response in original(model, llm_request, stream):
                    yield response

        with patch.object(ScriptedModel,'generate_content_async',bad_plan), tempfile.TemporaryDirectory() as d:
            code, output, events = self.invoke('--track-date','2026-12-01','--db',str(Path(d)/'test.db'))
        self.assertEqual(code,1)
        self.assertNotIn('Subject:',output)
        self.assertFalse({'track_outcome','memory_save'} & {e.get('operation') for e in events})
        stats = next(e for e in events if e.get('event')=='review_metrics')
        self.assertEqual(stats['agents'][2]['calls'],[])
