"""Push notifications through Firebase Cloud Messaging (HTTP v1), Android first.

What it does
- Devices: POST /api/v1/push/devices registers the caller's FCM token; DELETE removes it
  (sign-out, account deletion). A token is stored ENCRYPTED (Fernet, crypto_keys) under an HMAC id;
  the raw token is never logged, never returned, never sent to Sentry.
- Events: notify(conn, user_id, event) queues one ProviderJob per member and event. The job holds
  only the event code; the lock-screen text is a fixed sentence chosen here, with no names, places
  or private details ("You have a new match on DhaShu"). The member's notification choices
  (Settings › Notifications) decide whether anything is queued at all.
- Sending runs on the worker (provider_jobs, kind 'push_send'), never inside a request. 429/5xx
  are retried with the queue's back-off; an UNREGISTERED / invalid token is deleted.
- OAuth: a short-lived Google token from FIREBASE_SERVICE_ACCOUNT_JSON, signed RS256 with the
  already-installed `cryptography` package (no new dependency), cached until shortly before expiry.
- Off quietly: if FIREBASE_SERVICE_ACCOUNT_JSON is missing or invalid, push is off. Nothing is
  queued, nothing crashes, and status() says why (logged once at startup, without any secret).

Settings
    FIREBASE_SERVICE_ACCOUNT_JSON   the whole service-account JSON (Railway: Dream-Sim + bgv-worker)
    DHASHU_DATA_ENCRYPTION_KEY      Fernet key for stored tokens (falls back to
                                    SIGNZY_RECEIPT_ENCRYPTION_KEY, already set on Railway)
    DHASHU_PUSH_SEND_TIMEOUT        seconds per FCM call (default 10)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import db

log = logging.getLogger('dhashu.push')
SCOPE = 'https://www.googleapis.com/auth/firebase.messaging'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
SEND_URL = 'https://fcm.googleapis.com/v1/projects/{project}/messages:send'
PLATFORMS = ('android', 'ios')
JOB_KIND = 'push_send'

# event -> (notification choice that controls it, lock-screen title, body, deep link). Text has no
# names, places or private details: it is safe on a locked screen and in a shared notification shade.
EVENTS = {
    'new_match':          ('matches',      'DhaShu', 'You have a new match on DhaShu.', 'dhashu://week'),
    'mutual_interest':    ('matches',      'DhaShu', 'You and a match both said yes.', 'dhashu://week'),
    'partner_paid_date':  ('partner',      'DhaShu', 'Your match has paid their share. Your turn to open the next step.', 'dhashu://week'),
    'partner_paid_relationship': ('partner', 'DhaShu', 'Your partner has paid their share. Your turn to open the next step.', 'dhashu://home'),
    'partner_paid_engagement':   ('partner', 'DhaShu', 'Your partner has paid their share. Your turn to open the next step.', 'dhashu://home'),
    'shared_time':        ('dates',        'DhaShu', 'You have a shared time. Review your calendar together.', 'dhashu://week'),
    'date_proposed':      ('dates',        'DhaShu', 'Your date plan is ready to review and sign.', 'dhashu://plan'),
    'date_confirmed':     ('dates',        'DhaShu', 'Your date is confirmed.', 'dhashu://plan'),
    'date_changed':       ('dates',        'DhaShu', 'Your date plan has changed.', 'dhashu://plan'),
    'date_cancelled':     ('dates',        'DhaShu', 'A date was cancelled.', 'dhashu://week'),
    'verification_done':  ('verification', 'DhaShu', 'Your verification is complete.', 'dhashu://verify'),
    'verification_attention': ('verification', 'DhaShu', 'A verification step needs your attention.', 'dhashu://verify'),
    'guru_renewal_soon':  ('guru_billing', 'DhaShu', 'Your Guru subscription renews in 2 days.', 'dhashu://guru'),
    'guru_renewal_failed': ('guru_billing', 'DhaShu', 'Your previous Guru subscription did not renew. The guide is free.', 'dhashu://guru'),
    'partner_exit':       ('partner',      'DhaShu', 'There is an update about your match.', 'dhashu://home'),
    # guru-admin (owner, 2 Dec): a gift ended / the owner switched Guru back to paid. No amounts on the lock screen.
    'guru_free_ended':    ('guru_billing', 'DhaShu', 'Your free Guru access has ended.', 'dhashu://guru'),
    'guru_now_paid':      ('guru_billing', 'DhaShu', 'Guru is now a paid feature. Open Guru to see the plan.', 'dhashu://guru'),
}


class PushUnavailable(Exception):
    """Push is off (no or invalid Firebase settings, or no encryption key)."""


# ── settings ────────────────────────────────────────────────────────────────
def service_account() -> dict | None:
    raw = os.environ.get('FIREBASE_SERVICE_ACCOUNT_JSON', '').strip()
    if not raw:
        return None
    try:
        data = json.loads(raw if raw.startswith('{') else base64.b64decode(raw).decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None
    need = ('project_id', 'client_email', 'private_key', 'token_uri')
    if not isinstance(data, dict) or any(not isinstance(data.get(k), str) or not data.get(k) for k in need):
        return None
    if data.get('type') not in (None, 'service_account'):
        return None
    return data


def _cipher():
    import crypto_keys
    for name in ('DHASHU_DATA_ENCRYPTION_KEY', 'SIGNZY_RECEIPT_ENCRYPTION_KEY'):
        if os.environ.get(name, '').strip():
            return crypto_keys.cipher(name)
    return None


def status() -> dict:
    """Public, secret-free state for the startup log, Settings and the Provider status page."""
    account = service_account()
    if not os.environ.get('FIREBASE_SERVICE_ACCOUNT_JSON', '').strip():
        return {'enabled': False, 'reason': 'not_configured', 'message': 'Push is off: FIREBASE_SERVICE_ACCOUNT_JSON is not set.'}
    if not account:
        return {'enabled': False, 'reason': 'invalid_settings', 'message': 'Push is off: FIREBASE_SERVICE_ACCOUNT_JSON is not a valid service-account JSON.'}
    if _cipher() is None:
        return {'enabled': False, 'reason': 'no_encryption_key', 'message': 'Push is off: set DHASHU_DATA_ENCRYPTION_KEY so device tokens can be stored encrypted.'}
    return {'enabled': True, 'reason': 'ok', 'project': account['project_id'], 'message': 'Push is on.'}


def enabled() -> bool:
    return status()['enabled']


def log_startup() -> None:
    state = status()
    (log.info if state['enabled'] else log.warning)('push: %s', state['message'])


# ── devices ─────────────────────────────────────────────────────────────────
def device_id(token: str) -> str:
    secret = (os.environ.get('SECRET_KEY') or 'dhashu-push').encode()
    return 'pd_' + hmac.new(secret, ('push:' + token).encode(), hashlib.sha256).hexdigest()[:40]


def _valid_token(token) -> bool:
    return isinstance(token, str) and 20 <= len(token) <= 4096 and all(c.isalnum() or c in ':-_.' for c in token)


def masked(user_id) -> str:
    """push 6d: a member id for logs, e.g. su_9...19 (never the whole id, never a token)."""
    text = str(user_id or '')
    return text[:4] + '...' + text[-2:] if len(text) > 8 else '***'


DECLINE_REASONS = {'denied', 'not_now', 'error', 'unavailable'}


def register(conn, user_id: str, token, platform) -> dict:
    """The caller's phone. The same token registered by another member moves to the caller (one
    phone, one member at a time), so a signed-out member never gets the next member's pushes."""
    from api_contract import ApiError
    if not _valid_token(token):
        log.warning('push device refused member=%s reason=invalid_token', masked(user_id))
        raise ApiError('validation_error', 'This device could not be registered for notifications.', 400)
    if platform not in PLATFORMS:
        log.warning('push device refused member=%s reason=invalid_platform', masked(user_id))
        raise ApiError('validation_error', 'Choose android or ios.', 400)
    cipher = _cipher()
    if cipher is None or not service_account():
        log.warning('push device refused member=%s reason=%s', masked(user_id), status()['reason'])
        return {'registered': False, 'push': status()['reason']}
    did = device_id(token)
    now = int(time.time())
    sealed = cipher.encrypt(token.encode()).decode('ascii')
    import auth_sessions
    with auth_sessions.transaction(conn):
        existing = db.fetch_one(conn, 'PushDevice', id=did)   # only for the log line below
        # 4 Dec (Sentry UniqueViolation PushDevice_pkey): app launch and resume can register the
        # same phone at once; both read "no row" and both INSERTed. One upsert instead: the
        # second write updates the first. created_at stays from the first insert.
        auth_sessions.sql(conn, 'INSERT INTO "PushDevice" (id,user_id,protected_token,platform,created_at,last_seen_at) VALUES (?,?,?,?,?,?) '
                                'ON CONFLICT (id) DO UPDATE SET user_id=excluded.user_id, protected_token=excluded.protected_token, '
                                'platform=excluded.platform, last_seen_at=excluded.last_seen_at',
                          (did, user_id, sealed, platform, now, now))
        _set_choice(conn, user_id, None)
    # push 6d: one line per save, so the logs show registration working (no token, masked member id).
    log.info('push device saved member=%s platform=%s %s', masked(user_id), platform, 'refreshed' if existing else 'new')
    return {'registered': True, 'push': 'ok'}


def _set_choice(conn, user_id, reason):
    """The phone's last refusal (denied / not now / error), for the admin's "Push: off (reason)".
    Caller holds the transaction. None clears it once a token is saved."""
    import auth_sessions
    row = auth_sessions.sql(conn, 'SELECT stats_json FROM "User" WHERE id=?', (user_id,)).fetchone()
    if not row:
        return
    stats = json.loads(row['stats_json'] or '{}')
    if reason is None and 'push_choice' not in stats:
        return
    if reason is None:
        stats.pop('push_choice', None)
    else:
        stats['push_choice'] = {'reason': reason, 'at': int(time.time())}
    auth_sessions.sql(conn, 'UPDATE "User" SET stats_json=? WHERE id=?', (json.dumps(stats, ensure_ascii=False), user_id))


def declined(conn, user_id: str, reason) -> dict:
    """push 6d: the app reports that this phone did not turn push on (no token involved)."""
    from api_contract import ApiError
    if reason not in DECLINE_REASONS:
        raise ApiError('validation_error', 'Unknown notification choice.', 400)
    import auth_sessions
    with auth_sessions.transaction(conn):
        _set_choice(conn, user_id, reason)
    log.info('push device refused member=%s reason=%s', masked(user_id), reason)
    return {'recorded': True}


def admin_line(conn, user_id: str) -> str:
    """push 6d: "Push: on (Android)" / "Push: off (reason)" for the admin member page."""
    names = {'android': 'Android', 'ios': 'iPhone'}
    state = status()
    if not state['enabled']:
        return 'off (push is not set up on the server: ' + state['reason'].replace('_', ' ') + ')'
    platforms = sorted({names.get(r['platform'], r['platform']) for r in devices(conn, user_id)})
    if platforms:
        return 'on (' + ', '.join(platforms) + ')'
    row = db.fetch_one(conn, 'User', id=user_id)
    choice = (json.loads((row or {}).get('stats_json') or '{}').get('push_choice') or {}).get('reason')
    reasons = {'denied': 'notifications blocked on the phone', 'not_now': 'member chose Not now',
               'error': 'the phone could not register', 'unavailable': 'not using the phone app'}
    return 'off (' + reasons.get(choice, 'phone not registered yet') + ')'



def unregister(conn, user_id: str, token=None) -> dict:
    """Sign-out (this phone) or account deletion (every phone of the member). Only the caller's own rows."""
    import auth_sessions
    with auth_sessions.transaction(conn):
        if token is None:
            removed = auth_sessions.sql(conn, 'DELETE FROM "PushDevice" WHERE user_id=?', (user_id,)).rowcount
        else:
            if not _valid_token(token):
                return {'removed': 0}
            removed = auth_sessions.sql(conn, 'DELETE FROM "PushDevice" WHERE id=? AND user_id=?', (device_id(token), user_id)).rowcount
    log.info('push device removed member=%s count=%s', masked(user_id), max(0, removed or 0))
    return {'removed': max(0, removed or 0)}


def devices(conn, user_id: str) -> list[dict]:
    return [r for r in db.fetch_all(conn, 'PushDevice', user_id=user_id)]


# ── events ──────────────────────────────────────────────────────────────────
def wants(conn, user_id: str, event: str) -> bool:
    import member_support
    choice = EVENTS[event][0]
    return bool(member_support.get_notifications(conn, user_id)['preferences'].get(choice, True))


def retired_guru_event(event):
    import launch_controls
    return launch_controls.GUIDED_GURU and event in ('guru_free_ended', 'guru_now_paid')


def _job_key(user_id: str, event: str, ref: str) -> str:
    return 'push:' + hashlib.sha256(f'{user_id}|{event}|{ref}'.encode()).hexdigest()[:48]


def notify(conn, user_id: str, event: str, ref: str = '') -> str | None:
    """Queue one push for this member and event (deduplicated per event + ref). Quietly does nothing
    when push is off, the member has no device, or their notification choice is off."""
    if retired_guru_event(event):
        return None
    if event not in EVENTS:
        raise ValueError('Unknown push event')
    try:
        if not enabled() or not devices(conn, user_id) or not wants(conn, user_id, event):
            return None
        import provider_jobs
        _register_job()
        return provider_jobs.enqueue(conn, JOB_KIND, user_id, event, _job_key(user_id, event, ref or uuid.uuid4().hex))
    except Exception as error:      # a push must never break the action that caused it
        log.warning('push: could not queue event=%s code=%s', event, type(error).__name__)
        return None


# ── sending (worker) ────────────────────────────────────────────────────────
_token_cache = {'value': None, 'expires': 0}
_token_lock = threading.Lock()


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def _signed_assertion(account: dict, now: int) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    header = {'alg': 'RS256', 'typ': 'JWT'}
    claims = {'iss': account['client_email'], 'scope': SCOPE, 'aud': account.get('token_uri') or TOKEN_URL, 'iat': now, 'exp': now + 3600}
    unsigned = _b64(json.dumps(header, separators=(',', ':')).encode()) + '.' + _b64(json.dumps(claims, separators=(',', ':')).encode())
    key = serialization.load_pem_private_key(account['private_key'].encode(), password=None)
    signature = key.sign(unsigned.encode('ascii'), padding.PKCS1v15(), hashes.SHA256())
    return unsigned + '.' + _b64(signature)


def _post(url: str, body: bytes, headers: dict, timeout: float):
    request = urllib.request.Request(url, data=body, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:      # nosec B310
            return response.status, json.loads(response.read() or b'{}')
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read() or b'{}')
        except ValueError:
            return error.code, {}


def access_token(force: bool = False) -> str:
    account = service_account()
    if not account:
        raise PushUnavailable('not_configured')
    with _token_lock:
        now = int(time.time())
        if not force and _token_cache['value'] and _token_cache['expires'] - 120 > now:
            return _token_cache['value']
        body = urllib.parse.urlencode({'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer',
                                       'assertion': _signed_assertion(account, now)}).encode()
        status_code, data = _post(account.get('token_uri') or TOKEN_URL, body, {'Content-Type': 'application/x-www-form-urlencoded'}, _timeout())
        if status_code != 200 or not data.get('access_token'):
            raise PushUnavailable(f'oauth_{status_code}')
        _token_cache.update(value=data['access_token'], expires=now + int(data.get('expires_in', 3600)))
        return _token_cache['value']


def _timeout() -> float:
    try:
        return max(2.0, min(30.0, float(os.environ.get('DHASHU_PUSH_SEND_TIMEOUT', '10'))))
    except ValueError:
        return 10.0


class RetryLater(Exception):
    """FCM asked us to try again (429 / 5xx / network): the job queue backs off."""


def message(event: str, token: str) -> dict:
    _, title, body, link = EVENTS[event]
    return {'message': {'token': token, 'notification': {'title': title, 'body': body},
                        'data': {'link': link, 'event': event},
                        'android': {'priority': 'high', 'notification': {'channel_id': 'dhashu_updates', 'sound': 'default'}},
                        'apns': {'payload': {'aps': {'sound': 'default'}}}}}


def send_to_device(conn, row: dict, event: str) -> str:
    """'sent' | 'removed' (invalid token, deleted) | raises RetryLater."""
    cipher = _cipher()
    if cipher is None:
        raise PushUnavailable('no_encryption_key')
    token = cipher.decrypt(row['protected_token'].encode('ascii')).decode()
    account = service_account()
    url = SEND_URL.format(project=account['project_id'])
    body = json.dumps(message(event, token)).encode()
    for attempt in (1, 2):
        headers = {'Authorization': 'Bearer ' + access_token(force=attempt == 2), 'Content-Type': 'application/json'}
        try:
            code, data = _post(url, body, headers, _timeout())
        except (urllib.error.URLError, TimeoutError, OSError):
            raise RetryLater('network') from None
        if code == 200:
            return 'sent'
        if code == 401 and attempt == 1:
            continue                                            # token expired early: one fresh token
        detail = json.dumps(data.get('error', {}))
        if code == 404 or 'UNREGISTERED' in detail or (code == 400 and ('INVALID_ARGUMENT' in detail and 'token' in detail.lower())):
            import auth_sessions
            auth_sessions.sql(conn, 'DELETE FROM "PushDevice" WHERE id=?', (row['id'],))
            return 'removed'
        if code == 429 or code >= 500:
            raise RetryLater(f'fcm_{code}')
        raise PushUnavailable(f'fcm_{code}')
    raise RetryLater('fcm_401')


def _match_still_visible(conn, job: dict) -> bool:
    """new_match only: is the card this push was queued for still there? Lock-in deletes or hides
    cards and a pass (by either member) ends them. The job stores no match id, so the card is found by its key."""
    import week_service
    uid = job['user_id']
    row = next((m for m in db.fetch_all(conn, 'Match', user_id=uid)
                if _job_key(uid, 'new_match', m['id']) == job['idempotency_key']), None)
    if row is None or row['action'] == 'pass' or not week_service.visible_matches(conn, uid, [row]):
        return False
    their = db.fetch_one(conn, 'Match', user_id=row['candidate_id'], candidate_id=uid, week=row['week'])
    return not (their and their['action'] == 'pass')


def run_job(conn, job: dict) -> None:
    event = job['ref']
    if event not in EVENTS or retired_guru_event(event) or not enabled():
        return
    if not wants(conn, job['user_id'], event):                 # the choice changed since it was queued
        return
    if event == 'new_match' and not _match_still_visible(conn, job):   # hidden or declined since: done, no retry
        return
    retry = False
    for row in devices(conn, job['user_id']):
        try:
            send_to_device(conn, row, event)
        except RetryLater as error:
            retry = True
            _report(str(error))
        except PushUnavailable as error:
            _report(str(error))
    conn.commit()
    if retry:
        raise RetryLater('retry')                               # the queue backs off and tries again


def _report(code: str) -> None:
    log.warning('push: send problem code=%s', code)
    try:
        import sentry_sdk
        sentry_sdk.capture_message('push_send_failed', level='warning', tags={'push_code': code})   # the code only
    except Exception:
        pass


_registered = False


def _register_job() -> None:
    global _registered
    import provider_jobs
    if JOB_KIND not in provider_jobs.HANDLERS:
        provider_jobs.register_kind(JOB_KIND, run_job, max_attempts=4, lease=60)
    _registered = True


# ── periodic (worker) ───────────────────────────────────────────────────────
RENEWAL_NOTICE_SECONDS = 2 * 86400


def guru_renewal_reminders(conn, at: int | None = None) -> int:
    """Worker sweep: "Your Guru subscription renews in 2 days", once per paid month per member
    (deduplicated on the purchase and its paid_until). Never for a cancelled subscription."""
    if not enabled():
        return 0
    at = at or int(time.time())
    sent = 0
    try:   # guru-admin: "Your free Guru access has ended", once per gift (worker sweep)
        import guru_admin
        sent += guru_admin.sweep_ended(conn, at)
    except Exception as error:   # noqa: BLE001 - never stops the renewal reminders
        log.warning('guru free-access sweep failed: %s', type(error).__name__)
    for row in db.fetch_all(conn, 'BillingPurchase', product='guru'):
        paid_until = row.get('paid_until') or 0
        if (row.get('payment_status') != 'captured' or row.get('refund_status') != 'none' or row.get('status') == 'cancelled'
                or row.get('cancel_requested') or not (at < paid_until <= at + RENEWAL_NOTICE_SECONDS)):
            continue
        if notify(conn, row['user_id'], 'guru_renewal_soon', f"{row['id']}:{paid_until}"):
            sent += 1
    conn.commit()
    return sent


_register_job()   # the worker imports this module, which registers the push_send job kind




# ── routes ──────────────────────────────────────────────────────────────────
def register_routes(api, get_db):
    """POST /api/v1/push/devices (register) and /push/devices/remove: the caller's own phone only."""
    from flask import g, jsonify, request
    from api_contract import ApiError, json_object
    import auth_sessions

    def actor():
        user = getattr(g, 'api_user', None)
        if not user:
            raise ApiError('authentication_required', 'Sign in to continue.', 401)
        return user['user_id']

    @api.post('/push/devices')
    def push_device_register():
        uid = actor(); request.max_content_length = 8192
        body = json_object(required={'token', 'platform'})
        if not auth_sessions.throttle(get_db(), ['push-register:' + uid], 20, 3600):
            raise ApiError('rate_limited', 'Please try again later.', 429)
        return jsonify(register(get_db(), uid, body['token'], body['platform']))

    @api.post('/push/devices/remove')
    def push_device_remove():
        uid = actor(); request.max_content_length = 8192
        body = json_object(optional={'token'})
        return jsonify(unregister(get_db(), uid, body.get('token')))

    @api.post('/push/devices/declined')
    def push_device_declined():
        uid = actor(); request.max_content_length = 1024
        body = json_object(required={'reason'})
        if not auth_sessions.throttle(get_db(), ['push-declined:' + uid], 20, 3600):
            raise ApiError('rate_limited', 'Please try again later.', 429)
        return jsonify(declined(get_db(), uid, body['reason']))

    @api.get('/push/devices/status')
    def push_device_status():
        uid = actor()
        state = status()
        return jsonify({'enabled': state['enabled'], 'reason': state['reason'], 'devices': len(devices(get_db(), uid))})


# ── owner's test push (admin › Provider status) ─────────────────────────────
TEST_TEXT = 'This is a test notification from DhaShu.'


def send_test(conn, owner_member_id: str) -> dict:
    """The owner's own phone(s) only (DHASHU_OWNER_MEMBER_ID). Sent at once (an owner action, not a
    member request); the text is fixed and harmless. Returns counts only."""
    if not enabled():
        return {'result': 'off', 'detail': status()['message']}
    rows = devices(conn, owner_member_id)
    if not rows:
        return {'result': 'no_device', 'detail': 'Your phone is not registered yet: open the DhaShu app, sign in and allow notifications.'}
    cipher = _cipher(); account = service_account(); sent = removed = failed = 0
    for row in rows:
        token = cipher.decrypt(row['protected_token'].encode('ascii')).decode()
        body = {'message': {'token': token, 'notification': {'title': 'DhaShu', 'body': TEST_TEXT}, 'data': {'link': 'dhashu://settings', 'event': 'owner_test'},
                            'android': {'priority': 'high', 'notification': {'channel_id': 'dhashu_updates', 'sound': 'default'}},
                            'apns': {'payload': {'aps': {'sound': 'default'}}}}}
        try:
            code, data = _post(SEND_URL.format(project=account['project_id']), json.dumps(body).encode(),
                               {'Authorization': 'Bearer ' + access_token(), 'Content-Type': 'application/json'}, _timeout())
        except Exception:
            failed += 1; continue
        if code == 200:
            sent += 1
        elif code == 404 or 'UNREGISTERED' in json.dumps(data):
            import auth_sessions
            auth_sessions.sql(conn, 'DELETE FROM "PushDevice" WHERE id=?', (row['id'],)); removed += 1
        else:
            failed += 1
    conn.commit()
    return {'result': 'sent' if sent else 'failed', 'sent': sent, 'removed': removed, 'failed': failed,
            'detail': f'Sent to {sent} phone(s).' if sent else 'Nothing was delivered. Check Firebase on this page.'}
