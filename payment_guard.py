"""security Part 2.8: payment velocity alerts and the owner's counter.

Each suspicious payment event is stored as a SecurityEvent (a CODE only: no amount, card,
signature, payment id or provider text). When one member crosses a budget inside its window,
one `payment_abuse` alert goes to logs/Sentry (codes only; alerts.emit has its own cooldown).
Admin › Payments shows the last 24 hours as counts.

Budgets (per member, per window; DHASHU_PAY_ALERT_<KIND> = "count/seconds" overrides):
  payment_failed               5 / hour     failed payments
  payment_signature_invalid    3 / hour     a forged or broken checkout signature
  payment_amount_mismatch      1 / day      a payment that does not match its order (tampering)
  order_unpaid                10 / day      orders created and never paid
  webhook_signature_invalid   20 / hour     (system-wide) unsigned or wrongly signed webhooks
"""
import os
import time
import uuid

import auth_sessions

SYSTEM = 'system'
BUDGETS = {'payment_failed': (5, 3600), 'payment_signature_invalid': (3, 3600), 'payment_amount_mismatch': (1, 86400),
           'order_unpaid': (10, 86400), 'webhook_signature_invalid': (20, 3600)}
KINDS = tuple(BUDGETS)


def budget(kind, environ=None):
    raw = (os.environ if environ is None else environ).get('DHASHU_PAY_ALERT_' + kind.upper(), '')
    try:
        count, seconds = (int(x) for x in raw.split('/'))
        if 1 <= count <= 10000 and 60 <= seconds <= 7 * 86400:
            return count, seconds
    except ValueError:
        pass
    return BUDGETS[kind]


def record(conn, uid, kind, now=None):
    """Store the event and alert once the member's budget for this kind is crossed.
    Never raises (it must not change the answer the member gets). Returns True if alerted."""
    if kind not in BUDGETS:
        return False
    now = int(now or time.time())
    try:
        with auth_sessions.transaction(conn):
            auth_sessions.sql(conn, 'INSERT INTO "SecurityEvent" (id, user_id, kind, detail, created_at) VALUES (?, ?, ?, ?, ?)',
                              (uuid.uuid4().hex, uid or SYSTEM, kind, None, now))
            count, seconds = budget(kind)
            seen = auth_sessions.sql(conn, 'SELECT COUNT(*) AS n FROM "SecurityEvent" WHERE user_id = ? AND kind = ? AND created_at >= ?',
                                     (uid or SYSTEM, kind, now - seconds)).fetchone()
        n = seen['n'] if isinstance(seen, dict) or hasattr(seen, 'keys') else seen[0]
        if n >= count:
            import alerts
            alerts.emit('payment_abuse', kind=kind, count=int(n))
            return True
    except Exception:          # noqa: BLE001
        return False
    return False


def counters(conn, since=None):
    """Counts per kind for the owner's dashboard (last 24 hours by default)."""
    since = int(since or time.time() - 86400)
    rows = auth_sessions.sql(conn, 'SELECT kind, COUNT(*) AS n, COUNT(DISTINCT user_id) AS members FROM "SecurityEvent" WHERE created_at >= ? GROUP BY kind',
                             (since,)).fetchall()
    found = {r['kind']: {'events': r['n'], 'members': r['members']} for r in rows if r['kind'] in BUDGETS}
    return {kind: found.get(kind, {'events': 0, 'members': 0}) for kind in KINDS}
