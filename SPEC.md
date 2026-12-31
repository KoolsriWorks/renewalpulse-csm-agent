# RenewalPulse: synthetic account review

A CSM needs a renewal queue, evidence for a check-in and an email draft without giving a model authority to contact anyone. The first release is a single-user CLI for fictional accounts only.

## Acceptance scenarios

- Given five accounts, when a user requests the portfolio, then include renewals within 90 days in due-date order.
- Given Northwind Retail, when reviewed, then return high risk with the usage, ticket, adoption and renewal evidence. Never let generated text replace the calculated facts.
- Given an unknown name or discount above ten percent, when reviewed, then stop before inference and show a recovery hint.
- Given a proposed email or escalation, when the user does not type the exact approval, then cancel. Even approved actions are simulations.
- Given sensitive-looking test strings, when memory is written, then redact supported patterns. Never record tool arguments in operational events.
- Given repeated reviews, when the process restarts, then reuse only the selected account’s bounded SQLite history. Consolidate in the background and drain writes before exit.

## Implementation boundaries

Typed validators and deterministic risk rules precede a sequential ADK coordinator. The analyst calls a scoped evidence tool, the planner selects a permitted action and proposes an internal agenda, and the writer selects safe template fields. A tool callback enforces read limits. External delivery, arbitrary prompts, multi-user access and real CRM connections are out of scope.

Offline regression tests cover the synthetic dataset, policy, memory, tracing, approvals and scripted workflow. Live model and deployment checks are separate. Vertex uses application credentials; optional Developer API access uses a runtime-injected secret. No credentials are included.

## Follow-up and evaluation

- A dated review compares the current synthetic snapshot to the last earlier one for that account. Confirmation of a prior action is separate from delivery approval. Report changes without claiming causation.
- Dynamic strategy selection depends on risk, support complexity and commercial sensitivity. Fixed routes support paired comparisons. The workflow checks agenda facts and commitment patterns before drafting.
- Each review emits one trace with nested operations and a content-free metrics record. The benchmark rotates three routing policies, records failed trials, and requires explicit opt-in for paid inference.
