"""Explicit, single-attempt Signzy comparison for one signed date agreement."""
import base64
import hashlib
import json
import os
import secrets
from datetime import timedelta

import auth_sessions
import ceremony
import db
import face_match_service
import identity_capture as identity
import launch_controls
import planning_service as planning
import prod_guard
import provider_jobs
import signzy_guard
from api_contract import ApiError
from bgv_app import Protection
from signzy.client import Client, Config

KIND = 'agreement_face_match'
VERSION = 'agreement-signzy-aadhaar-v1'
CONSENT = ('I agree to share my saved face photo and DigiLocker Aadhaar portrait with Signzy '
           'for a face comparison to complete this date agreement. This does not check liveness.')


def environment():
    if not identity.enabled() or not launch_controls.bgv_enabled() or os.getenv('DHASHU_FACE_MATCH_ENABLED') != '1':
        return None
    try:
        cfg = Config.from_env()
        cfg.validate()
    except ValueError:
        return None
    if cfg.environment == 'preproduction':
        return None if prod_guard.production() else 'preproduction'
    if cfg.production_enabled and os.getenv('DHASHU_AGREEMENT_SIGNZY_LIVE') == '1':
        return 'production'
    return None


def reference(conn, uid, env):
    rows = db.fetch_all(conn, 'DigiLockerSession', user_id=uid, environment=env)
    row = max(rows, key=lambda r: r['created_at'], default=None)
    if not row or row['state'] != 'complete' or not row.get('protected_photo'):
        return None
    from digilocker_signup import PHOTO_VERSIONS
    if row['consent_version'] not in PHOTO_VERSIONS:
        return None
    photo = Protection().open(row['protected_photo'])
    if (not photo.get('image_base64') or photo.get('mime_type') not in ('image/jpeg', 'image/png', 'image/webp')
            or (photo.get('image_expires_at') or '') <= identity.stamp()):
        return None
    return row['id'], photo


def source(conn, uid):
    row = db.fetch_one(conn, 'IdentityCapture', id=uid)
    if (not row or row['status'] != 'captured' or not row['image_ciphertext']
            or row['image_expires_at'] <= identity.stamp()
            or row['account_binding_sha256'] != identity.account_binding(conn, uid)):
        return None
    return row


def fingerprint(pid, row, ref, env):
    digest = hashlib.sha256(ref[1]['image_base64'].encode()).hexdigest()
    fields = [pid, row['capture_id'], row['image_sha256'], ref[0], digest, env, VERSION]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def event_id(key):
    return hashlib.sha256(('agreement:'+key).encode()).hexdigest()[:32]


def state(conn, uid, pid):
    env = environment()
    if not env:
        return None
    row = source(conn, uid)
    if not row:
        return None
    ref = reference(conn, uid, env)
    info = {'sandbox': env == 'preproduction'}
    if not ref:
        return dict(info, state='missing_reference')
    key = fingerprint(pid, row, ref, env)
    event = db.fetch_one(conn, 'IdentityEvent', id=event_id(key), user_id=uid)
    if event:
        outcome = json.loads(event['details'])['state']
        if outcome == 'pending':
            job = db.fetch_one(conn, 'ProviderJob', idempotency_key=KIND+':'+key)
            if not job or job['state'] not in ('queued','running') or provider_jobs.now()-job['created_at'] > 180:
                outcome = 'review'
        return dict(info, state=outcome)
    if signzy_guard.blocked(conn, Config.from_env(), 'face_match'):
        return dict(info, state='paused')
    return dict(info, state='ready', consent_text=CONSENT, consent_version=VERSION, reference=key)


def method(conn, uid, pid):
    check = state(conn, uid, pid)
    if check and check['state'] == 'matched':
        return 'signzy_sandbox_face_match' if check['sandbox'] else 'signzy_face_match'
    return None


def queue(conn, uid, pid, body):
    if body.get('consent') is not True or body.get('consent_version') != VERSION:
        raise ApiError('consent_required', 'Confirm the Signzy face comparison first.', 409)
    with planning.transition(conn, uid, pid=pid):
        planning.owned_plan(conn, uid, pid)
        signed = db.fetch_one(conn, 'Ceremony', user_id=uid, kind=ceremony.DATE_AGREEMENT, scope_id=pid)
        if not signed or ceremony.next_step(signed) != ceremony.FACE:
            raise ApiError('state_conflict', 'Sign this agreement first.', 409)
        check = state(conn, uid, pid)
        if not check:
            raise ApiError('capture_required', 'Save your face photo first.', 409)
        if check['state'] in ('pending', 'matched'):
            return
        if check['state'] != 'ready' or body.get('reference') != check['reference']:
            raise ApiError('state_conflict', 'Refresh your agreement and check your photo.', 409)
        key = check['reference']
        env = environment()
        row = source(conn, uid)
        recent = [e for e in db.fetch_all(conn, 'IdentityEvent', user_id=uid, action=KIND)
                  if e['created_at'] > (identity.utcnow()-timedelta(days=1)).isoformat()]
        if len(recent) >= 3:
            raise ApiError('rate_limited', 'Three comparisons requested today. Contact hello@dhashu.com.', 429)
        details = dict(state='pending', plan=pid, version=VERSION, environment=env, reference=key)
        db.insert_row(conn, 'IdentityEvent', dict(id=event_id(key), user_id=uid, capture_id=row['capture_id'],
                      action=KIND, created_at=identity.stamp(), details=json.dumps(details)))
        provider_jobs.enqueue(conn, KIND, uid, event_id(key), KIND+':'+key)


def current(conn, uid, details):
    env = environment()
    if not env or env != details['environment']:
        return None
    pid = details['plan']
    planning.owned_plan(conn, uid, pid)
    row, ref = source(conn, uid), reference(conn, uid, env)
    if not row or not ref or fingerprint(pid, row, ref, env) != details['reference']:
        return None
    return row, ref[1]


def work(conn, job):
    uid = job['user_id']
    entry = db.fetch_one(conn, 'IdentityEvent', id=job['ref'], user_id=uid, action=KIND)
    if not entry or provider_jobs.now()-job['created_at'] > 90:
        return
    details = json.loads(entry['details'])
    if details['state'] != 'pending':
        return
    cfg = Config.from_env()
    client = Client(cfg)
    origin = face_match_service.face_image_origin()
    if not origin.startswith('https://') or signzy_guard.blocked(conn, cfg, 'face_match'):
        return
    token = secrets.token_hex(32)
    lease = hashlib.sha256(token.encode()).hexdigest()
    with planning.transition(conn, uid, pid=details['plan']):
        pair = current(conn, uid, details)
        if not pair:
            return
        row, ref = pair
        raw = identity.cipher().decrypt(row['image_ciphertext'].encode('ascii'))
        if hashlib.sha256(raw).hexdigest() != row['image_sha256']:
            return
        images = {'selfie': {'mime':'image/jpeg', 'base64':base64.b64encode(raw).decode()},
                  'aadhaar': {'mime':ref['mime_type'], 'base64':ref['image_base64']},
                  'agreement': details}
        expiry = min((identity.utcnow()+timedelta(seconds=90)).isoformat(), row['image_expires_at'], ref['image_expires_at'])
        db.insert_row(conn, 'FaceImageLease', dict(id=lease, user_id=uid, protected_images=Protection().seal(images),
                                                 expires_at=expiry, revoked=0))
    try:
        base = origin+'/agreement-image/'+token+'/'
        result = signzy_guard.execute(conn, cfg, client, 'face_match', {
            'firstImage':base+'selfie', 'secondImage':base+'aadhaar',
            'threshold':0.5, 'detectMask':[base+'selfie']}, consent_confirmed=True)
    finally:
        with auth_sessions.transaction(conn):
            auth_sessions.sql(conn, 'UPDATE "FaceImageLease" SET revoked=1,protected_images=? WHERE id=?', ('',lease))
    with planning.transition(conn, uid, pid=details['plan']):
        if not current(conn, uid, details):
            return
        match = result.get('face_match_passed') if result.get('http_status') == 200 and not result.get('error_code') else None
        details.update(state='matched' if match is True else 'mismatch' if match is False else 'review',
                       receipt=result.get('receipt_id'), completed_at=identity.stamp())
        db.insert_row(conn, 'IdentityEvent', {**entry, 'details':json.dumps(details)})


provider_jobs.register_kind(KIND, work, max_attempts=1, lease=120)
