"""guru-admin (owner, 2 Dec 12:11): Guru managed in admin, with no Railway variable needed.

- The Paid / Free switch (AppSetting 'guru_access_mode': 'paid' | 'free_for_all'), with who/when/reason
  history. Paid is the default when nothing is stored. Switching to Free never cancels or refunds a
  subscription; switching back to Paid lets a chat in progress finish (FREE_ENDING_SECONDS) and tells
  members who used Guru while it was free, once.
- Free access gifts (GuruAccessGrant): member, who, reason, start, end (or "until removed"), revocation.
  A gift is never a purchase, receipt or revenue. One push when it ends.
- Counts-only usage (GuruUsageDay) and subscriber figures for the admin. Never message text.
pay_service.guru_access applies the rule order:
  verification (routes, unchanged) -> free for everyone -> active gift -> env tester (test mode) -> subscription.
"""
import json
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone

import auth_sessions
import db
from api_contract import ApiError

log = logging.getLogger('dhashu.guru_admin')

MODE_KEY = 'guru_access_mode'
MODES = ('paid', 'free_for_all')
RAZORPAY_CACHE_KEY = 'provider_status:razorpay'
CACHE_SECONDS = 10
FREE_ENDING_SECONDS = 1800          # back to Paid: a member mid-chat keeps Guru for 30 minutes
DEFAULT_DAYS, MAX_DAYS = 30, 365
IST = timezone(timedelta(hours=5, minutes=30))
_cache = {'at': 0.0, 'value': None}


def _now(at=None):
    return int(at if at is not None else time.time())


def _reason(reason, action):
    # quick-fixes bug 3 (owner, 2 Dec): optional reason, default stored when empty, at most 1,000 characters.
    import admin_reason
    return admin_reason.clean(reason, action)


def _missing_table(error):
    text = str(error).lower()
    return 'no such table' in text or 'does not exist' in text or 'undefinedtable' in type(error).__name__.lower()


# ── settings ─────────────────────────────────────────────────────────────────────────

def setting(conn, key):
    try:
        row = auth_sessions.sql(conn, 'SELECT key, value, updated_at, updated_by FROM "AppSetting" WHERE key = ?', (key,)).fetchone()
    except Exception as error:   # noqa: BLE001 - before the migration ran: behave as "nothing stored"
        if _missing_table(error):
            return None
        raise
    return dict(row) if row else None


def _write_setting(conn, key, value, actor, reason, at):
    previous = setting(conn, key)
    auth_sessions.sql(conn, 'INSERT INTO "AppSetting" (key, value, updated_at, updated_by) VALUES (?,?,?,?) '
                            'ON CONFLICT (key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at, updated_by=excluded.updated_by',
                      (key, value, at, actor))
    if reason is not None:
        auth_sessions.sql(conn, 'INSERT INTO "AppSettingHistory" (id, key, value, previous, reason, changed_by, changed_at) VALUES (?,?,?,?,?,?,?)',
                          (uuid.uuid4().hex, key, value, previous['value'] if previous else None, reason, actor, at))
    return previous


def clear_cache():
    _cache.update(at=0.0, value=None)


def access_mode(conn):
    """'paid' (default) or 'free_for_all'. Cached briefly; cleared on change."""
    if _cache['value'] is not None and time.monotonic() - _cache['at'] < CACHE_SECONDS:
        return _cache['value']
    row = setting(conn, MODE_KEY)
    value = row['value'] if row and row['value'] in MODES else 'paid'
    _cache.update(at=time.monotonic(), value=value)
    return value


def mode_history(conn, limit=10):
    try:
        rows = auth_sessions.sql(conn, 'SELECT value, previous, reason, changed_at, changed_by FROM "AppSettingHistory" WHERE key = ? '
                                       'ORDER BY changed_at DESC', (MODE_KEY,)).fetchall()
    except Exception as error:   # noqa: BLE001
        if _missing_table(error):
            return []
        raise
    out = []
    for r in rows[:limit]:
        email = None
        try:                      # admin database only: the member app may have no AdminIdentity table
            if db._is_postgres_connection(conn):
                with conn.transaction():                  # a savepoint: a missing table never aborts the caller
                    found = auth_sessions.sql(conn, 'SELECT email FROM "AdminIdentity" WHERE id = ?', (r['changed_by'],)).fetchone()
            else:
                found = auth_sessions.sql(conn, 'SELECT email FROM "AdminIdentity" WHERE id = ?', (r['changed_by'],)).fetchone()
            email = found['email'] if found else None
        except Exception:   # noqa: BLE001
            email = None
        out.append({'mode': r['value'], 'previous': r['previous'], 'reason': r['reason'], 'changed_at': r['changed_at'], 'by': email})
    return out


def free_ending_until(conn, at=None):
    """Seconds-since-epoch until which a recent Free -> Paid switch keeps a chat in progress open."""
    row = setting(conn, MODE_KEY)
    if not row or row['value'] != 'paid':
        return None
    history = mode_history(conn, 1)
    if not history or history[0]['previous'] != 'free_for_all':
        return None
    until = int(row['updated_at']) + FREE_ENDING_SECONDS
    return until if _now(at) < until else None


def active_subscribers(conn, at=None):
    at = _now(at)
    rows = auth_sessions.sql(conn, '''SELECT DISTINCT user_id FROM "BillingPurchase" WHERE product = 'guru' AND payment_status = 'captured'
                                      AND refund_status = 'none' AND COALESCE(paid_until, 0) > ?''', (at,)).fetchall()
    return len(rows)


def set_mode(conn, mode, reason, actor, at=None):
    """Owner only (the route checks the role; audited there). Never cancels or refunds a subscription."""
    if mode not in MODES:
        raise ApiError('validation_error', 'Choose Paid or Free for everyone.')
    reason = _reason(reason, 'guru_mode')
    at = _now(at)
    current = access_mode(conn)
    if mode == current:
        raise ApiError('state_conflict', 'Guru is already set that way.', 409)
    previous_row = setting(conn, MODE_KEY)
    free_since = int(previous_row['updated_at']) if previous_row and previous_row['value'] == 'free_for_all' else None
    with auth_sessions.transaction(conn):
        _write_setting(conn, MODE_KEY, mode, actor, reason, at)
    clear_cache()
    notified = 0
    if mode == 'paid':
        # Members who used Guru while it was free and have no subscription or gift: one gentle note.
        import pay_service
        since = free_since or 0
        users = {r['user_id'] for r in auth_sessions.sql(conn, 'SELECT DISTINCT user_id FROM "GuruUsageDay" WHERE last_at >= ?', (since,)).fetchall()}
        for uid in sorted(users):
            if active_grant(conn, uid, at) or pay_service.has_guru_subscription(conn, uid, at):
                continue
            try:
                import push_service
                if push_service.notify(conn, uid, 'guru_now_paid', f'mode:{at}'):
                    notified += 1
            except Exception as error:   # noqa: BLE001 - a push never blocks the switch
                log.warning('guru now-paid note not queued: %s', type(error).__name__)
        conn.commit()
    log.info('guru access mode changed to %s', mode)
    return {'mode': mode, 'active_subscribers': active_subscribers(conn, at), 'notified': notified}


# ── free access gifts ────────────────────────────────────────────────────────────────

def _grants(conn, uid):
    try:
        return [dict(r) for r in auth_sessions.sql(conn, 'SELECT * FROM "GuruAccessGrant" WHERE user_id = ? ORDER BY starts_at DESC', (uid,)).fetchall()]
    except Exception as error:   # noqa: BLE001
        if _missing_table(error):
            return []
        raise


def _active(row, at):
    return row['revoked_at'] is None and row['starts_at'] <= at and (row['ends_at'] is None or at < row['ends_at'])


def active_grant(conn, uid, at=None):
    at = _now(at)
    return next((g for g in _grants(conn, uid) if _active(g, at)), None)


def grant(conn, uid, actor, reason, days=DEFAULT_DAYS, until_removed=False, is_owner=False, at=None):
    reason = _reason(reason, 'guru_grant')
    at = _now(at)
    if until_removed:
        if not is_owner:
            raise ApiError('forbidden', 'Only the owner can give free access until removed.', 403)
        ends = None
    else:
        if type(days) is not int or not 1 <= days <= MAX_DAYS:
            raise ApiError('validation_error', f'Choose 1 to {MAX_DAYS} days.')
        ends = at + days * 86400
    if not isinstance(uid, str) or not db.fetch_one(conn, 'User', id=uid):
        raise ApiError('not_found', 'Member not found.', 404)
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)
        if active_grant(conn, uid, at):
            raise ApiError('state_conflict', 'This member already has free access. Remove it first to change the dates.', 409)
        gid = uuid.uuid4().hex
        auth_sessions.sql(conn, 'INSERT INTO "GuruAccessGrant" (id, user_id, granted_by, reason, starts_at, ends_at) VALUES (?,?,?,?,?,?)',
                          (gid, uid, actor, reason, at, ends))
    log.info('guru free access given member=%s days=%s', uid[:4] + '…', 'until_removed' if ends is None else days)
    return {'grant_id': gid, 'user_id': uid, 'starts_at': at, 'ends_at': ends}


def revoke(conn, uid, actor, reason, at=None):
    reason = _reason(reason, 'guru_revoke')
    at = _now(at)
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)
        row = active_grant(conn, uid, at)
        if not row:
            raise ApiError('state_conflict', 'This member has no free access to remove.', 409)
        auth_sessions.sql(conn, 'UPDATE "GuruAccessGrant" SET revoked_at = ?, revoked_by = ? WHERE id = ? AND revoked_at IS NULL', (at, actor, row['id']))
        # The removal reason is kept in the history of settings so the audit trail has it, without member text.
        auth_sessions.sql(conn, 'INSERT INTO "AppSettingHistory" (id, key, value, previous, reason, changed_by, changed_at) VALUES (?,?,?,?,?,?,?)',
                          (uuid.uuid4().hex, 'guru_grant_revoked:' + row['id'], 'revoked', 'active', reason, actor, at))
    notify_ended(conn, uid, at)
    return {'grant_id': row['id'], 'user_id': uid, 'revoked_at': at}


def notify_ended(conn, uid, at=None):
    """Once per gift: "Your free Guru access has ended" when it ended (or was removed) and no other gift
    is active. Quietly nothing when push is off. Returns True when a note was queued."""
    at = _now(at)
    if active_grant(conn, uid, at):
        return False
    sent = False
    for row in _grants(conn, uid):
        ended = row['revoked_at'] is not None or (row['ends_at'] is not None and row['ends_at'] <= at)
        if not ended or row.get('ended_notified_at'):
            continue
        changed = auth_sessions.sql(conn, 'UPDATE "GuruAccessGrant" SET ended_notified_at = ? WHERE id = ? AND ended_notified_at IS NULL', (at, row['id']))
        if getattr(changed, 'rowcount', 1) == 1:
            try:
                import push_service
                sent = bool(push_service.notify(conn, uid, 'guru_free_ended', row['id'])) or sent
            except Exception as error:   # noqa: BLE001
                log.warning('guru free-ended note not queued: %s', type(error).__name__)
    conn.commit()
    return sent


def sweep_ended(conn, at=None):
    """Admin Guru page load: tell members whose gift ended since (no member opens needed)."""
    at = _now(at)
    try:
        rows = auth_sessions.sql(conn, 'SELECT DISTINCT user_id FROM "GuruAccessGrant" WHERE ended_notified_at IS NULL AND '
                                       '(revoked_at IS NOT NULL OR (ends_at IS NOT NULL AND ends_at <= ?))', (at,)).fetchall()
    except Exception as error:   # noqa: BLE001
        if _missing_table(error):
            return 0
        raise
    return sum(1 for r in rows if notify_ended(conn, r['user_id'], at))


def used_since(conn, uid, since):
    try:
        row = auth_sessions.sql(conn, 'SELECT MAX(last_at) AS last FROM "GuruUsageDay" WHERE user_id = ?', (uid,)).fetchone()
    except Exception as error:   # noqa: BLE001
        if _missing_table(error):
            return False
        raise
    return bool(row and row['last'] and row['last'] >= since)


# ── counts-only usage ────────────────────────────────────────────────────────────────

KINDS = {'reply_ai': ('messages', 'ai_replies'), 'reply_guided': ('messages', 'guided_replies'), 'together': ('together',)}


def ist_day(at=None):
    return datetime.fromtimestamp(_now(at), IST).strftime('%Y-%m-%d')


def record_usage(conn, uid, kind, at=None):
    """Counts only. Never raises: Guru must never fail because a counter could not be written."""
    if kind not in KINDS:
        return
    at = _now(at)
    columns = KINDS[kind]
    sets = ', '.join(f'{c} = "GuruUsageDay".{c} + 1' for c in columns)
    statement = (f'INSERT INTO "GuruUsageDay" (user_id, day, {", ".join(columns)}, last_at) VALUES (?, ?, {", ".join("1" for _ in columns)}, ?) '
                 f'ON CONFLICT (user_id, day) DO UPDATE SET {sets}, last_at = excluded.last_at')
    try:
        if db._is_postgres_connection(conn):
            # A savepoint: a failed count must never abort the reply's own transaction.
            with conn.transaction():
                auth_sessions.sql(conn, statement, (uid, ist_day(at), at))
        else:
            auth_sessions.sql(conn, statement, (uid, ist_day(at), at))
    except Exception as error:   # noqa: BLE001
        log.warning('guru usage not counted: %s', type(error).__name__)


def _usage_rows(conn, since_day):
    try:
        return [dict(r) for r in auth_sessions.sql(conn, 'SELECT user_id, day, messages, ai_replies, guided_replies, together, last_at FROM "GuruUsageDay" WHERE day >= ?', (since_day,)).fetchall()]
    except Exception as error:   # noqa: BLE001
        if _missing_table(error):
            return []
        raise


def reply_cost():
    """Rupees per AI reply from DHASHU_GURU_REPLY_COST_INR (an estimate the owner sets), or None."""
    import os
    raw = os.environ.get('DHASHU_GURU_REPLY_COST_INR', '').strip()
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if 0 <= value <= 100 else None


def usage(conn, at=None):
    """Aggregates only: no member ids, no text."""
    at = _now(at)
    today = ist_day(at)
    days = [ist_day(at - i * 86400) for i in range(13, -1, -1)]
    rows = _usage_rows(conn, ist_day(at - 29 * 86400))
    week = {ist_day(at - i * 86400) for i in range(7)}

    def members(window):
        return len({r['user_id'] for r in rows if r['day'] in window})
    per_day = {d: {'day': d, 'messages': 0, 'members': set()} for d in days}
    for r in rows:
        if r['day'] in per_day:
            per_day[r['day']]['messages'] += r['messages']
            per_day[r['day']]['members'].add(r['user_id'])
    month = {r['day'] for r in rows}
    ai = sum(r['ai_replies'] for r in rows if r['day'] in week)
    feedback = auth_sessions.sql(conn, 'SELECT rating, COUNT(*) AS n FROM "GuruFeedback" WHERE created_at >= ? GROUP BY rating', (at - 30 * 86400,)).fetchall()
    ratings = {r['rating']: r['n'] for r in feedback}
    cost = reply_cost()
    ai_30 = sum(r['ai_replies'] for r in rows)
    return {'members_today': members({today}), 'members_7d': members(week), 'members_30d': members(month),
            'messages_today': sum(r['messages'] for r in rows if r['day'] == today),
            'messages_7d': sum(r['messages'] for r in rows if r['day'] in week),
            'ai_replies_7d': ai, 'guided_replies_7d': sum(r['guided_replies'] for r in rows if r['day'] in week),
            'together_7d': sum(r['together'] for r in rows if r['day'] in week),
            'helpful_30d': ratings.get('up', 0), 'not_helpful_30d': ratings.get('down', 0),
            'cost_estimate_30d_inr': round(ai_30 * cost, 2) if cost is not None else None,
            'cost_per_reply_inr': cost, 'ai_replies_30d': ai_30,
            'chart': [{'day': d['day'], 'messages': d['messages'], 'members': len(d['members'])} for d in per_day.values()],
            'counting_since': (rows and min(r['day'] for r in rows)) or None}


# ── subscribers ──────────────────────────────────────────────────────────────────────

def _month_start(at, back=0):
    moment = datetime.fromtimestamp(at, IST)
    year, month = moment.year, moment.month - back
    while month < 1:
        month += 12; year -= 1
    return int(datetime(year, month, 1, tzinfo=IST).timestamp())


def subscribers(conn, at=None):
    import billing_catalog as catalog
    at = _now(at)
    rows = [dict(r) for r in auth_sessions.sql(conn, '''SELECT id, user_id, mode, amount, status, cancel_requested, paid_until, subscription_status,
                                                          created_at, updated_at, refund_status FROM "BillingPurchase"
                                                          WHERE product = 'guru' AND payment_status = 'captured' ''').fetchall()]
    latest = {}
    for r in rows:
        if r['refund_status'] != 'none':
            continue
        if r['user_id'] not in latest or (r['paid_until'] or 0) > (latest[r['user_id']]['paid_until'] or 0):
            latest[r['user_id']] = r
    counts = {'active': 0, 'grace': 0, 'cancelled': 0, 'locked': 0}
    renewals = 0
    for r in latest.values():
        until = r['paid_until'] or 0
        cancelled = r['status'] == 'cancelled' or bool(r['cancel_requested'])
        if at < until:
            counts['cancelled' if cancelled else 'active'] += 1
            if not cancelled and until - at <= 7 * 86400:
                renewals += 1
        elif not cancelled and at < until + catalog.GURU_GRACE_SECONDS:
            counts['grace'] += 1
        else:
            counts['locked'] += 1
    this_month, last_month = _month_start(at), _month_start(at, 1)
    first = {}
    for r in rows:
        first[r['user_id']] = min(first.get(r['user_id'], r['created_at']), r['created_at'])
    charges = auth_sessions.sql(conn, '''SELECT e.received_at, p.amount, p.mode FROM "BillingEvent" e JOIN "BillingPurchase" p ON p.id = e.purchase_id
                                         WHERE p.product = 'guru' AND e.kind = 'subscription.charged' AND p.refund_status = 'none' ''').fetchall()
    charged = {p for (p,) in auth_sessions.sql(conn, '''SELECT DISTINCT e.purchase_id FROM "BillingEvent" e WHERE e.kind = 'subscription.charged' ''').fetchall()}
    money = {'this_month': {'test': 0, 'live': 0}, 'last_month': {'test': 0, 'live': 0}}

    def add(when, amount, mode):
        bucket = 'this_month' if when >= this_month else 'last_month' if when >= last_month else None
        if bucket:
            money[bucket]['live' if mode == 'live' else 'test'] += int(amount)
    for c in charges:
        add(c['received_at'], c['amount'], c['mode'])
    for r in rows:   # a first payment confirmed without a charge event (verify flow)
        if r['id'] not in charged and r['refund_status'] == 'none':
            add(r['created_at'], r['amount'], r['mode'])
    return {**counts, 'renewals_next_7_days': renewals,
            'new_this_month': sum(1 for v in first.values() if v >= this_month),
            'cancelled_this_month': sum(1 for r in latest.values() if r['status'] == 'cancelled' and r['updated_at'] >= this_month),
            'money_paise': money, 'note': 'Gifts and free access are never counted as money.'}


# ── members with access ──────────────────────────────────────────────────────────────

ACCESS_LABELS = {'subscription': 'Subscription', 'free_access': 'Free access (admin)', 'tester': 'Tester (env)', 'free_for_all': 'Free for everyone'}


def _mask_phone(conn, uid):
    row = auth_sessions.sql(conn, 'SELECT phone FROM "Account" WHERE user_id = ?', (uid,)).fetchone()
    value = ''
    if row and row['phone']:
        try:
            import member_crypto
            value = member_crypto.open_quiet(row['phone'], '') or ''
        except Exception:   # noqa: BLE001
            value = ''
    digits = ''.join(ch for ch in str(value) if ch.isdigit())
    return (digits[-10:-8] + '••••' + digits[-2:]) if len(digits) >= 4 else None


def members(conn, query='', page=1, at=None, per_page=50):
    """Members who have Guru through a subscription, a gift or the env tester list (test mode)."""
    import billing_catalog as catalog
    import pay_service
    at = _now(at)
    ids = {r['user_id'] for r in auth_sessions.sql(conn, '''SELECT DISTINCT user_id FROM "BillingPurchase" WHERE product = 'guru' AND payment_status = 'captured' ''').fetchall()}
    try:
        ids |= {r['user_id'] for r in auth_sessions.sql(conn, 'SELECT DISTINCT user_id FROM "GuruAccessGrant"').fetchall()}
    except Exception as error:   # noqa: BLE001
        if not _missing_table(error):
            raise
    testers = pay_service.guru_testers() if catalog.mode() == 'test' else set()
    ids |= testers
    query = (query or '').strip().lower()
    if query:
        ids = {i for i in ids if query in i.lower()}
    out = []
    for uid in sorted(ids):
        user = db.fetch_one(conn, 'User', id=uid)
        if not user:
            continue
        gift = active_grant(conn, uid, at)
        sub = pay_service.subscription_state(conn, uid, at)
        if gift:
            how = 'free_access'
        elif uid in testers:
            how = 'tester'
        elif sub:
            how = 'subscription'
        else:
            how = 'free_access'          # a gift that has ended or was removed
        if not __import__('launch_controls').cleared(user.get('bgv_status')):
            status = 'verification pending'
        elif how == 'free_access':
            status = 'active' if gift else 'ended'
        elif how == 'tester':
            status = 'active'
        else:
            status = {'active': 'active', 'cancelled_active': 'cancelled', 'grace': 'grace', 'locked': 'locked'}.get(sub, sub)
        account = auth_sessions.sql(conn, 'SELECT locked_at FROM "Account" WHERE user_id = ?', (uid,)).fetchone()
        if account and account['locked_at'] is not None:
            status = 'locked'                      # the member account is locked by the owner
        usage_rows = auth_sessions.sql(conn, 'SELECT SUM(messages) AS n, MAX(last_at) AS last FROM "GuruUsageDay" WHERE user_id = ?', (uid,)).fetchone()
        out.append({'user_id': uid, 'phone': _mask_phone(conn, uid), 'access': how, 'access_label': ACCESS_LABELS[how], 'status': status,
                    'ends_at': gift['ends_at'] if gift else None, 'gift_active': bool(gift), 'last_used_at': usage_rows['last'] if usage_rows else None,
                    'messages': int(usage_rows['n'] or 0) if usage_rows else 0})
    start = (max(1, page) - 1) * per_page
    return {'rows': out[start:start + per_page], 'page': page, 'has_more': len(out) > start + per_page, 'total': len(out),
            'testers_env': len(testers)}


# ── status strip (no provider call) ──────────────────────────────────────────────────

def cache_razorpay(conn, result, actor, at=None):
    """Keep the last Razorpay Provider status check (labels and ok only) for the Guru page."""
    at = _now(at)
    slim = {'status': result.get('status'), 'checked_at': at,
            'items': [{'label': i.get('label'), 'ok': bool(i.get('ok')), 'detail': i.get('detail')} for i in result.get('items', [])]}
    try:
        with auth_sessions.transaction(conn):
            _write_setting(conn, RAZORPAY_CACHE_KEY, json.dumps(slim), actor, None, at)
    except Exception as error:   # noqa: BLE001 - the check result is still returned
        log.warning('razorpay status not cached: %s', type(error).__name__)
    return slim


def status_strip(conn):
    import os
    import billing_catalog as catalog
    row = setting(conn, RAZORPAY_CACHE_KEY)
    cached = json.loads(row['value']) if row else None
    items = {i['label']: i for i in (cached or {}).get('items', [])}
    subs = items.get('Subscriptions enabled')
    plan_set = bool(os.getenv('RAZORPAY_GURU_PLAN_ID') or os.getenv('RAZORPAY_GURU_TEST_PLAN_ID'))
    mode = catalog.mode()
    billing = 'live' if mode == 'live' else 'test' if mode == 'test' else mode
    guru_mode = access_mode(conn)
    import launch_controls
    if guru_mode == 'free_for_all':
        why = 'Guru is free for every verified member, so nobody needs to subscribe.'
        can = True
    elif mode not in catalog.CHECKOUT_MODES:
        why = 'Billing is off, so Guru is open without a subscription.'
        can = True
    elif not launch_controls.payments_enabled():
        why = 'New payments are paused.'
        can = False
    elif subs is None:
        why = 'Subscription availability is unknown. Review pending payments in Provider status.'
        can = None
    elif not subs['ok']:
        why = 'Members cannot subscribe: Subscriptions is off in the Razorpay account.'
        can = False
    elif not plan_set:
        why = 'Members cannot subscribe: RAZORPAY_GURU_PLAN_ID is not set.'
        can = False
    else:
        why = 'Members can subscribe.'
        can = True
    return {'subscriptions': None if subs is None else subs['ok'], 'subscriptions_detail': subs['detail'] if subs else None,
            'plan_set': plan_set, 'billing_mode': billing, 'guru_mode': guru_mode, 'can_subscribe': can, 'reason': why,
            'checked_at': (cached or {}).get('checked_at')}
