"""Choose only the strategist model. The analyst and drafter stay on FAST_MODEL."""

POLICIES = ('dynamic', 'mixed', 'flash')


def planner_route(facts: dict, policy: str, lite_available: bool) -> tuple[str, str]:
    """Return the configuration key and a content-free explanation."""
    if policy == 'mixed':
        return 'PLAN_MODEL', 'fixed strategy model'
    if policy == 'flash':
        return 'FAST_MODEL', 'fixed fast model'
    if policy != 'dynamic':
        raise ValueError('Unknown routing policy')
    if any(t['priority'] == 'P1' for t in facts['tickets']):
        return 'PLAN_MODEL', 'critical support issue'
    if facts['risk'] == 'high' or len(facts['tickets']) >= 3:
        return 'PLAN_MODEL', 'high risk or multiple issues'
    if facts['discount'] > 0:
        return 'PLAN_MODEL', 'commercial review'
    if facts['risk'] == 'low' and not facts['tickets'] and lite_available:
        return 'LITE_MODEL', 'routine check-in'
    return 'FAST_MODEL', 'standard review'
