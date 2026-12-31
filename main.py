"""Single-user renewal review demo with no outbound delivery."""
import argparse
import asyncio
import sys

from agent.health import list_managed_accounts, review_account
from agent.memory import Memory, operation
from agent.workflow import SetupError, advise, live_client
from agent.routing import POLICIES
from agent.quality import QualityError


def assess(account, discount, follow_up=False):
    with operation('review_account') as span:
        result = review_account(account, discount, follow_up=follow_up)
        if 'error' in result:
            span.set_attribute('outcome', 'blocked')
        return result


def approve_preview(preview, ask=input):
    """Ask for confirmation of an exact preview. No external action occurs.

    Args:
        preview: Complete email or escalation text shown before confirmation.
        ask: Prompt function returning the operator response. Defaults to input.

    Returns:
        A simulation receipt for exact APPROVE input, otherwise cancelled.
    """
    with operation('simulate_delivery') as span:
        print(preview, flush=True)
        if ask('Type APPROVE to simulate delivery, or Enter to cancel: ') != 'APPROVE':
            span.set_attribute('outcome', 'blocked')
            return 'cancelled'
        return 'simulated only; no message sent'


async def run(args):
    if args.benchmark:
        from agent.benchmark import benchmark
        return await benchmark(args)
    with operation('renewalpulse') as span:
        code = await run_review(args)
        if code:
            span.set_attribute('outcome', 'blocked')
        return code


async def run_review(args):
    if args.portfolio:
        rows = [assess(a, 0) for a in list_managed_accounts()]
        for r in sorted(rows, key=lambda x: x['renewal_days']):
            if r['renewal_days'] <= 90:
                print(f"{r['account']} | {r['risk']} | {r['renewal_days']} days | " + '; '.join(r['reasons']))
        return 0
    facts = assess(args.account if args.account is not None else 'Northwind Retail', args.discount, args.follow_up)
    if 'error' in facts:
        print(f"{facts['error']}: {facts['hint']}", file=sys.stderr)
        return 2
    print(f"{args.mode.upper()} | {facts['account']} | {facts['risk']} risk | {facts['renewal_days']} days to renewal")
    for reason in facts['reasons']:
        print(' -', reason)
    client = live_client(args.mode)
    memory = Memory(args.db)
    try:
        with operation('renewal_checkin'):
            with operation('memory_recall'):
                prior = await memory.recall(facts['account'])
                summary = await memory.review_summary(facts['account'], facts['risk'])
            if summary:
                print('Previous review:', summary)
            tracking = None
            if args.track_date:
                tracking = dict(database=args.db, as_of=args.track_date, completed=args.action_completed)
            result = await asyncio.wait_for(advise(facts, prior, client, tracking=tracking, routing=args.routing), timeout=120)
            if result['fallback']:
                print('DEGRADED: drafter HTTP 503. Using local template with the validated plan. No retry.')
            if result['outcome']:
                print('\nOutcome tracker:\n' + result['outcome'])
            print('Next step:', result['action'])
            print('Internal agenda:', result['agenda'])
            async def remember():
                with operation('memory_save'):
                    await memory.remember_review(facts['account'], facts['risk'], result['action'])
            task = asyncio.create_task(remember())
            try:
                if args.simulate:
                    preview = result['draft'] if args.simulate == 'email' else (
                        f"Escalation: {facts['account']} | {facts['risk']} | {result['action']}")
                    print(await asyncio.to_thread(approve_preview, preview))
                else:
                    print('\nDraft only, awaiting human approval:\n' + result['draft'])
            finally:
                await task
    finally:
        memory.close()
        if client is not None:
            await client.aio.aclose()
            client.close()
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['offline','studio','vertex'], default='offline')
    parser.add_argument('--account', help='Exact name. Default Northwind Retail, or all in benchmark mode.')
    parser.add_argument('--discount', type=int, default=0, help='Proposed whole percentage for policy review')
    parser.add_argument('--portfolio', action='store_true', help='Local 90-day overview only')
    parser.add_argument('--simulate', choices=['email','escalation'])
    parser.add_argument('--db', default='reviews.sqlite')
    parser.add_argument('--track-date', help='Record or update this synthetic snapshot (YYYY-MM-DD)')
    parser.add_argument('--follow-up', action='store_true', help='Use the second Northwind fixture')
    parser.add_argument('--action-completed', action='store_true', help='Confirm the prior recommendation was completed')
    parser.add_argument('--routing', choices=POLICIES, default='dynamic')
    parser.add_argument('--benchmark', action='store_true', help='Compare fixed and dynamic routes on synthetic cases')
    parser.add_argument('--allow-live-benchmark', action='store_true', help='Authorize potentially billable benchmark calls')
    parser.add_argument('--repeats', type=int, choices=range(1, 11), default=1)
    parser.add_argument('--prices', help='Optional per-model USD per million token rates (JSON)')
    parser.add_argument('--report', help='Write a new JSON benchmark report')
    args = parser.parse_args()
    if args.benchmark:
        if args.mode != 'offline' and not args.allow_live_benchmark:
            parser.error('Live benchmarks may incur charges. Confirm with --allow-live-benchmark.')
        if args.portfolio or args.simulate or args.track_date or args.follow_up or args.discount or args.action_completed:
            parser.error('Benchmark uses only isolated golden scenarios without tracking or delivery.')
    elif args.report or args.prices or args.allow_live_benchmark or args.repeats != 1:
        parser.error('Use --benchmark for benchmark options.')
    if args.track_date:
        from datetime import date
        try:
            if date.fromisoformat(args.track_date).isoformat() != args.track_date:
                raise ValueError
        except ValueError:
            parser.error('Use YYYY-MM-DD for --track-date.')
        if args.portfolio or args.db == ':memory:':
            parser.error('Tracking needs one account and a persistent database.')
    if args.action_completed and not args.track_date:
        parser.error('Use --track-date to confirm the previous action.')
    if args.follow_up and args.portfolio:
        parser.error('Use --follow-up with a single account.')
    try:
        return asyncio.run(run(args))
    except QualityError as exc:
        print(f'Quality check blocked the plan: {exc}. Nothing sent.', file=sys.stderr)
    except SetupError as exc:
        print(exc, file=sys.stderr)
    except ValueError as exc:
        if str(exc).startswith(('Review date is older', 'Record a baseline before')):
            print(str(exc), file=sys.stderr)
        else:
            print('Review failed validation. Nothing sent.', file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        print('Cancelled. Nothing sent.', file=sys.stderr)
    except Exception as exc:
        print(f'Review stopped ({type(exc).__name__}). Check local storage, model settings and permissions. Nothing sent.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
