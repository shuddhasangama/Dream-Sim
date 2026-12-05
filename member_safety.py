"""Member safety reports and symmetric pairing exclusion. No provider requests."""
import time
import uuid
import db
import auth_sessions
import week_service
from api_contract import ApiError, json_object

REASONS = {
    'harassment': 'Harassment or abuse',
    'consent': 'Pressure or consent concerns',
    'profile': 'Misleading profile',
    'scam': 'Scam or money request',
    'unsafe': 'Unsafe behaviour',
    'other': 'Other',
}


def blocked_ids(conn, uid):
    rows = auth_sessions.sql(conn, 'SELECT user_id, candidate_id FROM "DiscoveryBlock" WHERE user_id = ? OR candidate_id = ?', (uid, uid)).fetchall()
    return {r['candidate_id'] if r['user_id'] == uid else r['user_id'] for r in rows}


def require_unblocked(conn, a, b):
    if b in blocked_ids(conn, a):
        raise ApiError('pair_unavailable', 'This connection is no longer available.', 409)


def target(conn, uid, kind, reference):
    if not isinstance(reference, str) or not reference or len(reference) > 200:
        raise ApiError('validation_error', 'Choose a match or date.')
    row = None
    if kind == 'date':
        plan = db.fetch_one(conn, 'DatePlan', id=reference)
        row = db.fetch_one(conn, 'LockIn', id=plan['lockin_id']) if plan else None
    elif kind == 'pair':
        row = db.fetch_one(conn, 'LockIn', id=reference)
    elif kind == 'match':
        match = db.fetch_one(conn, 'Match', id=reference, user_id=uid)
        if match:
            return match['candidate_id']
    elif kind == 'discovery':
        # Only a profile actually exposed to this member can be reported.
        if db.fetch_one(conn, 'DiscoveryExposure', user_id=uid, candidate_id=reference):
            return reference
    if row and uid in (row['user_a'], row['user_b']):
        return row['user_b'] if uid == row['user_a'] else row['user_a']
    raise ApiError('not_found', 'Match or date not found.', 404)


def submit(conn, uid, body):
    if type(body) is not dict or set(body) != {'context', 'context_id', 'action', 'reason', 'details', 'request_id'}:
        raise ApiError('validation_error', 'Choose an action and reporting reason.')
    kind, reference, action = body['context'], body['context_id'], body['action']
    if kind not in ('date', 'pair', 'match', 'discovery') or action not in ('report', 'report_block', 'block'):
        raise ApiError('validation_error', 'Choose a valid safety action.')
    reason, details, request_id = body['reason'], body['details'], body['request_id']
    if not isinstance(reason, str) or (action != 'block' and reason not in REASONS):
        raise ApiError('validation_error', 'Choose a reporting reason.')
    if not isinstance(details, str) or len(details) > 2000:
        raise ApiError('validation_error', 'Keep the explanation within 2,000 characters.')
    if not isinstance(request_id, str) or not 8 <= len(request_id) <= 80:
        raise ApiError('validation_error', 'A request identifier is required.')
    other = target(conn, uid, kind, reference)
    if other == uid:
        raise ApiError('validation_error', 'You cannot report yourself.')
    with week_service.transition(conn, uid, other):
        previous = db.fetch_one(conn, 'MemberSafetyAction', user_id=uid, request_id=request_id)
        if previous:
            if any(previous[k] != body[k] for k in ('context', 'context_id', 'action', 'reason', 'details')):
                raise ApiError('request_conflict', 'This request was already used.', 409)
            return {'received': True, 'blocked': action != 'report', 'id': previous['id']}
        # Never prevent an urgent block because a reporting quota was reached.
        if action == 'report' or (action == 'report_block' and other in blocked_ids(conn, uid)):
            count = auth_sessions.sql(conn, 'SELECT COUNT(*) AS n FROM "MemberSafetyAction" WHERE user_id=? AND created_at>?', (uid, int(time.time())-86400)).fetchone()['n']
            if count >= 10:
                raise ApiError('rate_limited', 'You have sent several reports today. You can still block this person.', 429)
        rid = 'safety_' + uuid.uuid4().hex
        needs_followup = False
        if action != 'report':
            db.insert_row(conn, 'DiscoveryBlock', {'id': uid+':'+other, 'user_id': uid, 'candidate_id': other})
            pairs = auth_sessions.sql(conn, 'SELECT * FROM "LockIn" WHERE (user_a=? AND user_b=?) OR (user_a=? AND user_b=?)', (uid,other,other,uid)).fetchall()
            for pair in pairs:
                if pair['status'] == 'active':
                    auth_sessions.sql(conn, 'UPDATE "LockIn" SET status=?, release_reason=? WHERE id=?', ('released', 'connection_ended', pair['id']))
                for plan in db.fetch_all(conn, 'DatePlan', lockin_id=pair['id']):
                    if plan['status'] in ('pending_signatures', 'confirmed'):
                        outcome = db.fetch_one(conn, 'DateOutcome', dateplan_id=plan['id'])
                        ended_status = 'completed' if outcome and outcome.get('happened') else 'cancelled'
                        auth_sessions.sql(conn, 'UPDATE "DatePlan" SET status=? WHERE id=?', (ended_status, plan['id']))
                        needs_followup = True
            auth_sessions.sql(conn, 'UPDATE "DiscoveryProposal" SET state=? WHERE ((user_a=? AND user_b=?) OR (user_a=? AND user_b=?)) AND state=?', ('cancelled',uid,other,other,uid,'proposed'))
        # Existing owner-only inbox provides assignment, internal notes and audited resolution.
        message = ('Block without allegation' if action == 'block' else REASONS[reason]) + (': '+details.strip() if details.strip() else '')
        if needs_followup:
            message += '\nAction needed: pairing ended; check restaurant cancellation and payment/refund status. No provider cancellation or refund was sent.'
        db.insert_row(conn, 'ProblemReport', {'id': rid, 'user_id': uid, 'category': 'safety', 'message': message, 'status': 'new', 'created_at': int(time.time())})
        db.insert_row(conn, 'MemberSafetyAction', {'id':rid, 'user_id':uid, 'target_user_id':other, 'context':kind, 'context_id':reference, 'action':action, 'reason':reason, 'details':details, 'request_id':request_id, 'created_at':int(time.time())})
        return {'received':True, 'blocked':action != 'report', 'id':rid, 'booking_review_required':needs_followup}


def register(api, get_db):
    from flask import g, jsonify

    @api.post('/safety/actions')
    def member_safety_action():
        body = json_object(required={'context','context_id','action','reason','details','request_id'})
        return jsonify(submit(get_db(), g.api_user['user_id'], body))
