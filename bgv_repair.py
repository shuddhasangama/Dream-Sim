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
from signzy import runtime

import auth_sessions
import launch_controls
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
         'waived': 'Waived by the owner', 'not_started': 'Not started', 'partially_verified': 'Partly matched',
         'overdue': 'Result not ready after 30 min'}
# next-fixes item 1: a court/FIR result Signzy still calls "processing" after the worker's 30-minute automatic window.
OVERDUE = {'court': 'Court result not ready after 30 min', 'fir': 'FIR result not ready after 30 min'}


def _reason(reason, action):
    # quick-fixes bug 3 (owner, 2 Dec): optional reason, default stored when empty, at most 1,000 characters.
    import admin_reason
    return admin_reason.clean(reason, action)


def _latest(conn, uid, operation):
    rows = [r for r in db.fetch_all(conn, 'BgvRequest', user_id=uid, operation=operation, environment=runtime.environment())]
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
    import bgv_app
    if row['operation'] in RESULT_OPS and bgv_app.result_overdue(row):
        return 'poll_again'                     # next-fixes item 1: ask Signzy for the SAME result again, no new search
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
    if not launch_controls.bgv_enabled():
        raise ApiError('verification_paused', 'Background verification is paused.', 409)
    reason = _reason(reason, 'recheck')
    protection = bgv_app.Protection()
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)
        row = db.fetch_one(conn, 'BgvRequest', id=request_id, user_id=uid)
        if not row or row['operation'] not in RESULT_OPS:
            raise ApiError('not_found', 'Result check not found for this member.', 404)
        how = recheck_options(conn, row, protection)
        if row['state'] != 'outcome_unknown' and how != 'poll_again':
            raise ApiError('state_conflict', 'This result is not waiting for a re-check any more. Refresh.', 409)
        if how == 'poll_again':
            state = 'queued'
            changed = auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET state=?,updated_at=?,poll_count=poll_count+1 WHERE id=? AND state=?',
                                        (state, bgv_app.stamp(), row['id'], 'pending'))
        elif how == 'reevaluate':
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


LEGAL_REVIEW = {'court': ('individual_result', 'criminal_court', 'Court record check'), 'fir': ('fir_result', 'fir', 'FIR check')}


def review_check(conn, uid, check, decision, reason, actor):
    import bgv_policy
    import verification_rules
    legal = check in LEGAL_REVIEW
    if (check not in REVIEWABLE and not legal) or decision not in DECISIONS or (legal and decision == 'waived'):
        raise ApiError('validation_error', 'Choose the check and Satisfied, Not satisfied or Waive (court and FIR cannot be waived).')
    if check == 'employment' and not bgv_policy.employment_check_enabled():
        raise ApiError('state_conflict', 'Employment screening is switched off; there is nothing to review.', 409)
    reason = _reason(reason, decision)
    operation, key, label = LEGAL_REVIEW[check] if legal else REVIEWABLE[check]
    rules = verification_rules.current(conn)['rules']
    user = db.fetch_one(conn, 'User', id=uid)
    case_check = db.fetch_one(conn, 'BgvCaseCheck', case_id=user.get('active_bgv_case_id'), check_definition_id=key) if user and user.get('active_bgv_case_id') else None
    if not case_check:
        raise ApiError('not_found', 'This member has no ' + label + ' check in their plan.', 404)
    row = _latest(conn, uid, operation)
    if decision != 'waived':
        reviewable = (PERSON_STATES.get(operation, set()) | ({'needs_review'} if legal else set())
                      | ({'verified'} if verification_rules.needs_manual(rules, check) else set()))
        if not row or row['state'] not in reviewable:
            raise ApiError('state_conflict', label + ' is not waiting for a person to review it.', 409)
    source = None if decision == 'waived' else _source(conn, uid, operation, case_check['id'])
    if decision != 'waived' and not source:
        raise ApiError('state_conflict', 'There is no current evidence to review for ' + label + '.', 409)
    try:
        result = bgv_policy.review(conn, case_check['id'], source, decision, reason, actor)
    except ValueError:
        raise ApiError('state_conflict', label + ' cannot be reviewed in its current state. Refresh.', 409) from None
    return {'check': check, 'decision': decision, 'review_id': result['review_id'], **after_action(conn, uid)}


def approve(conn, uid, reason, actor):
    """quick-fixes item 15: the owner's final human approval (only when that rule is on). Audited by the route."""
    import verification_rules
    import timestamps
    reason = _reason(reason, 'approve')
    if not verification_rules.current(conn)['rules'][verification_rules.FINAL]['enabled']:
        raise ApiError('state_conflict', 'Final human approval is off in Verification rules.', 409)
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)
        user = db.fetch_one(conn, 'User', id=uid)
        if not user:
            raise ApiError('not_found', 'Member not found.', 404)
        if user['bgv_status'] == 'verified':
            raise ApiError('state_conflict', 'This member is already verified.', 409)
        stats = json.loads(user.get('stats_json') or '{}')
        if stats.get('final_approved_at'):
            raise ApiError('state_conflict', 'Already approved. Refresh.', 409)
        stats.update(final_approved_at=timestamps.utc_now_iso(), final_approved_by=actor, final_approval_reason=reason)
        auth_sessions.sql(conn, 'UPDATE "User" SET stats_json=? WHERE id=?', (json.dumps(stats, ensure_ascii=False), uid))
    return {'approved': True, **after_action(conn, uid)}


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
    """Plain state + next step + allowed owner actions per background check. No evidence values.
    quick-fixes item 15: whether each check is required / optional / off and auto / manual comes from the
    owner's Verification rules (verification_rules); the defaults are the behaviour before rules existed."""
    import bgv_app
    import bgv_policy
    import verification_rules
    user = db.fetch_one(conn, 'User', id=uid)
    if not user:
        raise ApiError('not_found', 'Member not found.', 404)
    stats = json.loads(user.get('stats_json') or '{}')
    rules = verification_rules.current(conn)['rules']
    try:
        protection = bgv_app.Protection()
    except Exception:   # noqa: BLE001 - shown as "setting missing" by the caller
        protection = None
    reviews = {c['key']: c.get('state') for c in bgv_policy.view(conn, uid).get('checks', [])}
    out = []
    for operation, (key, label) in RESULT_OPS.items():
        row = _latest(conn, uid, operation)
        search = _latest(conn, uid, SEARCH_OF[operation])
        state = row['state'] if row else (search['state'] if search else 'not_started')
        req = verification_rules.requirement(rules, key, stats)
        manual = verification_rules.needs_manual(rules, key)
        reviewed = reviews.get(verification_rules.STEPS[key]['case_check'])
        review_state = reviewed if reviewed in ('reviewed_satisfied', 'reviewed_not_satisfied') else None
        shown = review_state or state
        actions, nxt = [], None
        overdue = bool(row) and not review_state and bgv_app.result_overdue(row)
        if overdue:
            shown = 'overdue'
        if req == 'off':
            nxt = 'Off in Verification rules: not run and never blocks'
        elif not launch_controls.bgv_enabled() and (overdue or state == 'outcome_unknown'):
            nxt = 'Background verification is paused.'
        elif overdue:
            actions = ['recheck']
            nxt = (OVERDUE[key] + '. Re-check result asks Signzy for it again: the paid search is not repeated'
                   if protection else OVERDUE[key])
        elif row and state == 'outcome_unknown':
            how = recheck_options(conn, row, protection) if protection else 'manual'
            if how in ('reevaluate', 'first_lookup'):
                actions = ['recheck']
                nxt = ('Re-check result: reads the saved answer again, no call to Signzy' if how == 'reevaluate'
                       else 'Re-check result: the lookup never reached Signzy, so it runs once now (the paid search is not repeated)')
            else:
                nxt = 'Ask Signzy for the result of this case; it may already have been fetched'
        elif row and not review_state and (state == 'needs_review' or (state == 'verified' and manual)):
            actions = ['satisfied', 'not_satisfied']
            nxt = ('Always review is on: decide Satisfied or Not satisfied' if state == 'verified'
                   else 'Possible records returned: check them with the partner, then decide Satisfied or Not satisfied')
        elif shown in ('verified', 'reviewed_satisfied'):
            nxt = 'Nothing to do'
        elif state in ('queued', 'processing', 'pending', 'result_available'):
            nxt = 'Running: nothing to do yet'
        plain = PLAIN.get(shown, shown.replace('_', ' ').capitalize())
        if state == 'verified' and manual and not review_state:
            plain = 'Passed: waiting for your review'
        out.append({'check': key, 'label': label, 'operation': operation, 'request_id': row['id'] if row else None,
                    'state': shown, 'raw_state': state, 'review_state': review_state, 'plain': plain,
                    'requirement': req, 'review': rules[key]['review'], 'required': req == 'required',
                    'actions': actions, 'next_step': nxt or 'Nothing to do yet'})
    for check, (operation, key, label) in REVIEWABLE.items():
        if check == 'employment' and not bgv_policy.employment_check_enabled():
            continue                    # switched off: no employment row, review or action; earlier rows stay stored
        row = _latest(conn, uid, operation)
        state = row['state'] if row else 'not_started'
        req = verification_rules.requirement(rules, check, stats)
        manual = verification_rules.needs_manual(rules, check)
        reviewed = reviews.get(key)
        review_state = reviewed if reviewed in ('reviewed_satisfied', 'reviewed_not_satisfied', 'waived') else None
        shown = review_state or state
        actions = []
        if req != 'off' and row and not review_state and (state in PERSON_STATES[operation] or (state == 'verified' and manual)):
            actions = ['satisfied', 'not_satisfied', 'waived']
        nxt = ('Off in Verification rules: never blocks' if req == 'off' else
               'Decide: Satisfied, Not satisfied or Waive' if actions else
               'Nothing to do' if shown in ('verified', 'reviewed_satisfied', 'waived') else
               'The member must act: they were told what to do' if shown == 'reviewed_not_satisfied' else 'Nothing to do yet')
        plain = PLAIN.get(shown, shown.replace('_', ' ').capitalize())
        if state == 'verified' and manual and not review_state:
            plain = 'Passed: waiting for your review'
        out.append({'check': check, 'label': label, 'operation': operation, 'request_id': row['id'] if row else None,
                    'state': shown, 'raw_state': state, 'review_state': review_state, 'plain': plain,
                    'requirement': req, 'review': rules[check]['review'], 'required': req == 'required',
                    'actions': actions, 'next_step': nxt})
    verified = runtime.effective_status(user.get('bgv_status'), stats) == 'verified'
    missing = [c['label'] for c in out if c['required'] and verification_rules.outcome(rules, c['check'], c['raw_state'], c['review_state']) != 'passed']
    final = rules[verification_rules.FINAL]['enabled']
    final_pending = final and not verified and not stats.get('final_approved_at')
    if final_pending:
        missing.append('Final approval')
    return {'user_id': uid, 'overall': 'verified' if verified else 'in_progress',
            'overall_label': 'Verified' if verified else ('Waiting for: ' + ', '.join(missing) if missing else 'All checks passed; other steps still open'),
            'checks': out, 'final_approval': {'enabled': final, 'approved': bool(stats.get('final_approved_at')) or verified,
                                              'can_approve': final_pending and not [m for m in missing if m != 'Final approval']},
            'environment_note': 'Sandbox results stay labelled sandbox.'}


# ---- bgv-results "Verification page" (owner, 2 Dec 12:07): who needs what, in plain words ----
BOARD_LIMIT = 200
FOUND_RECORD = {'needs_review', 'history_available', 'record_available', 'employment_mismatch'}
CHECK_WORDS = {
    'outcome_unknown': ('Result not collected', 'action'), 'verified': ('Done', 'done'), 'reviewed_satisfied': ('Done (reviewed)', 'done'),
    'waived': ('Waived', 'done'), 'needs_review': ('Waiting for review', 'action'), 'not_confirmed': ('No employment record found', 'action'),
    'history_available': ('Only a past employer found', 'action'), 'record_available': ('Employer found, nothing declared', 'action'),
    'employment_mismatch': ('Different employer found', 'action'), 'reviewed_not_satisfied': ('Not satisfied: member told', 'failed'),
    'queued': ('Working… (Signzy)', 'working'), 'processing': ('Working… (Signzy)', 'working'), 'pending': ('Working… (Signzy)', 'working'),
    'result_available': ('Working… (Signzy)', 'working'), 'unavailable': ('Could not run', 'failed'), 'not_started': ('Not started', 'idle'),
    'overdue': ('Result not ready after 30 min', 'action'),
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
    sessions = sorted(db.fetch_all(conn, 'DigiLockerSession', user_id=uid, environment=runtime.environment()), key=lambda r: r['created_at'], reverse=True)
    if not any(s['state'] == 'complete' for s in sessions):
        latest = sessions[0]['state'] if sessions else None
        if latest in ('creating', 'retrieving'):
            return 'DigiLocker', 'working'
        if latest == 'outcome_unknown':
            return 'DigiLocker', 'team'
        return ('DigiLocker' if (paid or sessions) else 'Payment'), 'member'
    import liveness_secure_service
    face = liveness_secure_service.row(conn, uid)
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
    users = [dict(r) for r in auth_sessions.sql(conn, 'SELECT id, stats_json, bgv_status, journey_state FROM "User" WHERE journey_state = ? OR bgv_status IN (?, ?)',
                                                # let in while checks were off: they verify once checks are back on
                                                ('onboarding', 'verified', 'verified' if launch_controls.checks_skipped() else 'skipped')).fetchall()]
    needs, progress = [], []
    counts = {'verified_today': 0, 'waiting_for_team': 0, 'members_turn': 0, 'working': 0, 'failed': 0, 'waiting_for_signzy': 0}
    day_start = now - (now + 19800) % 86400                       # midnight IST
    # Resets merged (owner, 2 Dec): a Reset button only where verification_reset allows it (stalled or
    # unavailable DigiLocker, a stuck face check). Never for background-check results: see NO_RESET.
    import verification_reset
    resettable, signzy_waits = {}, {}
    for item in verification_reset.candidates(conn, now):
        if item.get('waiting_for_signzy'):
            # 4 Dec: held only by an active Signzy pause: not "stuck: can be reset" and not the team's turn.
            signzy_waits.setdefault(item['user_id'], []).append({'step': item['step'], 'label': item['label'],
                                                                 'waiting': item['waiting'], 'pause_code': item['pause_code']})
        elif item.get('resettable') and item['step'] in verification_reset.STEPS:
            resettable.setdefault(item['user_id'], []).append(
                {'step': item['step'], 'label': item['label'], 'state': item['state'], 'reason': item.get('reason'),
                 'next_action': item.get('next_action'), 'age_hours': item.get('age_hours'),
                 'last_attempt': item.get('last_attempt')})   # dec3 (A3): HTTP status, code, provider line, trace id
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
        detail = member_checks(conn, uid) if stage == 'Background checks' else {'checks': [], 'final_approval': {}}
        checks = detail['checks']
        rows, waits, blockers, info = [], [], [], []
        for c in checks:
            if c.get('requirement') == 'off':
                continue                                          # item 15: an Off check is not shown and never blocks
            words, tone = CHECK_WORDS.get(c['state'], (c['plain'], 'idle'))
            if c['state'] == 'verified' and c['actions']:
                words, tone = 'Passed: waiting for your review', 'action'   # item 15: "Always review" is on
            actions = [a for a in c['actions'] if not (c['check'] == 'documents' and a == 'waived')]
            if tone == 'action' and not actions:
                tone = 'team'                                     # needs a person, but no safe button (manual)
            optional_found = not c['required'] and (c['state'] in FOUND_RECORD or bool(actions))   # a record found, or something the owner can do
            if not c['required'] and tone in ('action', 'team') and not optional_found:
                tone = 'info'                                     # optional (e.g. not salaried) and nothing found: never blocks
            rows.append({'check': c['check'], 'label': CHECK_LABELS[c['check']], 'words': words, 'tone': tone,
                         'actions': actions if (can_act and tone == 'action') else [], 'request_id': c['request_id'],
                         'next_step': c['next_step'], 'required': c['required'], 'no_reset': NO_RESET[c['check']]})
            if tone in ('action', 'team'):
                # item 15: an optional check that found a record is listed for the owner, but never blocks Verified.
                # next-fixes item 3: listed as information only, never under "Blocked by".
                said = OVERDUE[c['check']] if c['state'] == 'overdue' else BLOCKERS[c['check']]
                (blockers if c['required'] else info).append(said if c['required'] else 'Extra check: ' + said + ' (not blocking)')
                row = _latest(conn, uid, c['operation'])
                if row and _epoch(row['updated_at']):
                    waits.append(_epoch(row['updated_at']))
        resets = resettable.get(uid, []) if can_act else []
        for item in resettable.get(uid, []):
            blockers.append(item['label'] + ' stuck: can be reset')
            if item.get('age_hours') is not None:
                waits.append(now - int(item['age_hours'] * 3600))
        final = detail.get('final_approval') or {}
        if final.get('can_approve'):
            blockers.append('Final approval waiting')             # item 15: every check passed; the owner approves
        card = {'user_id': uid, 'phone': _masked_phone(conn, uid), 'city': stats.get('city') or None, 'stage': stage,
                'checks': rows, 'blockers': blockers, 'info': info, 'resets': resets,
                'final_approval': {'waiting': bool(final.get('can_approve')), 'can_approve': bool(final.get('can_approve')) and can_act}}
        held = signzy_waits.get(uid) or []
        if held:   # 4 Dec: one plain line ("Waiting for Signzy credits"), the exact code kept for operators
            card.update(signzy_wait=held[0]['waiting'], pause_code=held[0]['pause_code'])
        if blockers or info:
            since = min(waits) if waits else None
            card.update(waiting_since=since, waiting=waited(now - since) if since else None)
            needs.append(card); counts['waiting_for_team'] += 1
            continue
        failed = any(r['tone'] == 'failed' for r in rows)
        working = turn == 'working' or any(r['tone'] == 'working' for r in rows)
        card['turn'] = 'failed' if failed else 'signzy' if held else 'working' if working else 'team' if turn == 'team' else 'member' if turn == 'member' else 'working'
        counts[{'failed': 'failed', 'signzy': 'waiting_for_signzy', 'working': 'working', 'team': 'waiting_for_team', 'member': 'members_turn'}[card['turn']]] += 1
        progress.append(card)
    needs.sort(key=lambda c: c.get('waiting_since') or now)
    return {'needs_action': needs[:BOARD_LIMIT], 'in_progress': progress[:BOARD_LIMIT], 'counts': counts, 'can_act': can_act,
            'rule': BOARD_RULE, 'truncated': len(needs) > BOARD_LIMIT or len(progress) > BOARD_LIMIT}


# ---- quick-fixes bugs 5 + 6 (owner, 2 Dec): ONE source of truth for the member's Verification steps ----
# The app showed "Final approval: waiting for our team" and "Background checks: Working…" to a VERIFIED member:
# nothing told the screen the member was verified, finished court/FIR searches stay "result_available" (read as
# running), and an owner's Satisfied / Waive lives in the plan's review, not on the request row. member_status()
# reads the same member_checks() the admin uses, plus the member's final status, and only shows states/flags.
DONE_STATES = {'verified', 'reviewed_satisfied', 'waived'}
RUNNING_STATES = {'queued', 'processing', 'pending'}


def member_status(conn, uid):
    user = db.fetch_one(conn, 'User', id=uid)
    if not user:
        raise ApiError('not_found', 'Account not found.', 404)
    stats = json.loads(user.get('stats_json') or '{}')
    verified = runtime.effective_status(user.get('bgv_status'), stats) == 'verified'
    import verification_rules
    rules = verification_rules.current(conn)['rules']
    try:
        detail = member_checks(conn, uid)
    except Exception:   # noqa: BLE001 - no key / no plan: the final status alone still answers
        detail = {'checks': [], 'final_approval': {'enabled': rules[verification_rules.FINAL]['enabled'], 'approved': verified}}
    checks = detail['checks']
    out, stamps = [], []
    for c in checks:
        if c.get('requirement') == 'off':
            continue                             # item 15: an Off check is hidden from the member
        state = c['state']
        # A court/FIR result row decides; its finished search ("result_available") is never "running" by itself
        # once a result row exists (member_checks already prefers the result row).
        running = state in RUNNING_STATES or (state == 'result_available' and c['request_id'] is None)
        # item 15: passed by the owner's rules (auto: a clean result; manual: a person's Satisfied).
        done = verification_rules.outcome(rules, c['check'], c.get('raw_state', state), c.get('review_state')) == 'passed'
        if verified:
            running, done = False, True          # the final decision settles every check
        out.append({'check': c['check'], 'state': 'done' if done else 'running' if running else
                    'attention' if state == 'reviewed_not_satisfied' else 'team' if c['actions'] or state in ('outcome_unknown', 'needs_review', 'not_confirmed', 'history_available', 'record_available', 'employment_mismatch', 'unavailable') else 'waiting',
                    'required': c['required'], 'requirement': c.get('requirement', 'required' if c['required'] else 'optional'),
                    'optional': c.get('requirement') == 'optional', 'label': c['label'],
                    'reviewed': state in ('reviewed_satisfied', 'waived')})
        row = _latest(conn, uid, c['operation']) if c['operation'] else None
        if row:
            stamps.append(row['updated_at'])
    verified_at = stats.get('verified_at') or (max(stamps) if verified and stamps else None)
    required = [c for c in out if c['required']]
    return {'verified': verified, 'verified_at': verified_at if verified else None,
            'checks': out, 'checks_done': verified or (bool(required) and all(c['state'] == 'done' for c in required)),
            'checks_running': not verified and any(c['state'] == 'running' for c in out),
            'final_approval': {'enabled': bool(detail['final_approval'].get('enabled')),
                               'waiting': bool(detail['final_approval'].get('can_approve')),
                               'approved': bool(detail['final_approval'].get('approved')) or verified}}
