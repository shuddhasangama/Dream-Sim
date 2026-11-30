"""security Part 4: one central, per-route rate-limit layer (extends abuse_guard).

Every request is matched to ONE budget group by path and method. Signed-in requests are
keyed on the member (HMAC of the id); signed-out requests on the trusted client IP
(client_ip.client_ip, which honours DHASHU_TRUSTED_PROXY). Counters are atomic rows in the
shared AuthThrottle table for writes (auth_sessions.throttle: one upsert per key, no table
locks), so write limits hold across 2 workers x 4 threads; reads (GET) are counted in memory
per process so a read never writes to the database. A refusal is a 429 with the group's real
Retry-After and the catalogue code `rate_limited`.

Tune any budget from Railway: DHASHU_RATE_<GROUP>="count/seconds" (e.g. DHASHU_RATE_GURU=60/600).
DHASHU_RATE_BUDGETS=0 switches this layer off (development only; startup never refuses it).

Not here on purpose:
  /api/v1/auth/*            its own per-number / per-IP / per-device limits (auth.py, member_password.py)
  /billing/webhooks/razorpay signature first, then idempotency; a budget would let an outsider
                            starve real Razorpay deliveries, so only signature failures are counted
                            (payment_guard) and alerted
  admin service             its own login limits, TOTP and audit (admin_dashboard/security.py)
"""
import os
import time

from flask import request

# group: (path prefixes, methods or None for all, signed-in budget, signed-out budget)
GROUPS = {
    'payments_write': (('/api/v1/payments/',), ('POST',), (30, 600), None),
    'pay_page':       (('/pay/',), None, None, (60, 600)),
    'uploads':        (('/api/v1/profile/avatar/selfie', '/api/v1/identity-capture'), ('POST', 'PUT'), (20, 3600), None),
    'guru':           (('/api/v1/guru/',), ('POST', 'PUT'), (60, 600), None),
    'report':         (('/api/v1/support/reports',), ('POST',), (10, 3600), None),
    'invites':        (('/api/v1/invites/',), ('POST',), (20, 3600), (20, 3600)),
    'search':         (('/api/v1/reach', '/api/v1/discovery'), ('GET',), (120, 60), None),
    'member_default': (('/api/v1/',), None, (600, 60), (300, 60)),
}
READS = None   # set below (abuse_guard._Window: thread-safe fixed windows in memory)
EXEMPT = ('/api/v1/auth/', '/api/v1/health', '/api/v1/ready', '/api/v1/dev/', '/billing/webhooks/', '/static/')


def _reads():
    import abuse_guard
    return abuse_guard._Window()


READS = _reads()


def reset():
    """Tests: forget the in-memory read counters."""
    READS.reset()


def enabled():
    return os.environ.get('DHASHU_RATE_BUDGETS', '1') != '0'


def budget(group, signed_in, environ=None):
    """(count, seconds) for a group, a setting overriding the default; None = no budget."""
    default = GROUPS[group][2] if signed_in else GROUPS[group][3]
    if default is None:
        return None
    raw = (os.environ if environ is None else environ).get('DHASHU_RATE_' + group.upper(), '')
    try:
        count, seconds = (int(x) for x in raw.split('/'))
        if 1 <= count <= 100000 and 1 <= seconds <= 86400:
            return count, seconds
    except ValueError:
        pass
    return default


def group_for(path, method):
    if path.startswith(EXEMPT) or method in ('OPTIONS', 'HEAD'):
        return None
    for name, (prefixes, methods, _member, _visitor) in GROUPS.items():
        if path.startswith(prefixes) and (methods is None or method in methods):
            return name
    return None


def check(user_id, get_db, path=None, method=None):
    """None when the request may proceed, else (code, message, retry_after)."""
    import auth
    import auth_sessions
    import client_ip
    if not enabled():
        return None
    group = group_for(path or request.path, method or request.method)
    if not group:
        return None
    limit = budget(group, bool(user_id))
    if not limit:
        return None
    who = ('member:' + user_id) if user_id else ('ip:' + client_ip.client_ip(request))
    bucket = auth.key('rate:' + group + ':' + who)
    if (method or request.method) in ('GET', 'HEAD'):
        # Reads stay free of side effects (no database write per GET): counted in memory per
        # process. With 2 workers the effective read budget is at most twice the setting.
        count, wait = READS.hit(bucket, limit[1])
        allowed = count <= limit[0]
    else:
        allowed = auth_sessions.throttle(get_db(), [bucket], *limit)
    if not allowed:
        import abuse_guard
        abuse_guard.event('rate_limited', scope='budget', group=group)
        return 'rate_limited', 'Too many requests. Please wait and try again.', limit[1]
    return None


def register(app, *, current_user, get_db):
    @app.before_request
    def rate_budget_check():
        user = current_user()
        refused = check(user['user_id'] if user else None, get_db)
        if refused is None:
            return None
        code, message, retry_after = refused
        import abuse_guard
        return abuse_guard._limit_response(429, code, message, retry_after)   # same envelope as every other 429


def measure(conn, n=200):
    """Added latency of one budget check (ms per call, p50/p95), for the report."""
    import auth_sessions
    samples = []
    for i in range(n):
        start = time.perf_counter()
        auth_sessions.throttle(conn, ['rate:measure:' + str(i % 20)], 10 ** 6, 60)
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    return {'p50_ms': round(samples[len(samples) // 2], 2), 'p95_ms': round(samples[int(len(samples) * .95)], 2)}
