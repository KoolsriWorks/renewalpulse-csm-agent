"""Request-local ADK callback metrics. Never retain requests or responses."""
from dataclasses import dataclass, field
import json
import re
import sys
from time import perf_counter


COUNTERS = {
    'input': 'prompt_token_count', 'thinking': 'thoughts_token_count',
    'output': 'candidates_token_count', 'cached': 'cached_content_token_count',
    'total': 'total_token_count',
}


def safe_model(name):
    if name and re.fullmatch(r'(?:models/)?gemini-[a-z0-9.-]{1,64}', name):
        return name
    return 'offline' if name == 'offline' else 'unknown'


def aggregate(calls):
    """Missing measurements stay unknown. Never add cached tokens to totals."""
    result = {}
    for key in COUNTERS:
        values = [call.get(key) for call in calls]
        result[key] = None if None in values else sum(values)
    return result


@dataclass
class Stage:
    name: str
    requested: str
    calls: list = field(default_factory=list)
    status: str = 'pending'
    started: float = 0
    elapsed: float = 0
    call_started: float = 0

    def begin(self, callback_context):
        self.started = perf_counter()
        self.status = 'running'

    def before(self, callback_context, llm_request):
        self.call_started = perf_counter()
        self.calls.append({'served': 'unknown', 'status': 'pending'})

    def after(self, callback_context, llm_response):
        call = self.calls[-1]
        call['seconds'] = round(perf_counter() - self.call_started, 6)
        call['served'] = safe_model(llm_response.model_version)
        call['status'] = 'error' if llm_response.error_code else 'ok'
        if (llm_response.custom_metadata or {}).get('template_fallback'):
            call['status'] = 'fallback_503'
        usage = llm_response.usage_metadata
        for key, attr in COUNTERS.items():
            call[key] = 0 if self.requested == 'offline' else getattr(usage, attr, None)

    def end(self, callback_context):
        self.elapsed = perf_counter() - self.started
        self.status = 'fallback_503' if any(c['status'] == 'fallback_503' for c in self.calls) else 'ok'

    def finish(self):
        if self.status == 'running':
            self.elapsed = perf_counter() - self.started
            self.status = 'interrupted'
            if self.calls and self.calls[-1]['status'] == 'pending':
                self.calls[-1].update(status='interrupted', seconds=round(perf_counter()-self.call_started, 6))
        return {'agent': self.name, 'requested': self.requested, 'status': self.status,
                'seconds': round(self.elapsed, 6) if self.status != 'pending' else None,
                'calls': self.calls, 'tokens': aggregate(self.calls) if self.status != 'pending' else None}


class ReviewMetrics:
    def __init__(self):
        self.stages = []

    @property
    def degraded(self):
        return any(stage.status == 'fallback_503' for stage in self.stages)

    def attach(self, agent):
        model = getattr(agent, 'model', None)
        stage = Stage(agent.name, safe_model(model.model) if model else 'rules')
        self.stages.append(stage)
        existing = agent.before_agent_callback
        agent.before_agent_callback = [existing, stage.begin] if existing else stage.begin
        agent.after_agent_callback = stage.end
        if model:
            agent.before_model_callback = stage.before
            agent.after_model_callback = stage.after

    def report(self, span, elapsed, success, route, capture=None):
        rows = [s.finish() for s in self.stages]
        calls = [c for row in rows for c in row['calls']]
        totals = aggregate(calls)
        payload = dict(event='review_metrics', route=route, trace_id=f'{span.get_span_context().trace_id:032x}',
                       status=('degraded' if self.degraded else 'ok') if success else 'error', seconds=round(elapsed, 6),
                       agents=rows, tokens=totals, calls=len(calls))
        print(json.dumps(payload), file=sys.stderr)
        if capture is not None:
            capture.update(payload)
            return
        print(f"\nPlanner routing: {route['policy']} | {route['role']} | {route['reason']}")
        print('\nAgent timing and token usage (— = not reported)')
        print(f'{"Agent":20} {"Seconds":>8} Calls  Input Think Output Cached Total  Model (requested → served)')

        def line(label, seconds, items, tokens, model):
            duration = '—' if seconds is None else f'{seconds:.3f}'
            counts = ' '.join(f'{v if v is not None else "—":>5}' for v in tokens.values())
            print(f'{label:20} {duration:>8} {len(items):5}  {counts}  {model}')

        for row in rows:
            if row['status'] == 'pending':
                print(f"{row['agent']:20}  not run")
                continue
            label = row['requested']
            if label not in ('offline', 'rules'):
                label += ' → ' + ', '.join(sorted({c['served'] for c in row['calls']}))
            if row['status'] != 'ok':
                label += f" ({row['status']})"
            line(row['agent'], row['seconds'], row['calls'], row['tokens'], label)
        line('ADK workflow', elapsed, calls, totals, payload['status'])
