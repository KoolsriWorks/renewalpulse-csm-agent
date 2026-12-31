"""Benchmark successful latency and all-attempt usage by policy."""
from collections import defaultdict
from math import isfinite

from agent.telemetry import COUNTERS, aggregate


def _latency(samples):
    """Linear interpolation between adjacent sorted observations."""
    values = sorted(samples)

    def percentile(p):
        if not values:
            return None
        index = (len(values) - 1) * p
        i = int(index)
        return values[i] + (index - i) * (values[min(i + 1, len(values) - 1)] - values[i])

    return {'p50_seconds': percentile(.50), 'p95_seconds': percentile(.95)}


def _usd_per_success(calls, prices, successful):
    if not prices or not successful or not calls:
        return None
    cost = 0.0
    for model, call in calls:
        rates = prices.get(model)
        if not isinstance(rates, dict):
            return None
        for key in ('input', 'output', 'cached'):
            rate = rates.get(key)
            if type(rate) not in (int, float) or not isfinite(rate) or rate < 0:
                return None
        if any(type(call.get(k)) is not int or call[k] < 0 for k in COUNTERS):
            return None
        generated = call['output'] + call['thinking']
        # Do not price unclassified tokens or overlapping counters.
        if call['cached'] > call['input'] or call['input'] + generated != call['total']:
            return None
        cost += ((call['input'] - call['cached']) * rates['input']
                 + call['cached'] * rates['cached'] + generated * rates['output'])
    return cost / 1_000_000 / successful if isfinite(cost) else None


def summarize(rows: list[dict], prices: dict | None = None) -> list[dict]:
    """Preserve policy order. Prices are USD per million tokens by requested ID."""
    groups = defaultdict(list)
    for row in rows:
        groups[row['policy']].append(row)

    result = []
    for policy, group in groups.items():
        timings = [r['seconds'] for r in group if r['ok']]
        calls = []
        stage_times = defaultdict(list)
        stage_counts = defaultdict(int)
        complete = True
        for row in group:
            metrics = row['metrics']
            if not metrics or 'agents' not in metrics:
                complete = False
                continue
            before = len(calls)
            for stage in metrics['agents']:
                name = stage['agent']
                if row['ok'] and stage['seconds'] is not None:
                    stage_times[name].append(stage['seconds'])
                stage_counts[name] += len(stage['calls'])
                calls.extend((stage['requested'], c) for c in stage['calls'])
            if 'calls' in metrics and metrics['calls'] != len(calls) - before:
                complete = False

        agents = {name: dict(_latency(stage_times[name]), calls=n if complete else None)
                  for name, n in stage_counts.items()}
        result.append(dict(
            policy=policy, successful=len(timings), failed=len(group) - len(timings),
            **_latency(timings), agents=agents, calls=len(calls) if complete else None,
            tokens=aggregate([c for _, c in calls]) if complete else dict.fromkeys(COUNTERS),
            usd_per_success=_usd_per_success(calls, prices, len(timings)) if complete else None,
        ))
    return result


def print_summary(summaries: list[dict]) -> None:
    def fmt(value, spec=''):
        return '—' if value is None else format(value, spec)

    print('Policy  OK  Failed  p50(s)  p95(s)  Calls  Tokens  USD/success')
    for row in summaries:
        print(row['policy'], row['successful'], row['failed'], fmt(row['p50_seconds'], '.3f'),
              fmt(row['p95_seconds'], '.3f'), fmt(row['calls']), fmt(row['tokens']['total']),
              fmt(row['usd_per_success'], '.6g'), sep='  ')
