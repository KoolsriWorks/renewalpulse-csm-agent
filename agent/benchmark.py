"""Compare renewal policies on isolated, paired synthetic inputs."""
import asyncio
import json
from pathlib import Path
from time import perf_counter

from .health import review_account
from .memory import operation
from .routing import POLICIES
from .stats import print_summary, summarize
from .workflow import SetupError, advise, live_client


async def measure(case, policy, client):
    metrics = {}
    start = perf_counter()
    error = None
    with operation('benchmark_trial') as span:
        try:
            facts = review_account(case['account'], case['discount'])
            if any(facts[key] != value for key, value in case.items()):
                raise ValueError('Golden snapshot mismatch')
            result = await asyncio.wait_for(
                advise(facts, '', client, routing=policy, capture=metrics), timeout=120)
            if result['action'] not in facts['actions'] or facts['account'] not in result['draft']:
                raise ValueError('Invalid output')
        except Exception as exc:
            error = type(exc).__name__
            span.set_attribute('outcome', 'error')
    return dict(account=case['account'], policy=policy, error=error, ok=error is None,
                seconds=round(perf_counter()-start, 6), metrics=metrics or None)


async def benchmark(args):
    if args.mode != 'offline' and not args.allow_live_benchmark:
        raise SetupError('Explicit live benchmark approval required.')
    path = Path(__file__).resolve().parents[1] / 'evals' / 'golden_cases.json'
    cases = json.loads(path.read_text())
    selected = [c for c in cases if 'risk' in c and (not args.account or c['account'] == args.account)]
    if not selected:
        raise SetupError('Specify a known account or omit --account for all five.')
    for case in cases:
        if 'error' in case and review_account(case['account'], case['discount']).get('error') != case['error']:
            raise SetupError('Policy preflight failed. Benchmark stopped before inference.')
    prices = json.loads(Path(args.prices).read_text()) if args.prices else None
    if args.prices and not isinstance(prices, dict):
        raise SetupError('Expected a JSON object of model rates.')
    if args.report and Path(args.report).exists():
        raise SetupError('Report exists. Choose a new report path.')
    trials = len(selected)*args.repeats*len(POLICIES)
    print(f'{args.mode}: {trials} reviews, up to {6 * trials} logical model turns. No delivery.', flush=True)
    client = live_client(args.mode)
    rows = []
    try:
        for repeat in range(args.repeats):
            for i, case in enumerate(selected):
                offset = (repeat+i) % len(POLICIES)
                for policy in POLICIES[offset:]+POLICIES[:offset]:
                    row = await measure(case, policy, client)
                    row['repeat'] = repeat+1
                    rows.append(row)
                    print(f"{len(rows)}/{trials} {policy} {case['account']}: {row['error'] or 'OK'} ({row['seconds']:.2f}s)", flush=True)
    finally:
        if client is not None:
            await client.aio.aclose()
            client.close()
    summary = summarize(rows, prices if client is not None else None)
    print_summary(summary)
    if args.report:
        with open(args.report, 'x', encoding='utf-8') as out:
            json.dump(dict(mode=args.mode, summary=summary, trials=rows), out, indent=2)
    return 0 if all(r['ok'] for r in rows) else 1
