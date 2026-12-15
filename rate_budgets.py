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
EXEMPT = ('/api/v1/auth/', '/api/v1/health', '/api/v1/ready', '/api/v1/dev/', '/billing/webhooks/',
          '/api/v1/payments/payu/webhook', '/static/')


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


def _identity():
    """Who is asking, WITHOUT a database round trip (ci-fix). The member when sign-in has
    already been resolved for this request (auth.resolve caches it in g, e.g. by the member
    write limit that runs first for writes); else a hash of the bearer token (a session is
    keyed by its token); else None (keyed on the trusted client IP)."""
    from flask import g
    import hashlib
    session = g.get('auth_session') if 'auth_resolved' in g else None
    if session and session.get('user_id'):
        return 'member:' + session['user_id'], True
    harness = g.get('local_harness_user')
    if harness and harness[0] and harness[1]:
        return 'member:' + harness[1], True
    header = request.headers.get('Authorization', '')
    if header.lower().startswith('bearer ') and len(header) > 20:
        return 'token:' + hashlib.sha256(header[7:].encode()).hexdigest()[:32], True
    return None, False


def check(user_id, get_db, path=None, method=None, signed_in=None):
    """None when the request may proceed, else (code, message, retry_after).

    Counting (ci-fix):
      - reads (GET/HEAD) and every signed-out request: in memory per process, never the database;
      - signed-in writes to a group with its own budget (payments, uploads, Guru, report,
        invites): an atomic row in AuthThrottle;
      - signed-in writes that only fall under member_default: not counted here, because the
        existing per-member write limit (abuse_guard, DHASHU_RATE_USER_WRITES) already counts
        exactly these, one bucket per route group (no double counting, no extra rows).
    Fails OPEN: if the database is busy or unavailable here, the route itself decides."""
    import auth
    import auth_sessions
    import client_ip
    if not enabled():
        return None
    method = method or request.method
    group = group_for(path or request.path, method)
    if not group:
        return None
    member = bool(user_id) if signed_in is None else signed_in
    limit = budget(group, member)
    if not limit:
        return None
    writes = method not in ('GET', 'HEAD')
    if writes and member and group == 'member_default':
        return None
    who = user_id if user_id and (user_id.startswith(('member:', 'token:'))) else (('member:' + user_id) if user_id else ('ip:' + client_ip.client_ip(request)))
    bucket = auth.key('rate:' + group + ':' + who)
    if not writes or not member:
        count, _wait = READS.hit(bucket, limit[1])
        allowed = count <= limit[0]
    else:
        try:
            allowed = auth_sessions.throttle(get_db(), [bucket], *limit)
        except Exception:      # noqa: BLE001 - a busy database never turns into a 503 here
            return None
    if not allowed:
        import abuse_guard
        abuse_guard.event('rate_limited', scope='budget', group=group)
        return 'rate_limited', 'Too many requests. Please wait and try again.', limit[1]
    return None


def register(app, *, current_user=None, get_db):
    """current_user is accepted for compatibility but never called: the hook must not load
    the member from the database (ci-fix). Health, ready, static files and web pages have no
    budget group, so they never reach any lookup at all."""
    @app.before_request
    def rate_budget_check():
        if not enabled() or not group_for(request.path, request.method):
            return None
        try:
            who, member = _identity()
        except Exception:      # noqa: BLE001
            who, member = None, False
        refused = check(who, get_db, signed_in=member)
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
