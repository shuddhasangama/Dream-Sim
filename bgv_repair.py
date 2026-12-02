"""bgv-results (2 Dec): the owner's safe repair and person-review actions for background checks.

recheck_result(): an outcome_unknown court/FIR RESULT row.
  1. Stored evidence exists (the provider answer was sealed before the comparison failed):
     re-evaluate it with bgv_result_policy.legal(). No provider call at all.
  2. No stored evidence, and the row provably never reached Signzy (the 2 Dec bug signature: its
     snapshot carried the search's provider_operation, which work_one refused before any call, or
     the stored note says the request was not sent): queue the FIRST result lookup for the existing
     search id. This is not a re-send. The paid search (individual_search / fir_search) is never queued.
  3. Anything else stays manual: the lookup may already have reached Signzy.
review_check(): Satisfied / Not satisfied / Waive for checks that need a person (employment,
  DigiLocker documents), through bgv_policy.review() with the current evidence chosen automatically.
Every action is owner-only and audited by the caller; after each one self_signup.reconcile() runs.
Plain states only: never provider bodies, documents or member identity values.
"""
import json

import auth_sessions
import db
from api_contract import ApiError

RESULT_OPS = {'individual_result': ('court', 'Court record check'), 'fir_result': ('fir', 'FIR check')}
SEARCH_OF = {'individual_result': 'individual_search', 'fir_result': 'fir_search'}
REVIEWABLE = {'employment': ('current_employer', 'current_employer', 'Employment'),
              'documents': ('digilocker_details', 'identity_details', 'DigiLocker documents (PAN)')}
PERSON_STATES = {'current_employer': {'not_confirmed', 'needs_review', 'history_available', 'record_available', 'employment_mismatch'},
                 'digilocker_details': {'needs_review'}}
DECISIONS = {'satisfied', 'not_satisfied', 'waived'}

PLAIN = {'verified': 'Passed', 'outcome_unknown': 'Result not received', 'needs_review': 'Needs a person to review',
         'not_confirmed': 'Not confirmed by the source', 'history_available': 'Only past employment found',
         'record_available': 'Employer found, nothing declared', 'employment_mismatch': 'Different employer found',
         'queued': 'Waiting to run', 'processing': 'Running now', 'pending': 'Partner still working',
         'result_available': 'Search done, result lookup next', 'unavailable': 'Could not run',
         'reviewed_satisfied': 'Reviewed: satisfied', 'reviewed_not_satisfied': 'Reviewed: not satisfied',
         'waived': 'Waived by the owner', 'not_started': 'Not started', 'partially_verified': 'Partly matched'}


def _reason(reason):
    if not isinstance(reason, str) or not 10 <= len(reason.strip()) <= 300:
        raise ApiError('validation_error', 'Give a reason of 10 to 300 characters.')
    return reason.strip()


def _latest(conn, uid, operation):
    rows = [r for r in db.fetch_all(conn, 'BgvRequest', user_id=uid, operation=operation)]
    return max(rows, key=lambda r: r['created_at']) if rows else None


def _attempts(conn, rid):
    return sorted(db.fetch_all(conn, 'BgvAttempt', request_id=rid), key=lambda r: r['created_at'], reverse=True)


def _evidence(row, protection):
    """The sealed provider answer of this row, or None. Never leaves this module."""
    if not row.get('protected_result'):
        return None
    try:
        return protection.open(row['protected_result'])
    except Exception:   # noqa: BLE001 - an unreadable seal is treated as no evidence (manual)
        return None


def never_sent(conn, row, protection):
    """True only with proof that no request for this row reached Signzy."""
    if _attempts(conn, row['id']) or row.get('protected_result'):
        evidence = _evidence(row, protection)
        return bool(evidence) and evidence.get('provider_request_sent') is False and not evidence.get('provider_response')
    try:
        snapshot = protection.open(row['protected_input'])
    except Exception:   # noqa: BLE001
        return False
    # The 2 Dec bug signature: work_one refused this mapping before any provider call.
    return bool(snapshot.get('source_request_id')) and snapshot.get('provider_operation') == SEARCH_OF[row['operation']]


def recheck_options(conn, row, protection):
    if row['operation'] not in RESULT_OPS or row['state'] != 'outcome_unknown':
        return None
    evidence = _evidence(row, protection)
    if evidence and (evidence.get('provider_response') or {}).get('http_status') in (200, 202):
        return 'reevaluate'
    if never_sent(conn, row, protection):
        return 'first_lookup'
    return 'manual'


def recheck_result(conn, uid, request_id, reason):
    import bgv_app
    reason = _reason(reason)
    protection = bgv_app.Protection()
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)
        row = db.fetch_one(conn, 'BgvRequest', id=request_id, user_id=uid)
        if not row or row['operation'] not in RESULT_OPS:
            raise ApiError('not_found', 'Result check not found for this member.', 404)
        if row['state'] != 'outcome_unknown':
            raise ApiError('state_conflict', 'This result is not waiting for a re-check any more. Refresh.', 409)
        how = recheck_options(conn, row, protection)
        if how == 'reevaluate':
            from signzy.client import OPERATIONS
            from verification_progress import record_dates
            import bgv_result_policy
            provider = _evidence(row, protection)['provider_response']
            summary = OPERATIONS[row['operation']].summarize(provider['http_status'], provider.get('json'))
            state, extra = bgv_result_policy.legal(conn, row, summary, protection)
            public = {'fields': {}, **extra, 'repaired': 'reevaluated_stored_result'}
            record_dates(public, state, bgv_app.stamp())
            changed = auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET state=?,summary_json=?,updated_at=? WHERE id=? AND state=?',
                                        (state, json.dumps(public), bgv_app.stamp(), row['id'], 'outcome_unknown'))
        elif how == 'first_lookup':
            snapshot = protection.open(row['protected_input'])
            snapshot['provider_operation'] = row['operation']      # the result lookup, never the paid search
            state = 'queued'
            changed = auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET state=?,protected_input=?,summary_json=?,updated_at=? WHERE id=? AND state=?',
                                        (state, protection.seal(snapshot), json.dumps({'message': 'Result lookup queued by the owner.', 'repaired': 'first_lookup_queued'}),
                                         bgv_app.stamp(), row['id'], 'outcome_unknown'))
        else:
            raise ApiError('manual_check_required', 'This lookup may already have reached Signzy. Ask Signzy for the result of this case; it cannot be re-run here.', 409)
        if changed.rowcount != 1:
            raise ApiError('state_conflict', 'This result changed while you were looking. Refresh.', 409)
    return {'request_id': row['id'], 'operation': row['operation'], 'mode': how, 'state': state,
            'reason_recorded': bool(reason), **after_action(conn, uid)}


def _source(conn, uid, operation, case_check_id):
    """Current evidence for bgv_policy.review: the newest attempt of the newest request, or for
    DigiLocker documents the completed DigiLocker session of the same check."""
    if operation == 'digilocker_details':
        sessions = [s for s in db.fetch_all(conn, 'DigiLockerSession', user_id=uid, case_check_id=case_check_id) if s['state'] == 'complete']
        return max(sessions, key=lambda s: s['created_at'])['id'] if sessions else None
    import bgv_policy
    requests = [r for r in db.fetch_all(conn, 'BgvRequest', user_id=uid, case_check_id=case_check_id) if r['operation'] != 'digilocker_details']
    latest = bgv_policy.newest_first(requests)[0] if requests else None
    if not latest or latest['operation'] != operation:
        return None
    attempts = bgv_policy.newest_first(db.fetch_all(conn, 'BgvAttempt', request_id=latest['id']))
    return attempts[0]['id'] if attempts else None


def review_check(conn, uid, check, decision, reason, actor):
    import bgv_policy
    reason = _reason(reason)
    if check not in REVIEWABLE or decision not in DECISIONS:
        raise ApiError('validation_error', 'Choose the check and Satisfied, Not satisfied or Waive.')
    operation, key, label = REVIEWABLE[check]
    user = db.fetch_one(conn, 'User', id=uid)
    case_check = db.fetch_one(conn, 'BgvCaseCheck', case_id=user.get('active_bgv_case_id'), check_definition_id=key) if user and user.get('active_bgv_case_id') else None
    if not case_check:
        raise ApiError('not_found', 'This member has no ' + label + ' check in their plan.', 404)
    row = _latest(conn, uid, operation)
    if decision != 'waived':
        if not row or row['state'] not in PERSON_STATES[operation]:
            raise ApiError('state_conflict', label + ' is not waiting for a person to review it.', 409)
    source = None if decision == 'waived' else _source(conn, uid, operation, case_check['id'])
    if decision != 'waived' and not source:
        raise ApiError('state_conflict', 'There is no current evidence to review for ' + label + '.', 409)
    try:
        result = bgv_policy.review(conn, case_check['id'], source, decision, reason, actor)
    except ValueError:
        raise ApiError('state_conflict', label + ' cannot be reviewed in its current state. Refresh.', 409) from None
    return {'check': check, 'decision': decision, 'review_id': result['review_id'], **after_action(conn, uid)}


def after_action(conn, uid):
    import self_signup
    try:
        self_signup.reconcile(conn, uid)
        note = None
    except Exception as exc:   # noqa: BLE001 - the action stands; reconcile runs again when the member opens the app
        import provider_failure
        provider_failure.step_failed('bgv_repair', 'reconcile', exc, uid, 'unchanged')
        note = 'Saved. The overall state updates when the member next opens the app.'
    status = member_checks(conn, uid)
    return {'overall': status['overall'], 'overall_label': status['overall_label'], **({'note': note} if note else {})}


def member_checks(conn, uid):
    """Plain state + next step + allowed owner actions per background check. No evidence values."""
    import bgv_app
    import bgv_policy
    user = db.fetch_one(conn, 'User', id=uid)
    if not user:
        raise ApiError('not_found', 'Member not found.', 404)
    stats = json.loads(user.get('stats_json') or '{}')
    try:
        protection = bgv_app.Protection()
    except Exception:   # noqa: BLE001 - shown as "setting missing" by the caller
        protection = None
    reviews = {c['key']: c.get('state') for c in bgv_policy.view(conn, uid).get('checks', [])}
    salaried = stats.get('employment_category') == 'Salaried'
    out = []
    for operation, (key, label) in RESULT_OPS.items():
        row = _latest(conn, uid, operation)
        search = _latest(conn, uid, SEARCH_OF[operation])
        state = row['state'] if row else (search['state'] if search else 'not_started')
        actions, nxt = [], None
        if row and state == 'outcome_unknown':
            how = recheck_options(conn, row, protection) if protection else 'manual'
            if how in ('reevaluate', 'first_lookup'):
                actions = ['recheck']
                nxt = ('Re-check result: reads the saved answer again, no call to Signzy' if how == 'reevaluate'
                       else 'Re-check result: the lookup never reached Signzy, so it runs once now (the paid search is not repeated)')
            else:
                nxt = 'Ask Signzy for the result of this case; it may already have been fetched'
        elif state == 'verified':
            nxt = 'Nothing to do'
        elif state == 'needs_review':
            nxt = 'Possible records returned: review them with the partner before deciding'
        elif state in ('queued', 'processing', 'pending', 'result_available'):
            nxt = 'Running: nothing to do yet'
        out.append({'check': key, 'label': label, 'operation': operation, 'request_id': row['id'] if row else None,
                    'state': state, 'plain': PLAIN.get(state, state.replace('_', ' ').capitalize()),
                    'required': True, 'actions': actions, 'next_step': nxt or 'Nothing to do yet'})
    for check, (operation, key, label) in REVIEWABLE.items():
        row = _latest(conn, uid, operation)
        state = row['state'] if row else 'not_started'
        reviewed = reviews.get(key)
        shown = reviewed if reviewed in ('reviewed_satisfied', 'reviewed_not_satisfied', 'waived') else state
        actions = []
        if row and state in PERSON_STATES[operation] and shown == state:
            actions = ['satisfied', 'not_satisfied', 'waived']
        nxt = ('Decide: Satisfied, Not satisfied or Waive' if actions else
               'Nothing to do' if shown in ('verified', 'reviewed_satisfied', 'waived') else
               'The member must act: they were told what to do' if shown == 'reviewed_not_satisfied' else 'Nothing to do yet')
        out.append({'check': check, 'label': label, 'operation': operation, 'request_id': row['id'] if row else None,
                    'state': shown, 'plain': PLAIN.get(shown, shown.replace('_', ' ').capitalize()),
                    'required': check == 'employment' and salaried, 'actions': actions, 'next_step': nxt})
    verified = user.get('bgv_status') == 'verified'
    missing = [c['label'] for c in out if c['required'] and not (c['state'] in ('verified', 'reviewed_satisfied') or (c['check'] == 'employment' and c['state'] == 'waived'))]
    return {'user_id': uid, 'overall': 'verified' if verified else 'in_progress',
            'overall_label': 'Verified' if verified else ('Waiting for: ' + ', '.join(missing) if missing else 'All checks passed; other steps still open'),
            'checks': out, 'environment_note': 'Sandbox results stay labelled sandbox.'}


# ---- bgv-results "Verification page" (owner, 2 Dec 12:07): who needs what, in plain words ----
BOARD_LIMIT = 200
CHECK_WORDS = {
    'outcome_unknown': ('Result not collected', 'action'), 'verified': ('Done', 'done'), 'reviewed_satisfied': ('Done (reviewed)', 'done'),
    'waived': ('Waived', 'done'), 'needs_review': ('Waiting for review', 'action'), 'not_confirmed': ('No employment record found', 'action'),
    'history_available': ('Only a past employer found', 'action'), 'record_available': ('Employer found, nothing declared', 'action'),
    'employment_mismatch': ('Different employer found', 'action'), 'reviewed_not_satisfied': ('Not satisfied: member told', 'failed'),
    'queued': ('Working… (Signzy)', 'working'), 'processing': ('Working… (Signzy)', 'working'), 'pending': ('Working… (Signzy)', 'working'),
    'result_available': ('Working… (Signzy)', 'working'), 'unavailable': ('Could not run', 'failed'), 'not_started': ('Not started', 'idle'),
}
CHECK_LABELS = {'court': 'Court record', 'fir': 'FIR', 'employment': 'Employment', 'documents': 'DigiLocker details'}
BLOCKERS = {'court': 'Court result not collected', 'fir': 'FIR result not collected',
            'employment': 'Employment needs review', 'documents': 'DigiLocker details need review'}
NO_RESET = {'court': 'A reset could repeat a paid search; use Re-check result.',
            'fir': 'A reset could repeat a paid search; use Re-check result.',
            'employment': 'Employment is decided by a person; use Satisfied, Not satisfied or Waive.',
            'documents': 'DigiLocker details are decided by a person; use Satisfied or Not satisfied.'}
BOARD_RULE = ("Distinct members. Each member is counted once, in the first group that applies: "
              "waiting for the team, failed, working, member's turn.")


def _epoch(value):
    from datetime import datetime, timezone
    if value in (None, ''):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return int((moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp())


def waited(seconds):
    """'2 h' / '1 day 4 h' / '35 min'; never '0 days'."""
    if seconds is None:
        return None
    seconds = max(0, int(seconds))
    days, rest = divmod(seconds, 86400)
    hours, minutes = rest // 3600, (rest % 3600) // 60
    if days:
        return f"{days} day{'s' if days != 1 else ''}" + (f' {hours} h' if hours else '')
    if hours:
        return f'{hours} h'
    return f'{max(minutes, 1)} min'


def _masked_phone(conn, uid):
    row = auth_sessions.sql(conn, 'SELECT phone FROM "Account" WHERE user_id = ?', (uid,)).fetchone()
    if not row or not row['phone']:
        return None
    try:
        import member_crypto
        value = member_crypto.open_quiet(row['phone'], '') or ''
    except Exception:   # noqa: BLE001 - no key: show nothing, never the sealed value
        value = ''
    digits = ''.join(ch for ch in str(value) if ch.isdigit())
    return (digits[-10:-8] + '••••' + digits[-2:]) if len(digits) >= 4 else None


def _stage(conn, uid, user):
    """The member's current step and whose turn it is ('member' / 'working' / 'team' / 'done' / None)."""
    if user.get('bgv_status') == 'verified':
        return 'Verified', 'done'
    paid = any(r['payment_status'] == 'captured' and (r.get('refund_status') or 'none') == 'none'
               for r in db.fetch_all(conn, 'BillingPurchase', user_id=uid, product='verification'))
    sessions = sorted(db.fetch_all(conn, 'DigiLockerSession', user_id=uid), key=lambda r: r['created_at'], reverse=True)
    if not any(s['state'] == 'complete' for s in sessions):
        latest = sessions[0]['state'] if sessions else None
        if latest in ('creating', 'retrieving'):
            return 'DigiLocker', 'working'
        if latest == 'outcome_unknown':
            return 'DigiLocker', 'team'
        return ('DigiLocker' if (paid or sessions) else 'Payment'), 'member'
    face = db.fetch_one(conn, 'LivenessSession', id=uid)
    state = face['state'] if face else None
    if state != 'matched':
        if state in ('queued_create', 'creating', 'queued_get', 'retrieving'):
            return 'Live face check', 'working'
        return 'Live face check', 'team' if state == 'unknown' else 'member'
    return 'Background checks', None


def board(conn, now=None, can_act=False):
    """Admin › Verification & errors: members waiting on the team (with the owner actions), members in
    progress (no action needed) and summary counts. Distinct members, plain words, no provider text."""
    import time as _time
    now = int(now or _time.time())
    users = [dict(r) for r in auth_sessions.sql(conn, 'SELECT id, stats_json, bgv_status, journey_state FROM "User" WHERE journey_state = ? OR bgv_status = ?',
                                                ('onboarding', 'verified')).fetchall()]
    needs, progress = [], []
    counts = {'verified_today': 0, 'waiting_for_team': 0, 'members_turn': 0, 'working': 0, 'failed': 0}
    day_start = now - (now + 19800) % 86400                       # midnight IST
    # Resets merged (owner, 2 Dec): a Reset button only where verification_reset allows it (stalled or
    # unavailable DigiLocker, a stuck face check). Never for background-check results: see NO_RESET.
    import verification_reset
    resettable = {}
    for item in verification_reset.candidates(conn, now):
        if item.get('resettable') and item['step'] in verification_reset.STEPS:
            resettable.setdefault(item['user_id'], []).append(
                {'step': item['step'], 'label': item['label'], 'state': item['state'], 'reason': item.get('reason'),
                 'next_action': item.get('next_action'), 'age_hours': item.get('age_hours')})
    for user in users:
        uid = user['id']
        stats = json.loads(user.get('stats_json') or '{}')
        requests = db.fetch_all(conn, 'BgvRequest', user_id=uid)
        touched = bool(requests or db.fetch_all(conn, 'DigiLockerSession', user_id=uid))
        if user['bgv_status'] == 'verified':
            last = max([_epoch(r['updated_at']) or 0 for r in requests] or [0])
            if touched and last >= day_start:
                counts['verified_today'] += 1
            continue
        if not touched and not stats.get('signup_submitted'):
            continue
        stage, turn = _stage(conn, uid, user)
        checks = member_checks(conn, uid)['checks'] if stage == 'Background checks' else []
        rows, waits, blockers = [], [], []
        for c in checks:
            words, tone = CHECK_WORDS.get(c['state'], (c['plain'], 'idle'))
            actions = [a for a in c['actions'] if not (c['check'] == 'documents' and a == 'waived')]
            if tone == 'action' and not actions:
                tone = 'team'                                     # needs a person, but no safe button (manual)
            if c['check'] == 'employment' and not c['required'] and tone in ('action', 'team'):
                tone = 'info'                                     # not salaried: never blocks
            rows.append({'check': c['check'], 'label': CHECK_LABELS[c['check']], 'words': words, 'tone': tone,
                         'actions': actions if (can_act and tone == 'action') else [], 'request_id': c['request_id'],
                         'next_step': c['next_step'], 'required': c['required'], 'no_reset': NO_RESET[c['check']]})
            if tone in ('action', 'team'):
                blockers.append(BLOCKERS[c['check']])
                row = _latest(conn, uid, c['operation'])
                if row and _epoch(row['updated_at']):
                    waits.append(_epoch(row['updated_at']))
        resets = resettable.get(uid, []) if can_act else []
        for item in resettable.get(uid, []):
            blockers.append(item['label'] + ' stuck: can be reset')
            if item.get('age_hours') is not None:
                waits.append(now - int(item['age_hours'] * 3600))
        card = {'user_id': uid, 'phone': _masked_phone(conn, uid), 'city': stats.get('city') or None, 'stage': stage,
                'checks': rows, 'blockers': blockers, 'resets': resets}
        if blockers:
            since = min(waits) if waits else None
            card.update(waiting_since=since, waiting=waited(now - since) if since else None)
            needs.append(card); counts['waiting_for_team'] += 1
            continue
        failed = any(r['tone'] == 'failed' for r in rows)
        working = turn == 'working' or any(r['tone'] == 'working' for r in rows)
        card['turn'] = 'failed' if failed else 'working' if working else 'team' if turn == 'team' else 'member' if turn == 'member' else 'working'
        counts[{'failed': 'failed', 'working': 'working', 'team': 'waiting_for_team', 'member': 'members_turn'}[card['turn']]] += 1
        progress.append(card)
    needs.sort(key=lambda c: c.get('waiting_since') or now)
    return {'needs_action': needs[:BOARD_LIMIT], 'in_progress': progress[:BOARD_LIMIT], 'counts': counts, 'can_act': can_act,
            'rule': BOARD_RULE, 'truncated': len(needs) > BOARD_LIMIT or len(progress) > BOARD_LIMIT}
