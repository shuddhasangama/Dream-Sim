"""speed-verify Part B: where each member is in identity verification, for the admin
dashboard ("Verification & errors" section, owner and support).

Read only. One row per member still in onboarding: the step they are on, its state, since
when, and what is blocking it (stalled call, cooldown, link expired, provider pause code).
Internal user ids only; no names, phone numbers, Aadhaar data, photos or provider text."""
import json
import time
from datetime import datetime, timezone

import auth_sessions

STALLED_SECONDS = 600          # same rule as verification_progress.stalled
LIMIT = 200


def _rows(conn, sql, args=()):
    return [dict(r) for r in auth_sessions.sql(conn, sql, args).fetchall()]


def _epoch(value):
    if value in (None, ''):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _latest(rows, key='user_id', stamp='updated_at'):
    out = {}
    for r in rows:
        k = r[key]
        if k not in out or (_epoch(r.get(stamp)) or 0) > (_epoch(out[k].get(stamp)) or 0):
            out[k] = r
    return out


def _waiting(pause):
    """4 Dec: the plain line for a step held only by an active Signzy pause, with the exact code."""
    import signzy_guard
    return f"{signzy_guard.waiting_label(pause['error_code']).lower()} ({pause['error_code']})"


def place(user, digilocker, face, requests, now, pause=None):
    """The one step a member is on, with its state and blocker. Pure: tested directly.
    pause(step, state) -> the active Signzy pause explaining that step, or None (4 Dec)."""
    stats = json.loads(user.get('stats_json') or '{}')
    if not digilocker:
        return {'step': 'Aadhaar (DigiLocker)', 'state': 'not started', 'since': None, 'blocker': None}
    state = digilocker['state']
    since = _epoch(digilocker.get('updated_at'))
    if state != 'complete':
        blocker = None
        expires = _epoch(digilocker.get('expires_at'))
        cooldown = _epoch(digilocker.get('cooldown_until'))
        held = pause('digilocker', state) if pause else None
        if state in ('awaiting_consent', 'pending') and expires and now >= expires:
            state, blocker = 'expired', 'link expired: member can create a new one'
        elif held:   # 4 Dec: not stuck; the step continues by itself when the pause ends
            blocker = _waiting(held)
        elif state in ('creating', 'retrieving') and since and now - since > STALLED_SECONDS:
            blocker = 'stalled: provider call interrupted, needs support'
        elif state == 'outcome_unknown':
            blocker = 'outcome unknown: reconcile with Signzy before any retry'
        elif cooldown and now < cooldown:
            blocker = 'cooldown until ' + datetime.fromtimestamp(cooldown, timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
        return {'step': 'Aadhaar (DigiLocker)', 'state': state, 'since': since, 'blocker': blocker}
    if not face or face['state'] != 'matched':
        fstate = face['state'] if face else 'not started'
        fsince = _epoch(face.get('updated_at')) if face else None
        blocker = {'not_matched': 'did not match: support review', 'expired': 'capture expired: support review',
                   'unknown': 'result unknown: support review'}.get(fstate)
        held = pause('liveness', fstate) if pause and fstate not in ('not_matched', 'expired') else None
        if held:
            blocker = _waiting(held)
        return {'step': 'Live face check', 'state': fstate, 'since': fsince, 'blocker': blocker}
    if not stats.get('signup_submitted'):
        return {'step': 'Submit signup', 'state': 'waiting for the member', 'since': since, 'blocker': None}
    open_checks = sorted({r['operation'] + ': ' + r['state'] for r in requests if r['state'] != 'verified'})
    if open_checks:
        latest = max((_epoch(r.get('updated_at')) or 0) for r in requests) or None
        return {'step': 'Background checks', 'state': ', '.join(open_checks)[:200], 'since': latest, 'blocker': None}
    return {'step': 'Final approval', 'state': 'automatic on next app open', 'since': since, 'blocker': None}


def summary(conn, now=None):
    now = int(now or time.time())
    users = _rows(conn, 'SELECT id, stats_json, bgv_status, journey_state FROM "User" WHERE journey_state = ? AND bgv_status <> ?',
                  ('onboarding', 'verified'))
    if not users:
        return {'members': [], 'by_step': [], 'truncated': False}
    digi = _latest(_rows(conn, 'SELECT user_id, state, updated_at, expires_at, cooldown_until FROM "DigiLockerSession"'))
    face = {r['id']: r for r in _rows(conn, 'SELECT id, state, updated_at FROM "LivenessSession"')}
    reqs = {}
    import bgv_policy
    employment = bgv_policy.employment_check_enabled()
    for r in _rows(conn, 'SELECT user_id, operation, state, updated_at, created_at FROM "BgvRequest" ORDER BY created_at DESC'):
        if not employment and r['operation'] in bgv_policy.EMPLOYMENT_OPERATIONS:
            continue                                    # employment screening switched off: never an open check
        per = reqs.setdefault(r['user_id'], {})
        per.setdefault(r['operation'], r)               # newest per operation
    import signzy_guard
    import verification_reset
    environment = signzy_guard.configured_environment()
    held = {}
    def pause(step, state):   # one lookup per step and state, not one per member
        if (step, state) not in held:
            held[(step, state)] = verification_reset.paused_step(conn, step, state, environment, now)
        return held[(step, state)]
    members = []
    for u in users:
        spot = place(u, digi.get(u['id']), face.get(u['id']), list(reqs.get(u['id'], {}).values()), now, pause)
        members.append({'user_id': u['id'], **spot, 'days': None if not spot['since'] else round((now - spot['since']) / 86400, 1)})
    members.sort(key=lambda m: (m['blocker'] is None, m['since'] or now))   # blocked first, then the longest waiting
    counts = {}
    for m in members:
        counts[m['step']] = counts.get(m['step'], 0) + 1
    return {'members': members[:LIMIT], 'truncated': len(members) > LIMIT,
            'by_step': [{'step': k, 'members': v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]}
