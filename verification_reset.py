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
STEPS = {'digilocker': ('DigiLocker (Aadhaar)', 'Signzy DigiLocker'),
         'liveness': ('Live face check', 'Signzy liveness')}
DIGILOCKER_STUCK = ('outcome_unknown', 'creating', 'retrieving')
# digilocker-stuck (2 Dec): a DigiLocker session that ended 'unavailable' (Signzy answered with an
# error status, so nothing ran there) is listed too, with its catalogue reason, so the owner sees
# members held up by a provider refusal. Resetting it only lets the member start a new link; the
# Signzy pause, cooldown, daily limit and payment rule still apply when they do.
DIGILOCKER_UNAVAILABLE = 'unavailable'
# dec3 phone fixes (owner, 3 Dec, A4): 'expired' (and the new 'abandoned' / 'failed') are the member's own
# unfinished face check: the member starts a fresh one from the app, so they are never "stuck: can be reset".
LIVENESS_STUCK = ('unknown', 'creating', 'retrieving')


def _epoch(value):
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return int((moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp())


def _member_can_retry(row):
    """dec3 (A4): an 'unavailable' session the member restarts by themselves (a temporary provider answer or
    a session they did not finish): not a stuck step, never listed for a reset."""
    import digilocker_signup
    try:
        code = digilocker_signup.issue_code(row)
    except Exception:   # noqa: BLE001 - evidence key not available: keep listing it
        return False
    return code in digilocker_signup.RETRY_AFTER_COOLDOWN or code == 'session_incomplete'


def _stuck_digilocker(row, now):
    if row['state'] == 'outcome_unknown':
        return True
    if row['state'] == DIGILOCKER_UNAVAILABLE:
        return not _member_can_retry(row)
    since = _epoch(row['updated_at'])
    return row['state'] in ('creating', 'retrieving') and since is not None and now - since > STALLED_SECONDS


def _stuck_liveness(row, now):
    if row['state'] == 'unknown':          # dec3 (A4): 'expired' is the member's own Try again, not stuck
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
    import signzy_guard
    configured = signzy_guard.configured_environment()
    for item in out:
        source = _latest_digilocker(conn, item['user_id']) if item['step'] == 'digilocker' else db.fetch_one(conn, 'LivenessSession', id=item['user_id'])
        since = _epoch(source['updated_at']) if source else None
        item['last_attempt'] = last_attempt(item['step'], source)
        item.update(label=STEPS[item['step']][0], provider=STEPS[item['step']][1], resettable=True,
                    next_action=item.get('next_action') or 'Check with Signzy that nothing completed, then Reset this step',
                    age_hours=None if since is None else round((now - since) / 3600, 1))
        # 4 Dec: a step held up only by an active Signzy pause is not stuck. The member continues by themselves
        # when the pause clears, so it is never offered for a reset; it is listed as "Waiting for Signzy" (credits:
        # "Waiting for Signzy credits") with the exact pause code. Outcome unknown stays stuck whatever the pause.
        pause = paused_step(conn, item['step'], item['state'], (source or {}).get('environment') or configured, now)
        if pause:
            item.update(resettable=False, waiting_for_signzy=True, waiting=signzy_guard.waiting_label(pause['error_code']),
                        pause_code=pause['error_code'],
                        why_not='An active Signzy pause holds this step; the member continues by themselves when it ends.')
            if item['state'] != DIGILOCKER_UNAVAILABLE:   # an unavailable row already names the pause in its own next step
                item['next_action'] = ('Ask Signzy to add credits; the step continues automatically' if signzy_guard.is_credits(pause['error_code'])
                                       else 'Resolve the pause on Signzy pauses; the step continues automatically')
    # full-journey (admin fix 7): every stuck or unknown background-check step is listed here too, one
    # row per member and step, so this page and Verification & errors agree. These are NOT reset here:
    # an unknown court/FIR search may already have been charged and a reset could re-run a paid search.
    # The row says why and what to do instead.
    seen = {(i['user_id'], i['step']) for i in out}
    import bgv_policy
    employment = bgv_policy.employment_check_enabled()
    for row in auth_sessions.sql(conn, '''SELECT user_id, operation, state, updated_at FROM "BgvRequest"
                                          WHERE state IN ('outcome_unknown','needs_review')''').fetchall():
        row = dict(row)
        if not employment and row['operation'] in bgv_policy.EMPLOYMENT_OPERATIONS:
            continue                                  # employment screening switched off: not a review item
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


NEVER_PAUSE_EXPLAINED = {'outcome_unknown', 'unknown'}   # the provider may have run: needs a person, pause or not


def paused_step(conn, step, state, environment=None, now=None):
    """4 Dec: the active Signzy pause that explains why this step is held, or None. Never for an outcome
    that is unknown (the provider may already have run it). Shared with the admin stuck views."""
    import signzy_guard
    if step not in signzy_guard.STEP_OPERATIONS or state in NEVER_PAUSE_EXPLAINED:
        return None
    return signzy_guard.pause_for(conn, signzy_guard.STEP_OPERATIONS[step], environment, now)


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


# dec3 phone fixes (owner, 3 Dec, A3): the last provider attempt of a stuck step, shown on the member's card and
# kept with the reset. Codes and the provider's own error line only: HTTP status, catalogue error code, the
# provider message (redacted by signzy.errors.provider_message: no digits, e-mails or links, <=160 chars) and
# the provider trace id. Never names, Aadhaar data, photos or result fields.
import re as _re
_TRACE = _re.compile(r'[A-Za-z0-9._:-]{1,120}')
LAST_MARK = '\n[last attempt] '


def last_attempt(step, row):
    if not row or not row.get('protected_result'):
        return None
    try:
        from bgv_app import Protection
        saved = Protection().open(row['protected_result'])
    except Exception:   # noqa: BLE001 - no key here: nothing to show
        return None
    summary = (saved.get('provider_issue') if step == 'digilocker' else saved.get('summary')) or {}
    evidence = saved.get('evidence') or {}
    headers = ((evidence.get('provider_response') or {}).get('headers') or {}) if isinstance(evidence, dict) else {}
    trace = summary.get('trace_id') or next((headers.get(k) for k in ('x-request-id', 'x-trace-id', 'trace-id') if headers.get(k)), None)
    status = summary.get('http_status')
    from signzy.errors import provider_message
    message = summary.get('provider_message') or (saved.get('provider_detail') or {}).get('message')
    if not message and isinstance(evidence, dict):
        message = provider_message((evidence.get('provider_response') or {}).get('json'))
    message = provider_message({'message': message}) if isinstance(message, str) else None
    out = {'http_status': status if isinstance(status, int) else None,
           'error_code': summary.get('error_code') if isinstance(summary.get('error_code'), str) else None,
           'provider_message': message,
           'trace_id': str(trace) if trace and _TRACE.fullmatch(str(trace)) else None,
           'at': row.get('updated_at')}
    return out if any(out[k] for k in ('http_status', 'error_code', 'provider_message', 'trace_id')) else None


def attempt_line(item):
    if not item:
        return ''
    parts = [f"HTTP {item['http_status']}" if item.get('http_status') else 'no HTTP answer', item.get('error_code') or 'no error code']
    if item.get('provider_message'):
        parts.append('"' + item['provider_message'] + '"')
    if item.get('trace_id'):
        parts.append('trace ' + item['trace_id'])
    return ' · '.join(parts)


BGV_LABELS = {'individual_search': 'Criminal court search', 'individual_result': 'Criminal court result', 'fir_search': 'FIR search',
              'fir_result': 'FIR result', 'digilocker_details': 'DigiLocker documents (PAN)', 'current_employer': 'Employment'}


def history(conn, limit=50):
    rows = auth_sessions.sql(conn, 'SELECT user_id, step, provider, previous_state, reason, actor, created_at FROM "VerificationReset" ORDER BY created_at DESC').fetchall()
    out = []
    for r in rows[:limit]:
        r = dict(r)
        reason, _, last = (r.get('reason') or '').partition(LAST_MARK)
        r.update(reason=reason, last_attempt=last or None)
        out.append(r)
    return out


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
        # dec3 (A3): the reset keeps the last attempt (status, code, provider line, trace id) with the record;
        # the session row itself is kept too (only its link is closed).
        last = last_attempt(step, row)
        line = attempt_line(last)
        auth_sessions.sql(conn, 'INSERT INTO "VerificationReset" (id, user_id, step, provider, previous_state, reason, actor, created_at) VALUES (?,?,?,?,?,?,?,?)',
                          (uuid.uuid4().hex, user_id, step, STEPS[step][1], row['state'], reason.strip() + (LAST_MARK + line if line else ''), actor, now))
    return {'user_id': user_id, 'step': step, 'previous_state': row['state'], 'state': 'reset', 'last_attempt': last}
