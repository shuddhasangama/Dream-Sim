"""payments-verify B6: the owner's "Reset this step" for a verification step stuck as
outcome unknown / uncertain or stalled.

Never automatic. The owner first checks with the provider that no result was produced and
no charge completed, then confirms with a reason. The step becomes retryable for the member;
nothing is re-sent to the provider by this action, so it cannot cause a double charge.
Every reset is recorded (who, when, which step, previous state, reason) in VerificationReset
and in the admin audit. Internal ids only: no names, phones, Aadhaar data or provider text.
"""
import time
import uuid
from datetime import datetime, timezone

import auth_sessions
import db
from api_contract import ApiError

STALLED_SECONDS = 600
STEPS = {'digilocker': ('DigiLocker (Aadhaar + PAN)', 'Signzy DigiLocker'),
         'liveness': ('Live face check', 'Signzy liveness')}
DIGILOCKER_STUCK = ('outcome_unknown', 'creating', 'retrieving')
# digilocker-stuck (2 Dec): a DigiLocker session that ended 'unavailable' (Signzy answered with an
# error status, so nothing ran there) is listed too, with its catalogue reason, so the owner sees
# members held up by a provider refusal. Resetting it only lets the member start a new link; the
# Signzy pause, cooldown, daily limit and payment rule still apply when they do.
DIGILOCKER_UNAVAILABLE = 'unavailable'
LIVENESS_STUCK = ('unknown', 'creating', 'retrieving', 'expired')


def _epoch(value):
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return int((moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp())


def _stuck_digilocker(row, now):
    if row['state'] in ('outcome_unknown', DIGILOCKER_UNAVAILABLE):
        return True
    since = _epoch(row['updated_at'])
    return row['state'] in ('creating', 'retrieving') and since is not None and now - since > STALLED_SECONDS


def _stuck_liveness(row, now):
    if row['state'] in ('unknown', 'expired'):
        return True
    since = _epoch(row['updated_at'])
    return row['state'] in ('creating', 'retrieving') and since is not None and now - since > STALLED_SECONDS


def _latest_digilocker(conn, uid):
    rows = sorted(db.fetch_all(conn, 'DigiLockerSession', user_id=uid), key=lambda r: r['created_at'], reverse=True)
    return rows[0] if rows else None


def candidates(conn, now=None):
    """Steps the owner may reset: step, provider, state and how long it has been stuck."""
    now = int(now or time.time())
    out = []
    latest = {}
    for row in auth_sessions.sql(conn, 'SELECT id, user_id, environment, state, protected_result, created_at, updated_at FROM "DigiLockerSession"').fetchall():
        row = dict(row)
        if row['user_id'] not in latest or row['created_at'] > latest[row['user_id']]['created_at']:
            latest[row['user_id']] = row
    for row in latest.values():
        if _stuck_digilocker(row, now):
            item = {'user_id': row['user_id'], 'step': 'digilocker', 'state': row['state']}
            if row['state'] == DIGILOCKER_UNAVAILABLE:
                item.update(_unavailable_reason(conn, row))
            out.append(item)
    for row in auth_sessions.sql(conn, 'SELECT id, state, updated_at FROM "LivenessSession"').fetchall():
        row = dict(row)
        if _stuck_liveness(row, now):
            out.append({'user_id': row['id'], 'step': 'liveness', 'state': row['state']})
    for item in out:
        source = _latest_digilocker(conn, item['user_id']) if item['step'] == 'digilocker' else db.fetch_one(conn, 'LivenessSession', id=item['user_id'])
        since = _epoch(source['updated_at']) if source else None
        item.update(label=STEPS[item['step']][0], provider=STEPS[item['step']][1], resettable=True,
                    next_action=item.get('next_action') or 'Check with Signzy that nothing completed, then Reset this step',
                    age_hours=None if since is None else round((now - since) / 3600, 1))
    # full-journey (admin fix 7): every stuck or unknown background-check step is listed here too, one
    # row per member and step, so this page and Verification & errors agree. These are NOT reset here:
    # an unknown court/FIR search may already have been charged and a reset could re-run a paid search.
    # The row says why and what to do instead.
    seen = {(i['user_id'], i['step']) for i in out}
    for row in auth_sessions.sql(conn, '''SELECT user_id, operation, state, updated_at FROM "BgvRequest"
                                          WHERE state IN ('outcome_unknown','needs_review')''').fetchall():
        row = dict(row)
        key = (row['user_id'], row['operation'])
        if key in seen:
            continue
        seen.add(key)
        since = _epoch(row['updated_at'])
        unknown = row['state'] == 'outcome_unknown'
        out.append({'user_id': row['user_id'], 'step': row['operation'], 'state': row['state'],
                    'label': BGV_LABELS.get(row['operation'], row['operation'].replace('_', ' ')), 'provider': 'Signzy',
                    'resettable': False,
                    'why_not': ('The provider may already have run and charged this search; a reset could repeat a paid search.' if unknown
                                else 'This result is waiting for a person to review it, not stuck.'),
                    'next_action': ('Ask Signzy for the result of this request, then record it (Verification & errors › Check again)' if unknown
                                    else 'Review it on Verification & errors (satisfied / not satisfied)'),
                    'age_hours': None if since is None else round((now - since) / 3600, 1)})
    out.sort(key=lambda m: (not m.get('resettable'), -(m['age_hours'] or 0)))
    return out[:200]


def _unavailable_reason(conn, row):
    """Catalogue code and plain next step for an 'unavailable' DigiLocker session. Error code only:
    never provider text or member data. Nothing is sent to the provider."""
    import digilocker_signup
    from signzy.errors import action
    try:
        code = digilocker_signup.issue_code(row) or 'unknown'
    except Exception:
        code = 'unknown'      # evidence key not available here: still list the member
    paused = None
    if code in digilocker_signup.OPERATOR_REFUSALS:
        try:
            cfg = digilocker_signup.configuration(row['user_id'])
            if cfg.environment == row.get('environment'):
                paused = not digilocker_signup.operator_refusal_cleared(conn, cfg, row)
        except Exception:
            paused = None
    reason = 'Signzy refused the request: ' + code
    if paused is True:
        nxt = 'Signzy pause still active: resolve it on Signzy pauses; the member can then start a new link'
    elif paused is False:
        nxt = 'Signzy pause resolved: the member can start a new link from the app (Reset only if they still cannot)'
    elif code in digilocker_signup.RETRY_AFTER_COOLDOWN:
        nxt = 'Temporary: the member can start a new link after the cooldown'
    else:
        nxt = action(code)['next_action'] if code != 'unknown' else 'Check Signzy pauses and Provider status, then Reset this step if needed'
    return {'reason': reason, 'error_code': code, 'pause_active': paused, 'next_action': nxt}


BGV_LABELS = {'individual_search': 'Criminal court search', 'individual_result': 'Criminal court result', 'fir_search': 'FIR search',
              'fir_result': 'FIR result', 'digilocker_details': 'DigiLocker documents (PAN)', 'current_employer': 'Employment'}


def history(conn, limit=50):
    rows = auth_sessions.sql(conn, 'SELECT user_id, step, provider, previous_state, reason, actor, created_at FROM "VerificationReset" ORDER BY created_at DESC').fetchall()
    return [dict(r) for r in rows[:limit]]


def reset(conn, actor, user_id, step, reason, provider_checked):
    if step not in STEPS:
        raise ApiError('validation_error', 'Unknown verification step.')
    if provider_checked is not True:
        raise ApiError('validation_error', 'Confirm you checked with the provider first.')
    # quick-fixes bug 3 (owner, 2 Dec): optional reason, default stored when empty, at most 1,000 characters.
    import admin_reason
    reason = admin_reason.clean(reason, 'reset')
    now = int(time.time())
    stamp = datetime.now(timezone.utc).isoformat()
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, user_id)
        if step == 'digilocker':
            row = _latest_digilocker(conn, user_id)
            if not row or not _stuck_digilocker(row, now):
                raise ApiError('state_conflict', 'This step is not stuck any more. Refresh the list.', 409)
            # 'reset' ends the old link: the member can create a new one (daily limit applies).
            changed = auth_sessions.sql(conn, 'UPDATE "DigiLockerSession" SET state=?, cooldown_until=NULL, expires_at=?, updated_at=? WHERE id=? AND state=?',
                                        ('reset', stamp, stamp, row['id'], row['state']))
        else:
            row = db.fetch_one(conn, 'LivenessSession', id=user_id)
            if not row or not _stuck_liveness(row, now):
                raise ApiError('state_conflict', 'This step is not stuck any more. Refresh the list.', 409)
            changed = auth_sessions.sql(conn, 'UPDATE "LivenessSession" SET state=?, protected_session=NULL, updated_at=? WHERE id=? AND state=?',
                                        ('reset', stamp, user_id, row['state']))
        if changed.rowcount != 1:
            raise ApiError('state_conflict', 'This step changed while you were looking. Refresh the list.', 409)
        auth_sessions.sql(conn, 'INSERT INTO "VerificationReset" (id, user_id, step, provider, previous_state, reason, actor, created_at) VALUES (?,?,?,?,?,?,?,?)',
                          (uuid.uuid4().hex, user_id, step, STEPS[step][1], row['state'], reason.strip(), actor, now))
    return {'user_id': user_id, 'step': step, 'previous_state': row['state'], 'state': 'reset'}
