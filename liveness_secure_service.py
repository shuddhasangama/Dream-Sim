import signzy_guard
"""Owner-bound hosted capture. Redirect/return never establishes identity."""
import launch_controls
import os
import secrets
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit
import auth_sessions
import db
from api_contract import ApiError
from bgv_app import Protection
from signzy.client import Client, Config
from signzy import runtime
from signzy.document_photo import reference
from signzy.liveness_secure_create import session

VERSION = 'hosted-liveness-aadhaar-v1'
CONSENT = ('I agree to Signzy capturing my live selfie and comparing it with my Aadhaar portrait. '
           'Signzy retention for this sandbox test is six months. DhaShu stores encrypted results and may '
           'offer this selfie for avatar generation only with my separate OpenAI consent. One capture link '
           'is created per account. This sandbox check does not approve my account.')
HOST = 'liveliness-preproduction.signzy.app'
LIVE_HOST = 'liveliness.signzy.app'


def consent_version():
    return VERSION + '-production' if runtime.production() else VERSION


def consent_text():
    if not runtime.production():
        return CONSENT
    return ('I agree to Signzy capturing my live selfie and comparing it with my Aadhaar portrait for identity verification. '
            'DhaShu requests six months of retention at Signzy and stores encrypted results. '
            'Using this selfie for avatar generation requires separate consent.')

MESSAGES = {'not_started': 'Verify your live face against Aadhaar.', 'queued_create': 'Preparing your capture link.',
    'creating': 'Preparing your capture link.', 'awaiting_capture': 'Complete capture on Signzy, then return here.',
    'queued_get': 'Checking your capture result.', 'retrieving': 'Checking your capture result.',
    'pending': 'Capture is not complete yet. Finish on Signzy before checking again.',
    'matched': 'Liveness and Aadhaar face match passed.', 'not_matched': 'One or more face checks did not pass.',
    'unknown': 'We are double-checking this with our partner. You do not need to do anything.',
    'expired': "The face check link expired. Try again.", 'deleted': 'Private face evidence removed.',
    'reset': 'Our team has reopened this step. Start a new face check when you are ready.',
    'abandoned': "The face check wasn't finished. Try again.", 'failed': "The face check could not finish. Try again."}

# dec3 phone fixes (owner, 3 Dec, A4 + A5).
# A4: an ordinary failed / abandoned / expired session is member-scoped: state 'abandoned' / 'failed' / 'expired',
#     never 'unknown' (which is "our team checks it" and was listed in the admin as "stuck: can be reset"). The
#     member's Try again creates a FRESH Signzy session (new flow id, new token); the same daily allowance as a
#     "did not match" retry applies (RETRY_LIMIT per RETRY_WINDOW), so a tap loop can never burn credits.
#     'unknown' stays only for an outcome we really cannot know (no answer to a create, a session-binding mismatch).
# A5: root cause of the slow "Matching your face with Aadhaar": (1) the result fetch only ran in the worker
#     loop (5 s idle, and the same iteration also runs background-check calls of up to 45 s); (2) Signzy often
#     answers "capture not completed" for the first seconds after the member returns, which parked the session
#     in 'pending' with a ONE-MINUTE cooldown and NO automatic re-fetch: the member had to tap again; (3) during a
#     Signzy pause the job sat in 'queued_get' showing "Matching..." with a manual-only resume. Now the fetch runs
#     inline right after the member returns (and the create right after consent), 'pending' is re-fetched by
#     itself after POLL_GAP seconds (still at most MAX_FETCHES result fetches per session, as before), a pause
#     says so and continues automatically, and the view carries started_at / expected_seconds / timed_out.
RESTARTABLE = ('reset', 'expired', 'abandoned', 'failed')
CHECKING = ('queued_get', 'retrieving', 'pending')
MAX_FETCHES = 3
POLL_GAP = 15                 # seconds between automatic result fetches (was a 60 s cooldown and a member tap)
EXPECTED_SECONDS = 60         # "Usually under a minute"
CHECK_TIMEOUT_SECONDS = 180   # after this the member is offered Try again (a fresh session)


def inline_enabled():
    """Run the provider call inside the member's request (fast) as well as in the worker (fallback).
    DHASHU_LIVENESS_INLINE=0 turns it off (the test suite does, so route tests never reach a provider)."""
    return os.getenv('DHASHU_LIVENESS_INLINE', '1') == '1'


def inline_client(config):
    return Client(config, timeout=20)


def run_inline(conn, uid):
    """One worker step for this member only, right now. Never raises: the worker remains the fallback."""
    if not inline_enabled():
        return False
    try:
        return work_one(conn, inline_client, uid=uid)
    except Exception as error:   # noqa: BLE001
        import logging
        logging.getLogger('dhashu.liveness').warning('Inline face step skipped: %s', type(error).__name__)
        return False


def _session(r):
    return Protection().open(r['protected_session']) if r and r.get('protected_session') else {}


def check_started_at(r):
    return _session(r).get('check_started_at') if r and r['state'] in CHECKING else None


def timed_out(r, now=None):
    started = check_started_at(r)
    if not started:
        return False
    now = now or datetime.now(timezone.utc)
    return (now - datetime.fromisoformat(started)).total_seconds() >= CHECK_TIMEOUT_SECONDS


def restartable(r):
    return bool(r) and (r['state'] in RESTARTABLE or (r['state'] in ('queued_get', 'pending') and timed_out(r)))


# payments-verify B5 (owner decision): after a face mismatch the member may try again, up to
# RETRY_LIMIT new captures per rolling RETRY_WINDOW, after reading the tips. Fraud protection
# stays: the SAME Aadhaar reference photo is used, a new provider session is created each
# time (never a replayed one), only a "did not match" result can be retried (an unknown or
# expired outcome goes to support), and every earlier result is kept, encrypted.
RETRY_LIMIT = 3
RETRY_WINDOW = timedelta(hours=24)
TIPS = ['Find good, even light; face a window or a lamp.', 'Hold the phone at eye level.',
        'Remove glasses, a mask, a cap or anything covering your face.', 'Keep still and follow the on-screen prompts.']


def retry_state(r, now=None):
    """(retries_left, retry_after ISO or None) for a LivenessSession row."""
    now = now or datetime.now(timezone.utc)
    start = r.get('retry_window_start') if r else None
    if not start or now - datetime.fromisoformat(start) >= RETRY_WINDOW:
        return RETRY_LIMIT, None
    used = r.get('retry_count') or 0
    left = max(0, RETRY_LIMIT - used)
    return left, (None if left else (datetime.fromisoformat(start) + RETRY_WINDOW).isoformat())


def stamp():
    return datetime.now(timezone.utc).isoformat()


def enabled():
    return launch_controls.bgv_enabled() and os.getenv('DHASHU_LIVENESS_SECURE_ENABLED') == '1' and (runtime.environment() == 'preproduction' or runtime.full_flow_ready())


def row(conn, uid):
    record = db.fetch_one(conn, 'LivenessSession', id=uid)
    if record and db.fetch_one(conn, 'DigiLockerSession', id=record['digilocker_session_id'],
                               user_id=uid, environment=runtime.environment()):
        return record
    return None


def view(conn, uid):
    import face_match_service
    r = row(conn, uid)
    _, source = face_match_service.sources(conn, uid)
    state = r['state'] if r else 'not_started'
    result = Protection().open(r['protected_result']) if r and r.get('protected_result') else {}
    summary = result.get('summary', {})
    if enabled() and state not in ('matched', 'not_matched', 'deleted'):
        summary={**summary,**signzy_guard.public_pause(conn,Config.from_env(),'liveness_secure_data' if state in CHECKING else 'liveness_secure_create')}
    can_complete = bool(r and state in ('awaiting_capture', 'pending') and r['fetch_count'] < 3
        and r['next_fetch_at'] <= stamp() and r['capture_until'] > stamp())
    retries_left, retry_after = retry_state(r)
    paused = bool(summary.get('provider_paused'))
    late = timed_out(r) and not paused
    restart_ok = enabled() and bool(source) and not paused and (not r or state == 'reset' or (restartable(r) and retries_left > 0))
    url = None
    if r and state in ('awaiting_capture', 'pending') and r.get('protected_session') and r['capture_until'] > stamp():
        url = Protection().open(r['protected_session'])['url']
    return {'enabled': enabled(), 'operation': 'liveness_secure', 'provider': 'signzy', 'sandbox': not runtime.production(),
        'state': state, 'session_id': r['flow_id'] if r else None, 'message': summary.get('user_message') or MESSAGES.get(state, 'Check status.'),
        'checked_at': r['updated_at'] if r and state in ('matched', 'not_matched') else None,
        'reference_ready': bool(source), 'can_request': restart_ok and (not r or restartable(r)),
        'can_complete': enabled() and can_complete, 'capture_url': url, 'consent_version': consent_version(), 'consent_text': consent_text(),
        'threshold': .6, 'liveness': 'passed' if summary.get('liveness_passed') is True else 'failed' if summary.get('liveness_passed') is False else 'pending',
        'face_match_passed': summary.get('face_match_passed'), 'match_percentage': summary.get('match_percentage'),
        'combined_passed': summary.get('combined_passed'), 'additional_checks_passed': summary.get('additional_checks_passed'),
        'automatic_verification': False,
        'can_retry': enabled() and state == 'not_matched' and retries_left > 0 and not summary.get('provider_paused'),
        'retries_left': retries_left if state == 'not_matched' else None, 'retry_after': retry_after if state == 'not_matched' else None,
        'retry_limit': RETRY_LIMIT, 'tips': TIPS,
        **member_view(r, state, summary, paused, late, restart_ok, retries_left, retry_after)}


def member_view(r, state, summary, paused, late, restart_ok, retries_left, retry_after):
    """dec3 phone fixes (A4/A5): the fields the app relies on.
    member_state: 'start' | 'working' | 'action' (finish capture) | 'retry' | 'paused' | 'team' | 'not_matched' | 'done' | 'deleted'
    user_message: the one line to show; can_restart: Try again (POST /profile/liveness) makes a FRESH session;
    provider_paused: only during a real Signzy pause (it ends by itself; the step continues automatically);
    started_at / expected_seconds / timeout_seconds / timed_out: the honest wait for the face match."""
    from signzy.errors import PAUSE_MESSAGE
    if state == 'matched':
        kind = 'done'
    elif state == 'not_matched':
        kind = 'not_matched'
    elif state == 'deleted':
        kind = 'deleted'
    elif paused:
        kind = 'paused'
    elif state == 'unknown':
        kind = 'team'
    elif state == 'not_started':
        kind = 'start'
    elif late or state in RESTARTABLE:
        kind = 'retry'
    elif state == 'awaiting_capture':
        kind = 'action'
    else:
        kind = 'working'
    if kind == 'paused':
        message = PAUSE_MESSAGE
    elif late:
        message = "This is taking longer than usual. Try again."
    elif kind == 'working' and state in CHECKING:
        message = 'Matching your face with Aadhaar. Usually under a minute.'
    else:
        message = summary.get('user_message') if kind == 'not_matched' and summary.get('user_message') else MESSAGES.get(state, 'Check status.')
    if kind == 'retry' and state != 'reset' and retries_left <= 0:
        message = "You have used today's face checks. Please try again tomorrow."
    return {'member_state': kind, 'user_message': message, 'provider_paused': paused,
            'can_restart': bool(restart_ok and kind in ('retry', 'start')),
            'restart_after': retry_after if kind == 'retry' and retries_left <= 0 else None,
            'started_at': check_started_at(r), 'expected_seconds': EXPECTED_SECONDS,
            'timeout_seconds': CHECK_TIMEOUT_SECONDS, 'timed_out': late}


def queue_create(conn, uid, body):
    import face_match_service
    if not enabled():
        raise ApiError('liveness_unavailable', 'Hosted liveness is not enabled.', 503)
    if body.get('consent') is not True or body.get('consent_version') != consent_version():
        raise ApiError('consent_required', 'Confirm Signzy capture consent.')
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)  # perf-rowlock (was a table-wide LOCK TABLE)
        existing = row(conn, uid)
        if not existing and db.fetch_one(conn, 'LivenessSession', id=uid):
            raise ApiError('environment_mismatch', 'This account already has a separate verification record.', 409)
        if existing and not restartable(existing):
            return  # Existing capture reservation is idempotent, including lost responses.
        used, window, history = (existing['retry_count'] if existing else 0), (existing['retry_window_start'] if existing else None), (existing['protected_history'] if existing else None)
        if existing and existing['state'] != 'reset':
            # dec3 phone fixes (A4): a member restart after an ordinary failure. Same allowance as a retry
            # after "did not match"; the old session is kept (encrypted summary only) and never reused.
            now = datetime.now(timezone.utc)
            left, _ = retry_state(existing, now)
            if left <= 0:
                raise ApiError('face_retry_limit', "You have used today's face checks. Please try again tomorrow.", 429)
            if not window or now - datetime.fromisoformat(window) >= RETRY_WINDOW:
                window, used = now.isoformat(), 0
            previous = Protection().open(existing['protected_result']) if existing.get('protected_result') else {}
            old = Protection().open(history) if history else []
            old.append({'at': existing['updated_at'], 'state': existing['state'], 'summary': previous.get('summary', {})})
            used, history = used + 1, Protection().seal(old)
        _, source = face_match_service.sources(conn, uid)
        if not source or not reference({'result': {'photo': source[1].get('url')}}):
            raise ApiError('aadhaar_photo_required', 'Complete DigiLocker photo sharing first.', 409)
        now = datetime.now(timezone.utc)
        db.insert_row(conn, 'LivenessSession', {'id': uid, 'flow_id': secrets.token_hex(16), 'state': 'queued_create',
            'digilocker_session_id': source[0]['id'], 'protected_input': Protection().seal({'photo_url': source[1]['url']}),
            'protected_session': None, 'protected_result': None, 'fetch_count': 0, 'next_fetch_at': stamp(),
            'consent_version': consent_version(), 'consent_at': stamp(), 'created_at': stamp(), 'updated_at': stamp(),
            'capture_until': (now + timedelta(hours=24)).isoformat(), 'expires_at': (now + timedelta(days=30)).isoformat(),
            # payments-verify B6: after an owner reset, earlier results and retry counters are kept.
            'retry_count': used, 'retry_window_start': window, 'protected_history': history})


def retry(conn, uid, body):
    if not enabled():
        raise ApiError('liveness_unavailable', 'Hosted liveness is not enabled.', 503)
    if body.get('consent') is not True or body.get('consent_version') != consent_version():
        raise ApiError('consent_required', 'Confirm Signzy capture consent.')
    if body.get('tips_read') is not True:
        raise ApiError('validation_error', 'Read the tips before trying again.')
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)
        r = row(conn, uid)
        if not r or r['state'] != 'not_matched':
            if r and r['state'] in ('queued_create', 'creating', 'awaiting_capture'):
                return                                   # a retry already started: idempotent
            raise ApiError('retry_unavailable', 'A new face check is not available for this result. Contact support.', 409)
        now = datetime.now(timezone.utc)
        left, after = retry_state(r, now)
        if left <= 0:
            raise ApiError('face_retry_limit', "You have used today's face checks. Please try again tomorrow.", 429)
        window = r.get('retry_window_start')
        if not window or now - datetime.fromisoformat(window) >= RETRY_WINDOW:
            window, used = now.isoformat(), 0
        else:
            used = r.get('retry_count') or 0
        previous = Protection().open(r['protected_result']) if r.get('protected_result') else {}
        history = Protection().open(r['protected_history']) if r.get('protected_history') else []
        history.append({'at': r['updated_at'], 'state': r['state'], 'summary': previous.get('summary', {})})   # no selfie kept
        auth_sessions.sql(conn, '''UPDATE "LivenessSession" SET flow_id=?, state=?, protected_session=NULL, protected_result=NULL,
            fetch_count=0, next_fetch_at=?, consent_version=?, consent_at=?, updated_at=?, capture_until=?,
            retry_count=?, retry_window_start=?, protected_history=? WHERE id=? AND state=?''',
            (secrets.token_hex(16), 'queued_create', stamp(), consent_version(), stamp(), stamp(), (now + timedelta(hours=24)).isoformat(),
             used + 1, window, Protection().seal(history), uid, 'not_matched'))


def queue_get(conn, uid, flow_id):
    if not enabled():
        raise ApiError('liveness_unavailable', 'Hosted liveness is not enabled.', 503)
    with auth_sessions.transaction(conn):
        r = row(conn, uid)
        if not r or r['flow_id'] != flow_id:
            raise ApiError('session_not_found', 'Capture session not found.', 404)
        if r['state'] not in ('awaiting_capture', 'pending'):
            return
        if r['capture_until'] <= stamp():
            raise ApiError('capture_expired', 'The capture session expired. Contact support.', 409)
        if r['fetch_count'] >= MAX_FETCHES or r['next_fetch_at'] > stamp():
            raise ApiError('capture_cooldown', 'Finish capture before checking again. Checks have a short cooldown and a three-request limit.', 409)
        link = _session(r)
        link.setdefault('check_started_at', stamp())        # A5: when the member finished capture
        auth_sessions.sql(conn, 'UPDATE "LivenessSession" SET state=?,protected_session=?,updated_at=? WHERE id=? AND state=?',
            ('queued_get', Protection().seal(link), stamp(), uid, r['state']))


def selfie(conn, uid):
    r = row(conn, uid)
    if not r or r['state'] != 'matched' or not r.get('protected_result') or r['expires_at'] <= stamp():
        return None
    return Protection().open(r['protected_result']).get('selfie')


def clear(conn, uid):
    auth_sessions.sql(conn, 'UPDATE "LivenessSession" SET state=?,protected_input=NULL,protected_session=NULL,protected_result=NULL,updated_at=? WHERE id=?',
        ('deleted', stamp(), uid))


def return_url(env=None):
    """bgv-results 6c: redirectUrl for the hosted capture: our branded page that hands control back to
    the app (dhashu://verify/face). Only an https public origin; otherwise none (Signzy's own end page)."""
    import secrets
    from urllib.parse import urlsplit as _split
    from face_match_service import face_image_origin
    from signzy_digilocker_callback import LIVENESS_RETURN
    try:
        origin = face_image_origin(env)
    except ValueError:
        return {}
    if _split(origin).scheme != 'https':
        return {}
    return {'redirectUrl': origin.rstrip('/') + LIVENESS_RETURN + secrets.token_hex(16)}


def create_capture(conn, config, client, photo_url, redirect, sink):
    if config.environment == 'production':
        if not redirect.get('redirectUrl') or not reference({'result': {'photo': photo_url}}):
            raise ValueError('Missing production redirect or portrait')
        if urlsplit(photo_url).hostname == 'preproduction-persist.signzy.tech':
            raise ValueError('Sandbox portrait refused')
    return signzy_guard.execute(conn, config, client, 'liveness_secure_create',
        {'matchImage': [photo_url], 'faceMatchThreshold': .6, 'piiDeletionTTL': '6 months', **redirect},
        consent_confirmed=True, evidence_sink=sink)


def capture_session(evidence):
    token, url, consumer = session(evidence['provider_response']['json'])
    if urlsplit(url).hostname != (LIVE_HOST if runtime.production() else HOST):
        raise ValueError('Unexpected capture host')
    if runtime.production() and (not isinstance(consumer, str) or not consumer.strip()):
        raise ValueError('Missing capture consumer')
    return {'token': token, 'url': url, 'consumer': consumer}


def capture_result(conn, config, client, link, sink):
    return signzy_guard.execute(conn, config, client, 'liveness_secure_data', {'token': link['token']},
                                consent_confirmed=True, evidence_sink=sink)


def bound_result(evidence, link):
    body = ((evidence or {}).get('provider_response') or {}).get('json') or {}
    provider = body.get('result') if isinstance(body, dict) else None
    if not isinstance(provider, dict) or provider.get('token') != link['token'] or provider.get('consumerId') != link['consumer']:
        return None
    return provider


def work_one(conn, client_factory=Client, download=None, uid=None):
    from digilocker_photo_cache import download as download_image
    download = download or download_image
    with auth_sessions.transaction(conn):
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        scope = """ AND EXISTS (SELECT 1 FROM "DigiLockerSession" d
                    WHERE d.id="LivenessSession".digilocker_session_id
                      AND d.user_id="LivenessSession".id AND d.environment=?)"""
        env = runtime.environment()
        auth_sessions.sql(conn, 'UPDATE "LivenessSession" SET state=?,updated_at=? WHERE state IN (?,?) AND updated_at<?' + scope,
            ('unknown', stamp(), 'creating', 'retrieving', cutoff, env))
        auth_sessions.sql(conn, 'UPDATE "LivenessSession" SET state=? WHERE capture_until<? AND state IN (?,?,?)' + scope,
            ('expired', stamp(), 'awaiting_capture', 'pending', 'queued_create', env))
        # A5: a result Signzy called "not complete yet" is fetched again by itself after POLL_GAP seconds
        # (no member tap); still at most MAX_FETCHES result fetches per session.
        auth_sessions.sql(conn, 'UPDATE "LivenessSession" SET state=?,updated_at=? WHERE state=? AND next_fetch_at<=? AND fetch_count<?' + scope,
            ('queued_get', stamp(), 'pending', stamp(), MAX_FETCHES, env))
        expired = auth_sessions.sql(conn, 'SELECT * FROM "LivenessSession" WHERE expires_at<? AND (protected_input IS NOT NULL OR protected_session IS NOT NULL)', (stamp(),)).fetchall()
        for old in expired:
            old = dict(old)
            record = Protection().open(old['protected_result']) if old.get('protected_result') else {}
            auth_sessions.sql(conn, 'UPDATE "LivenessSession" SET protected_input=NULL,protected_session=NULL,protected_result=? WHERE id=?',
                (Protection().seal({'summary': record.get('summary', {})}), old['id']))
    if not enabled():
        return False
    with auth_sessions.transaction(conn):
        # The owning DigiLocker session is the authority for the environment, including old queued jobs.
        query = '''SELECT l.* FROM "LivenessSession" l JOIN "DigiLockerSession" d
                   ON d.id=l.digilocker_session_id AND d.user_id=l.id
                   WHERE d.environment=? AND d.state='complete' AND l.state IN (?,?)'''
        args = (runtime.environment(), 'queued_create', 'queued_get')
        if uid:
            query += ' AND l.id=?'
            args += (uid,)
        raw = auth_sessions.sql(conn, query + ' ORDER BY l.created_at LIMIT 1', args).fetchone()
        if not raw:
            return False
        r = dict(raw)
        creating = r['state'] == 'queued_create'
        if signzy_guard.blocked(conn,Config.from_env(),'liveness_secure_create' if creating else 'liveness_secure_data'): return False
        claimed = 'creating' if creating else 'retrieving'
        count = r['fetch_count'] + (0 if creating else 1)
        changed = auth_sessions.sql(conn, 'UPDATE "LivenessSession" SET state=?,fetch_count=?,updated_at=? WHERE id=? AND state=?',
            (claimed, count, stamp(), r['id'], r['state']))
        if changed.rowcount != 1:
            return False
    evidence = None
    summary = {}
    protected_session = r.get('protected_session')
    result = {}
    state = 'unknown'
    def sink(value):
        nonlocal evidence
        evidence = value
    try:
        config = Config.from_env()
        if config.environment == 'production' and r['consent_version'] != consent_version():
            raise ValueError('Production capture consent missing')
        if creating:
            original = Protection().open(r['protected_input'])
            summary = create_capture(conn, config, client_factory(config), original['photo_url'], return_url(), sink)
            if summary.get('error_code'):
                state = _refused_state(summary, 'queued_create', 'failed')
            elif summary.get('capture_link_received') is True and evidence and not summary.get('error_code'):
                protected_session = Protection().seal(capture_session(evidence))
                state = 'awaiting_capture'
        else:
            link = Protection().open(r['protected_session'])
            summary = capture_result(conn, config, client_factory(config), link, sink)
            if summary.get('error_code'):
                # A4: the member's own session refused (left, cancelled, expired at Signzy) -> 'abandoned';
                # a pause -> back in the queue (continues automatically, the fetch is not counted); any other
                # answer -> fetched again later, then 'failed' (member Try again). Never 'unknown'.
                if summary['error_code'] == 'session_incomplete':
                    state = 'abandoned'
                else:
                    state = _refused_state(summary, 'queued_get', 'pending' if count < MAX_FETCHES else 'failed')
                if state == 'queued_get':
                    count -= 1
                raise _Handled()
            provider = bound_result(evidence, link)
            if provider is None:
                summary={'outcome':'session_binding_mismatch','combined_passed':None}
                raise ValueError('Session binding not confirmed')
            if summary.get('combined_passed') is True:
                state = 'matched'
                # A selfie-download failure cannot turn successful identity checks into failure.
                try:
                    photo = download(provider.get('capturedImage'))
                    result['selfie'] = 'data:' + photo['mime_type'] + ';base64,' + photo['image_base64']
                except Exception:
                    result['selfie_unavailable'] = True
            elif summary.get('combined_passed') is False:
                state = 'not_matched'
            elif summary.get('outcome') == 'capture_not_completed':
                state = 'pending' if count < MAX_FETCHES else 'abandoned'   # A4: was 'unknown' (team)
    except _Handled:
        pass
    except Exception as exc:
        import provider_failure   # bgv-results: never silent
        provider_failure.step_failed('liveness', 'liveness_secure_create' if creating else 'liveness_secure_data', exc, r['id'], 'unknown')
        state = 'unknown'
    result.update(summary=summary, evidence=evidence)
    with auth_sessions.transaction(conn):
        auth_sessions.sql(conn, 'UPDATE "LivenessSession" SET state=?,fetch_count=?,protected_session=?,protected_result=?,next_fetch_at=?,updated_at=? WHERE id=? AND state=?',
            (state, count, protected_session, Protection().seal(result), stamp() if creating else (datetime.now(timezone.utc) + timedelta(seconds=POLL_GAP)).isoformat(), stamp(), r['id'], claimed))
    return True


class _Handled(Exception):
    """A provider answer already turned into a state (no failure log needed)."""


def _refused_state(summary, requeue, otherwise):
    """A provider error answer. Not sent because of a pause, or a pause-type refusal (credits, key, entitlement,
    rate): back to the queue; the guard holds it and it continues by itself when the pause ends. No answer at
    all on a create: 'unknown' (a session may exist and be billed; never replayed). Otherwise `otherwise`."""
    code = summary.get('error_code')
    if summary.get('outcome') == 'provider_paused' or (summary.get('http_status') is not None and code in signzy_guard.AUTO_RECHECK | set(signzy_guard.TIMED)):
        return requeue
    if str(summary.get('outcome') or '').startswith('not_sent'):
        return otherwise                     # nothing left our side (local circuit breaker): member can try again
    if summary.get('http_status') is None and requeue == 'queued_create':
        return 'unknown'
    return otherwise
