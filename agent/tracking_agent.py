"""Final ADK stage: compare measured outcomes without another inference."""
import asyncio
from google.adk.agents import BaseAgent
from google.adk.events import Event, EventActions
from .memory import operation
from .outcomes import OutcomeTracker


class OutcomeAgent(BaseAgent):
    database: str
    as_of: str
    completed: bool

    async def _run_async_impl(self, ctx):
        state = ctx.session.state
        with operation('track_outcome'):
            index = state['plan']['action_index']
            if not state.get('evidence_read') or not 0 <= index < len(state['options']):
                raise ValueError('Invalid or ungrounded plan')
            report = await asyncio.to_thread(
                OutcomeTracker(self.database).record, state['facts'], state['options'][index],
                self.as_of, self.completed)
        yield Event(author=self.name, invocation_id=ctx.invocation_id,
                    actions=EventActions(state_delta={'outcome_report': report}))
