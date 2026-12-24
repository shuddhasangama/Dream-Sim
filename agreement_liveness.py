"""Signzy live capture, isolated from the member's signup and avatar."""
import hashlib
import json
import secrets
from datetime import timedelta

import agreement_face_match as match
import ceremony
import db
import identity_capture as identity
import liveness_secure_service as live
import payments
import planning_service as planning
import signzy_guard
from api_contract import ApiError
from bgv_app import Protection
from signzy.client import Config
from signzy import runtime
from signzy.document_photo import reference

KIND = 'agreement_liveness'
VERSION = 'agreement-liveness-v1'
CONSENT = ('I agree to Signzy capturing my live selfie and comparing it with my DigiLocker Aadhaar '
           'portrait for this date agreement. Signzy retains this sandbox check for six months. '
           'DhaShu records the result separately from signup and does not save a new avatar photo.')


CONTACT_VERSION = 'contact-liveness-v1'
ENTRY_VERSION = 'relationship-entry-liveness-v1'


def relationship_scope(lid):
    return 'relationship-entry:' + lid


def entry_ready(conn, uid, lid):
    import after_date_service as service
    pair = service.pair(conn, uid, lid)
    service.require_entry(conn, uid, lid, pair)
    signed = service.agreement_state(conn, uid, lid, ceremony.RELATIONSHIP_ENTRY)
    if ceremony.next_step(signed) != ceremony.FACE:
        raise ApiError('state_conflict', 'Open the face step of this signed agreement first.', 409)
    return signed


def contact_scope(lid):
    return 'contact-share:' + lid


def enabled():
    return live.enabled() and match.environment() == runtime.environment()


def method():
    return 'signzy_liveness' if runtime.production() else 'signzy_sandbox_liveness'


def consent_version(version):
    return version + '-production' if runtime.production() else version


def for_agreement(conn, uid, scope):
    if enabled():
        return view(conn, uid, scope)
    if runtime.production():
        return {'operation': 'liveness_secure', 'enabled': False, 'state': 'unavailable',
                'sandbox': False, 'user_message': 'Live verification is unavailable. Your signature is saved.'}
    return None


def source(conn, uid):
    ref = match.reference(conn, uid, runtime.environment())
    if not ref or not reference({'result': {'photo': ref[1].get('url')}}):
        return None
    return ref


def binding(conn, uid, pid, ref):
    fields = [consent_version(VERSION), uid, identity.account_binding(conn, uid), pid, ref[0], ref[1]['url']]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def current(conn, uid, pid, ref):
    key = binding(conn, uid, pid, ref)
    return db.fetch_one(conn, 'IdentityEvent', id=key, user_id=uid, action=KIND)


def status(event):
    if not event:
        return {'state': 'not_started'}
    data = json.loads(event['details'])
    now = identity.utcnow()
    if data['state'] in ('creating', 'retrieving') and data['started'] < (now - timedelta(minutes=3)).isoformat():
        return {**data, 'state': 'unknown'}
    if data['expires'] <= now.isoformat():
        return {**data, 'state': 'expired'}
    return data


def passed(conn, uid, pid):
    ref = source(conn, uid) if enabled() else None
    event = current(conn, uid, pid, ref) if ref else None
    return event['capture_id'] if status(event)['state'] == 'matched' else None


def view(conn, uid, pid):
    ref = source(conn, uid)
    event = current(conn, uid, pid, ref) if ref else None
    data = status(event)
    state = data['state']
    can_get = state in ('awaiting_capture', 'pending')
    paused = bool(signzy_guard.blocked(conn, Config.from_env(),
        'liveness_secure_data' if can_get else 'liveness_secure_create')) if state != 'matched' else False
    left, after = live.retry_state(data)
    restart = state in live.RESTARTABLE and left > 0
    info = live.member_view(None, state, {}, paused, False, restart, left, after)
    if not ref:
        info['user_message'] = 'Your DigiLocker photo is missing or expired. Contact hello@dhashu.com to renew it.'
    elif state == 'unknown':
        info['user_message'] = 'We could not verify the result. Contact hello@dhashu.com. Your signature is saved.'
    elif paused:
        info['user_message'] = 'Signzy is temporarily unavailable. Refresh face status later.'
    elif restart:
        info['user_message'] = 'Capture did not finish. Start a new live check when ready.'
    version, consent = VERSION, CONSENT
    if pid.startswith('relationship-entry:'):
        version, consent = ENTRY_VERSION, CONSENT.replace('date agreement', 'relationship entry agreement')
    elif pid.startswith('contact-share:'):
        version, consent = CONTACT_VERSION, CONSENT.replace('date agreement', 'contact-sharing agreement')
    if runtime.production():
        consent = consent.replace('Signzy retains this sandbox check for six months.', 'DhaShu requests six months of retention at Signzy.')
    return {**info, 'enabled': True, 'operation': 'liveness_secure', 'sandbox': not runtime.production(),
            'state': 'not_started' if restart else state, 'can_restart': False,
            'reference_ready': bool(ref), 'can_request': bool(ref and not paused and (restart or not event)),
            'consent_text': consent,
            'consent_version': consent_version(version),
            'session_id': event['capture_id'] if event else None,
            'can_complete': can_get and not paused and data['next_fetch'] <= live.stamp(),
            'capture_url': Protection().open(data['session'])['url'] if can_get and not paused else None,
            'can_retry': state == 'not_matched' and not paused and left > 0,
            'retries_left': left, 'retry_after': after, 'retry_limit': live.RETRY_LIMIT, 'tips': live.TIPS}


def reserve(conn, uid, pid, body, action, *, contact_pair=None, entry_pair=None):
    with planning.transition(conn, uid, pid=pid, lid=entry_pair or contact_pair):
        if entry_pair:
            signed = entry_ready(conn, uid, entry_pair)
            version = ENTRY_VERSION
        elif contact_pair:
            import guru_exchange
            import after_date_service
            guru_exchange.continuing(conn, uid, contact_pair)
            signed = after_date_service.agreement_state(conn, uid, contact_pair, ceremony.CONTACT_SHARE)
            version = CONTACT_VERSION
        else:
            planning.owned_plan(conn, uid, pid)
            planning.require_paid(conn, uid, payments.AGREEMENT, pid)
            signed = planning.agreement_state(conn, uid, pid, live.stamp())
            version = VERSION
        version = consent_version(version)
        if ceremony.next_step(signed) != ceremony.FACE or not enabled():
            raise ApiError('state_conflict', 'Open the face step of this signed agreement first.', 409)
        ref = source(conn, uid)
        if not ref:
            raise ApiError('aadhaar_photo_required', 'Renew your DigiLocker photo first.', 409)
        event = current(conn, uid, pid, ref)
        data = status(event)
        now = identity.utcnow()
        if action == 'complete':
            if not event or body['session_id'] != event['capture_id']:
                raise ApiError('session_not_found', 'Capture session not found.', 404)
            if data['state'] not in ('awaiting_capture','pending') or data['next_fetch'] > now.isoformat():
                return
            data.update(state='retrieving', started=now.isoformat())
        else:
            if body['consent'] is not True or body['consent_version'] != version:
                raise ApiError('consent_required', 'Confirm the live agreement check first.', 409)
            if action == 'retry' and body.get('tips_read') is not True:
                raise ApiError('validation_error', 'Read the tips before retrying.')
            if data['state'] not in (('not_matched',) if action == 'retry' else ('not_started', *live.RESTARTABLE)):
                return
            left, _ = live.retry_state(data, now)
            if not left:
                raise ApiError('face_retry_limit', 'Try again tomorrow.', 429)
            history = data.get('history', [])
            if event:
                history.append([event['capture_id'], data['started'], data['state']])
            data = dict(state='creating', started=now.isoformat(), version=version, history=history,
                        expires=(now+timedelta(hours=24)).isoformat(), fetches=0, next_fetch=now.isoformat(),
                        retry_window_start=now.isoformat() if left == live.RETRY_LIMIT else data['retry_window_start'],
                        retry_count=live.RETRY_LIMIT-left+int(bool(event)))
            event = dict(id=binding(conn, uid, pid, ref), user_id=uid, action=KIND,
                         capture_id=secrets.token_hex(16), created_at=now.isoformat())
        planning.save(conn, 'IdentityEvent', {**event, 'details': json.dumps(data)})
        return event, data, ref[1]['url']


def run(conn, uid, pid, body, action, redirect, *, contact_pair=None, entry_pair=None):
    claim = reserve(conn, uid, pid, body, action, contact_pair=contact_pair, entry_pair=entry_pair)
    if not claim:
        return
    event, data, portrait = claim
    # The reservation commits before external I/O. Never store raw provider evidence or the selfie.
    evidence = {}
    state = 'unknown'
    try:
        cfg = Config.from_env()
        if cfg.environment != match.environment():
            raise ValueError('Agreement environment mismatch')
        client = live.inline_client(cfg)
        if action != 'complete':
            result = live.create_capture(conn, cfg, client, portrait, redirect, evidence.update)
            if result.get('capture_link_received') and not result.get('error_code'):
                data['session'] = Protection().seal(live.capture_session(evidence))
                state = 'awaiting_capture'
            elif result.get('error_code'):
                state = live._refused_state(result, 'queued_create', 'failed')
                if state == 'queued_create':
                    state = 'failed'
        else:
            link = Protection().open(data['session'])
            result = live.capture_result(conn, cfg, client, link, evidence.update)
            data['fetches'] += 1
            if result.get('error_code') == 'session_incomplete':
                state = 'abandoned'
            elif result.get('error_code') or result.get('outcome') == 'capture_not_completed':
                state = 'pending' if data['fetches'] < live.MAX_FETCHES else 'abandoned'
                data['next_fetch'] = (identity.utcnow()+timedelta(seconds=live.POLL_GAP)).isoformat()
            elif live.bound_result(evidence, link) is not None:
                if result.get('combined_passed') is True:
                    state = 'matched'
                elif result.get('combined_passed') is False:
                    state = 'not_matched'
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Agreement live check unavailable (%s)', type(exc).__name__)
    if state not in ('awaiting_capture','pending'):
        data.pop('session', None)
    with planning.transition(conn, uid, pid=pid, lid=entry_pair or contact_pair):
        if entry_pair:
            entry_ready(conn, uid, entry_pair)
        elif contact_pair:
            import guru_exchange
            guru_exchange.continuing(conn, uid, contact_pair)
        row = db.fetch_one(conn, 'IdentityEvent', id=event['id'], user_id=uid)
        if row and row['capture_id'] == event['capture_id'] and status(row)['state'] == data['state']:
            data.update(state=state, updated=live.stamp())
            planning.save(conn, 'IdentityEvent', {**event, 'details': json.dumps(data)})
