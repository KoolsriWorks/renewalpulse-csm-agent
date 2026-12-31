# RenewalPulse

Which subscriptions renew soon, and what should a customer success manager ask next? Explore five fictional CloudDesk accounts. This single-user teaching demo never sends emails, opens tickets or changes contracts. Use synthetic inputs only.

## Run locally

Use Python 3.13. The snapshot pins package versions, not hashes. Install from a trusted index. No model credentials are required for offline mode.

```sh
uv venv --python 3.13
source .venv/bin/activate
uv pip install -r requirements.lock
python main.py --portfolio
python main.py --account 'Northwind Retail'
python main.py --account 'Cedar Health' --simulate email
python main.py --discount 25  # expected refusal, exit 2
python -m unittest discover -s evals
```

The portfolio is a local 90-day filter. Northwind scores 6: +2 usage down at least 20%, +2 open P1, +1 adoption below 60%, +1 renewal within 90 days. High starts at 4, medium at 2. This is a transparent prioritization rule, not a probability of churn. Proposed discounts above 10% stop before inference. No discount is ever applied.

## What runs

1. Python validates an exact account name and proposed discount. A sequential ADK coordinator runs an analyst, strategist and communications specialist. The analyst gets a read-only evidence tool bound to one account. Repeat calls are denied. No tool can send a message.
2. The strategist selects a permitted next step and suggests an internal agenda. Review generated text for accuracy. The communications specialist chooses from safe message options. Python renders a draft without internal notes. Only the terminal operator can type `APPROVE` after the preview for `--simulate email` or `--simulate escalation`. Even then delivery is simulated.
3. Offline uses scripted ADK model replies, not live AI. Live modes can incur charges and transmit synthetic evidence and prior summaries. The workflow has a six-call budget and 120-second timeout. There is no automatic fallback between providers.
4. SQLite keeps up to ten entries per account. Consecutive identical risk and action pairs share a count and UTC timestamps. Structured summaries stay complete; older free text is shortened. The CLI compares the latest risk with the current risk. Writes run on a worker thread and drain before exit. Use `--db :memory:` for an ephemeral run. ADK sessions are per run, not persisted raw transcripts. This is not multi-user authorization.
5. Inspect intent/outcome JSON on stderr, joined by OpenTelemetry trace IDs. SDK warnings may appear alongside them. No external trace exporter is configured. Pattern redaction covers demo formats only. Never ingest real personal information.

## Optional model access

Choose one authorized provider. Set `FAST_MODEL` and `PLAN_MODEL` to supported Gemini IDs for analysis/drafting and planning respectively. Use distinct model tiers when available. Do not put keys in code, arguments, version control or logs.

* `python main.py --mode studio`: supply `GEMINI_API_KEY` through a secure environment injector, such as a secret manager. Leave `GOOGLE_API_KEY` unset. No dotenv files are loaded.
* `python main.py --mode vertex`: use approved Application Default Credentials with prediction permission and set `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_LOCATION`. Unset both API key variables. Never use an administrator account as the runtime identity.

## Infrastructure as Code: optional Cloud Run Job

[Terraform configuration](terraform/main.tf) · [Inputs](terraform/variables.tf) · [Outputs](terraform/outputs.tf) · [Provider lock](terraform/.terraform.lock.hcl) · [Validation workflow](.github/workflows/ci.yml)

```mermaid
flowchart LR
  Image[Container image] --> Job[Cloud Run Job]
  SA[Dedicated service account] -->|runtime identity| Job
  Role[Project prediction role] -->|IAM binding| SA
  Job -->|ADC| Model[Vertex AI]
```

Terraform defines a `google_cloud_run_v2_job` for one synthetic Northwind review. It attaches a dedicated `google_service_account`. A `google_project_iam_custom_role` grants only `aiplatform.endpoints.predict` through a `google_project_iam_member` binding. The job uses Application Default Credentials, not a stored API key. It has no public endpoint, no scheduled trigger and no automatic job retries. Its SQLite history is ephemeral.

Supply an existing `project_id` with enabled APIs, an accessible container `image` (prefer a digest), and available `fast_model` and `plan_model` IDs. Check the job `region` and model `location` separately. Outputs expose `job_name` and `runtime_service_account`.

Run the same checks as CI from the repository root with Terraform 1.9.8:

```sh
terraform -chdir=terraform fmt -check -diff
terraform -chdir=terraform init -backend=false -input=false -lockfile=readonly
terraform -chdir=terraform validate
```

Initialization downloads the locked provider. These checks do not deploy resources, run the job, or verify cloud permissions, image access or model availability. Review IAM, logging and costs before any separate deployment.

## Agent timing and usage

Each single-account run prints a table and emits a `review_metrics` JSON event on stderr for the ADK trace. Seconds measure wall time inside each specialist, including tool time. Individual calls record their own elapsed seconds and the model version returned by the SDK if available. Counts are logical ADK requests, not transport retries. The ADK workflow includes orchestration overhead but excludes Python startup, initial checks and human approval. Compare with shell `time` for the whole command.

Scripted calls consume zero tokens. A dash (JSON null) means at least one call omitted that metric. Use the provider total, not a sum of columns: cached input is a subset. No prompts, account names or generated text go into the metrics event.

## Track a synthetic outcome

Use a fresh file-backed database for each experiment. These two snapshots are 14 days apart. Run them in order:

```sh
python main.py --db outcomes-demo.sqlite --track-date 2026-12-01
python main.py --db outcomes-demo.sqlite --track-date 2026-12-15 --follow-up
```

The optional fourth specialist compares the selected account with its last earlier dated review. The second Northwind snapshot has a smaller usage decline, higher adoption and no open P1. A change from −32% to −14% means an 18 percentage point improvement in the monthly change rate, not 18% usage growth. No causal claim follows from these observations. Use `--action-completed` on a follow-up only to attest that the previous recommendation was carried out, not merely drafted. Same-date writes update that day's snapshot; dates before the most recent record are rejected. Dates label synthetic observations; the tool does not poll a CRM. With no `--track-date`, no outcome records are read or written.

## Route and evaluate the strategist

The analyst and drafter use `FAST_MODEL`. The strategist follows `--routing`:

| Policy | Strategist choice |
|---|---|
| `dynamic` (default) | `PLAN_MODEL` for high risk, a P1, at least three tickets or a proposed discount. Optional `LITE_MODEL` for low risk without tickets. `FAST_MODEL` otherwise. |
| `mixed` | Always `PLAN_MODEL`. |
| `flash` | Always `FAST_MODEL`. |

Before drafting, a deterministic check rejects invalid action indexes, unknown ticket IDs, other managed account names, unsupported percentages and patterns such as promises of a fix within 24 hours. This conservative English-language filter can miss paraphrases or flag legitimate text. It cannot tell if a valid number is attributed to the right metric. A human still reviews the draft. OpenTelemetry links validation, evidence, model workflow, memory and simulated delivery under one review trace.

```sh
python main.py --benchmark --report benchmark-offline.json
python main.py --benchmark --account 'Northwind Retail' --repeats 2
```

The default benchmark replays five valid golden cases under three policies. Two rejection cases run separately before inference. Each trial starts with empty history, rotates policy order across cases and repeats, and skips persistence and delivery. The report must be a new file. It includes per-trial usage, model IDs, routing reasons, timings and pass/fail, not raw model text. Pass means expected deterministic facts and valid workflow output, not a human rating of business quality. Offline results measure the harness only.

Live benchmarking requires both `--mode studio` or `--mode vertex` and `--allow-live-benchmark`. Each repetition can trigger up to 90 logical model calls across five accounts, excluding provider retries. Start with one account. Use at most 10 repetitions. Compare p50/p95 on successful trials alongside failure counts; small samples are not reliable tail estimates. Rates are optional via `--prices` with a JSON object keyed by requested model ID. Each value must contain `input`, `cached` and `output` USD per million tokens. The estimate prices thinking at the output rate, includes failed attempts and excludes hosting and tooling costs. Missing rates, incomplete counters or incompatible accounting give an unknown cost. No default prices are assumed.

### Partial availability

If the non-streaming drafter returns HTTP 503 after the plan passes validation, the normal CLI keeps that plan and selects a local check-in template. `review_metrics` reports `degraded` and `fallback_503`; unavailable usage remains unknown. The workflow does not issue another model call for the fallback. Delivery stays simulated and requires explicit confirmation. Benchmarks treat the same provider outage as a failure. Analyst and strategist failures do not produce a fallback plan.
