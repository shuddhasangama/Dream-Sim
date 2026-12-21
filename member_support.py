"""e2e-flow 8, 11, 16: small member-facing support features for the mobile app.

GET/PUT /api/v1/settings/notifications   the member's notification choices (stored now;
                                         real push needs Firebase on the client, off by
                                         default: docs/PUSH.md)
POST    /api/v1/support/reports          "Report a problem": a typed message only (no
                                         screenshots, no logs), rate limited, listed for the
                                         owner in the admin dashboard (owner only, audited)
app_config()                             the public, cacheable app config served by
                                         static_lists (GET /api/v1/catalog/app-config):
                                         minimum app version (off when unset), store and
                                         policy links

Nothing here changes matching, verification, payments, journey or deletion rules.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid

import auth_sessions
import db
from api_contract import ApiError

# ── notification preferences ────────────────────────────────────────────────
# forms 14: 'guru_billing' (Guru renewal and grace-period reminders, shown on the phone as
# local notifications). 'dates' also drives the local date reminders.
NOTIFICATION_KINDS = ('matches', 'dates', 'partner', 'verification', 'guru_billing', 'news')
# Fix 4: every kind is ON by default for every member; a member turns any of them off in Settings (a saved
# choice always wins over the default).
DEFAULT_NOTIFICATIONS = {'matches': True, 'dates': True, 'partner': True, 'verification': True, 'guru_billing': True, 'news': True}


def push_enabled() -> bool:
    """Real push delivery (FCM) is off until the client is set up with Firebase."""
    return os.getenv('DHASHU_PUSH_ENABLED', '').strip().lower() in {'1', 'true', 'yes'}


def get_notifications(conn, user_id: str) -> dict:
    row = db.fetch_one(conn, 'NotificationPreference', user_id=user_id)
    stored = db.load_json_field(row['prefs_json'], {}) if row else {}
    prefs = {k: bool(stored.get(k, DEFAULT_NOTIFICATIONS[k])) for k in NOTIFICATION_KINDS}
    return {'preferences': prefs, 'push_enabled': push_enabled()}


def put_notifications(conn, user_id: str, body) -> dict:
    if not isinstance(body, dict) or set(body) != {'preferences'} or not isinstance(body['preferences'], dict):
        raise ApiError('validation_error', 'Send your notification choices.', 400)
    prefs = body['preferences']
    if set(prefs) - set(NOTIFICATION_KINDS) or not all(isinstance(v, bool) for v in prefs.values()):
        raise ApiError('validation_error', 'Choose on or off for each notification.', 400)
    merged = {**get_notifications(conn, user_id)['preferences'], **prefs}
    stamp = int(time.time())
    with auth_sessions.transaction(conn):
        if db.fetch_one(conn, 'NotificationPreference', user_id=user_id):
            auth_sessions.sql(conn, 'UPDATE "NotificationPreference" SET prefs_json = ?, updated_at = ? WHERE user_id = ?',
                         (json.dumps(merged, sort_keys=True), stamp, user_id))
        else:
            db.insert_row(conn, 'NotificationPreference', {'user_id': user_id, 'prefs_json': json.dumps(merged, sort_keys=True), 'updated_at': stamp})
    return get_notifications(conn, user_id)   # the stored copy, so the app can confirm it


# ── problem reports ─────────────────────────────────────────────────────────
REPORT_CATEGORIES = ('bug', 'display', 'account', 'payment', 'safety', 'other')
REPORT_MIN, REPORT_MAX = 10, 1000
REPORTS_PER_DAY = 5
CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
VERSION = re.compile(r'^[0-9]{1,4}(\.[0-9]{1,4}){0,3}$')


def clean_report(body) -> dict:
    """Checks a report before anything is stored or counted against the daily limit."""
    if not isinstance(body, dict) or not {'category', 'message'} <= set(body) or set(body) - {'category', 'message', 'app_version'}:
        raise ApiError('validation_error', 'Choose a topic and describe the problem.', 400)
    category, message = body['category'], body['message']
    if category not in REPORT_CATEGORIES:
        raise ApiError('validation_error', 'Choose what the problem is about.', 400)
    if not isinstance(message, str):
        raise ApiError('validation_error', 'Describe the problem in your own words.', 400)
    text = CONTROL.sub('', message).strip()
    if len(text) < REPORT_MIN:
        raise ApiError('validation_error', f'Tell us a little more (at least {REPORT_MIN} characters).', 400)
    if len(text) > REPORT_MAX:
        raise ApiError('validation_error', f'Please keep it under {REPORT_MAX} characters.', 400)
    version = body.get('app_version') or ''
    if not isinstance(version, str) or (version and not VERSION.match(version)):
        version = ''
    return {'category': category, 'message': text, 'app_version': version or None}


def create_report(conn, user_id: str, body) -> dict:
    clean = clean_report(body)
    rid = 'pr_' + uuid.uuid4().hex[:20]
    with auth_sessions.transaction(conn):
        db.insert_row(conn, 'ProblemReport', {'id': rid, 'user_id': user_id, **clean, 'status': 'new', 'created_at': int(time.time())})
    return {'received': True, 'id': rid}


def report_listing(conn, limit: int = 200) -> list[dict]:
    """Owner view: newest first. The member is shown by an opaque id, never phone or email."""
    rows = auth_sessions.sql(conn, 'SELECT id, user_id, category, message, app_version, status, created_at FROM "ProblemReport" '
                        'ORDER BY created_at DESC LIMIT ?', (int(limit),)).fetchall()
    out = []
    for r in rows:
        import member_crypto
        item = dict(r)
        item['message'] = member_crypto.open_quiet(item['message'], '[Encrypted report unavailable: check encryption keys]')
        safety = db.fetch_one(conn, 'MemberSafetyAction', id=item['id'])
        if safety:
            item['safety'] = {k: safety[k] for k in ('target_user_id', 'context', 'context_id', 'action', 'reason')}
            item['safety']['reporter_user_id'] = item['user_id']
        item['member'] = 'member-' + str(item.pop('user_id'))[-6:]
        out.append(item)
    return out


# ── public app config (version check, links) ────────────────────────────────
def _version(name: str):
    value = os.getenv(name, '').strip()
    return value if VERSION.match(value) else None


def _https(name: str, default=None):
    value = os.getenv(name, '').strip()
    return value if value.startswith('https://') and len(value) <= 300 else default


def app_config() -> dict:
    import launch_controls
    import brand
    import public_pages
    origin = os.getenv('AUTH_PUBLIC_ORIGIN', '').rstrip('/')
    return {
        'min_version': _version('DHASHU_MIN_APP_VERSION'),         # unset = no update screen
        'latest_version': _version('DHASHU_LATEST_APP_VERSION'),
        'store_url_android': _https('DHASHU_STORE_URL_ANDROID', 'https://play.google.com/store/apps/details?id=com.dhashu.app'),
        'store_url_ios': _https('DHASHU_STORE_URL_IOS'),
        # dec3 phone fixes O2: DHASHU_PRIVACY_URL, else <AUTH_PUBLIC_ORIGIN>/privacy (https only); Terms only when set.
        'privacy_url': public_pages.privacy_url(),
        'terms_url': public_pages.terms_url(),
        'support_email': brand.SUPPORT_EMAIL,
        'verification_required': not launch_controls.checks_skipped(),      # off: the app must not promise verified members
        'delete_account_url': (origin + '/delete-account') if origin.startswith('https://') else None,
    }


def register(api, get_db):
    from flask import g, jsonify, request

    import abuse_guard

    def body():
        if not request.is_json:
            raise ApiError('unsupported_media_type', 'Use application/json.', 415)
        return request.get_json(silent=True)

    @api.get('/settings/notifications')
    def notification_settings():
        return jsonify(get_notifications(get_db(), g.api_user['user_id']))

    @api.put('/settings/notifications')
    def notification_settings_update():
        return jsonify(put_notifications(get_db(), g.api_user['user_id'], body()))

    @api.post('/support/reports')
    def problem_report():
        uid = g.api_user['user_id']
        # Every attempt from a device counts (abuse); only accepted reports count per member.
        if not auth_sessions.throttle(get_db(), ['report:client:' + abuse_guard.client_key()], 20, 3600):
            abuse_guard.event('rate_limited', scope='problem_report')
            raise ApiError('rate_limited', 'Too many attempts. Please wait 60 minutes and try again.', 429)
        payload = body()
        clean_report(payload)
        if not auth_sessions.throttle(get_db(), ['report:user:' + auth_sessions.digest('user:' + uid)], REPORTS_PER_DAY, 86400):
            abuse_guard.event('rate_limited', scope='problem_report')
            raise ApiError('rate_limited', 'You have sent several reports today. Please wait 24 hours before sending another.', 429)
        return jsonify(create_report(get_db(), uid, payload))
