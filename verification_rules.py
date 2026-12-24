"""quick-fixes item 15 (owner, 2 Dec): Verification rules. The ONE place that decides, per background check,
whether it is required / optional / off and whether a clean result passes by itself (auto) or always waits for
a person (manual), plus an optional final human approval.

Built on the existing system, not beside it:
- the checks are the existing BgvCaseCheck keys (criminal_court, fir, current_employer, identity_details);
- bgv_policy.review() stays the only way a person decides (Satisfied / Not satisfied / Waive);
- self_signup.reconcile(), bgv_bundle.schedule() (off = never queued, no paid call), bgv_repair (admin board,
  member page, member_status for the app) and match_checks all ask this module.

Storage: "VerificationRules", one row per saved version per environment (test | live); rows are never deleted.
The active rules are the newest version; with no row the DEFAULTS apply, which are exactly the behaviour before
this change (court + FIR required/auto, employment required for Salaried only/auto, DigiLocker details optional/
auto, no final approval).

The fixed identity steps (phone OTP, verification payment, DigiLocker Aadhaar 18+, live face check) are not
configurable at all: validate() refuses any attempt to include or change them.

Employment screening has its own server switch (bgv_policy.employment_check_enabled, DHASHU_EMPLOYMENT_CHECK_ENABLED,
off by default). While it is off, requirement() answers 'off' for employment whatever the saved rule says, so it is
never queued, shown, reviewed or blocking; the saved employment rule is kept for when the switch is turned on.
"""
import copy
import json
import os
import threading
import time
import uuid

import auth_sessions
import db
from api_contract import ApiError

# key -> (check key in BgvCaseCheck, request operation, label, what it checks, cost per member in ₹ if known)
STEPS = {
    'court': {'case_check': 'criminal_court', 'operation': 'individual_result', 'search': 'individual_search', 'label': 'Court record',
              'what': 'Signzy court records search (exact name and address). A clean result has zero cases.', 'cost': 80},
    'fir': {'case_check': 'fir', 'operation': 'fir_result', 'search': 'fir_search', 'label': 'FIR',
            'what': 'Signzy FIR records search (exact name and address). A clean result has zero records.', 'cost': 50},
    'employment': {'case_check': 'current_employer', 'operation': 'current_employer', 'search': None, 'label': 'Employment',
                   'what': 'Employment screening integration. Availability and result coverage depend on the configured provider.', 'cost': 4},
    'documents': {'case_check': 'identity_details', 'operation': 'digilocker_details', 'search': None, 'label': 'DigiLocker details match',
                  'what': 'Name and date of birth on the DigiLocker documents match the Aadhaar identity.', 'cost': None},
}
FINAL = 'final_approval'
REQUIREMENTS = ('required', 'optional', 'off')
REVIEWS = ('auto', 'manual')
SCOPES = ('salaried', 'everyone')          # employment only
FIXED = [
    {'key': 'phone', 'label': 'Phone sign-in (OTP)', 'reason': 'Every member signs in with their own phone number.'},
    {'key': 'payment', 'label': 'Verification payment', 'reason': 'Pricing is a separate decision; the payment always comes first.'},
    {'key': 'identity', 'label': 'DigiLocker Aadhaar identity, age 18+', 'reason': 'Protects against fake profiles and minors.'},
    {'key': 'face', 'label': 'Live face check against Aadhaar', 'reason': 'Proves the person is the Aadhaar holder.'},
]
DEFAULTS = {
    'court': {'requirement': 'required', 'review': 'auto'},
    'fir': {'requirement': 'required', 'review': 'auto'},
    'employment': {'requirement': 'required', 'review': 'auto', 'scope': 'salaried'},
    'documents': {'requirement': 'optional', 'review': 'auto'},
    FINAL: {'enabled': False},
}
PASSED = {'verified'}                       # a clean automatic result
REVIEW_PASSED = {'reviewed_satisfied'}      # a person said Satisfied
WAIVABLE = {'employment', 'documents'}      # court and FIR can never be waived

_cache = {}
_lock = threading.Lock()


def environment():
    """'live' when Signzy production or live billing is on, else 'test'. No secrets read."""
    if os.getenv('SIGNZY_ENV', 'preproduction') == 'production':
        return 'live'
    import billing_catalog
    return 'live' if billing_catalog.mode() in billing_catalog.LIVE_MONEY_MODES else 'test'


def validate(rules):
    """Normalised rules or ApiError. Only known keys and values; the fixed steps can never be sent."""
    if not isinstance(rules, dict):
        raise ApiError('validation_error', 'Send the rules as an object.')
    fixed = {f['key'] for f in FIXED}
    if set(rules) & fixed:
        raise ApiError('fixed_step', 'Phone sign-in, payment, DigiLocker identity and the live face check are always required and cannot be changed.')
    unknown = set(rules) - set(STEPS) - {FINAL}
    if unknown:
        raise ApiError('validation_error', 'Unknown step: ' + ', '.join(sorted(map(str, unknown)))[:120])
    out = copy.deepcopy(DEFAULTS)
    for key in STEPS:
        if key not in rules:
            continue
        step = rules[key]
        allowed = {'requirement', 'review'} | ({'scope'} if key == 'employment' else set())
        if not isinstance(step, dict) or set(step) - allowed:
            raise ApiError('validation_error', f'{STEPS[key]["label"]}: unknown setting.')
        if 'requirement' in step:
            if step['requirement'] not in REQUIREMENTS:
                raise ApiError('validation_error', f'{STEPS[key]["label"]}: choose Required, Optional or Off.')
            out[key]['requirement'] = step['requirement']
        if 'review' in step:
            if step['review'] not in REVIEWS:
                raise ApiError('validation_error', f'{STEPS[key]["label"]}: choose Auto-pass or Always review.')
            out[key]['review'] = step['review']
        if 'scope' in step:
            if step['scope'] not in SCOPES:
                raise ApiError('validation_error', 'Employment: choose Salaried only or Everyone.')
            out[key]['scope'] = step['scope']
    if FINAL in rules:
        final = rules[FINAL]
        if not isinstance(final, dict) or set(final) != {'enabled'} or type(final['enabled']) is not bool:
            raise ApiError('validation_error', 'Final human approval: choose on or off.')
        out[FINAL]['enabled'] = final['enabled']
    return out


def validate_complete(rules):
    """quick-fixes item 19 (owner, 2 Dec): a SAVE must send every setting explicitly. validate() fills a missing
    setting from the defaults, which is fine for a preview but could silently change a saved rule."""
    if not isinstance(rules, dict):
        raise ApiError('validation_error', 'Send the rules as an object.')
    missing = []
    for key in STEPS:
        need = {'requirement', 'review'} | ({'scope'} if key == 'employment' else set())
        step = rules.get(key)
        if not isinstance(step, dict) or need - set(step):
            missing.append(STEPS[key]['label'])
    if not isinstance(rules.get(FINAL), dict) or 'enabled' not in rules[FINAL]:
        missing.append('Final human approval')
    if missing:
        raise ApiError('incomplete_rules', 'Send every setting explicitly. Missing: ' + ', '.join(missing) + '.')
    return validate(rules)


def check_declared(old_rules, new_rules, declared):
    """quick-fixes item 19: refuse a save that would change anything the owner did not touch on the page
    (e.g. a review mode flipped by a wrong default). declared = [{'key', 'field'}] from the page."""
    if not isinstance(declared, list) or len(declared) > 64 or not all(
            isinstance(d, dict) and set(d) == {'key', 'field'} and isinstance(d['key'], str) and isinstance(d['field'], str) for d in declared):
        raise ApiError('validation_error', 'Send the list of settings you changed.')
    touched = {(d['key'], d['field']) for d in declared}
    hidden = [c for c in diff(old_rules, new_rules) if (c['key'], c['field']) not in touched]
    if hidden:
        raise ApiError('unexpected_change', 'This save would also change settings you did not touch: '
                       + '; '.join(f"{c['step']} {c['setting']} ({c['from']} → {c['to']})" for c in hidden)[:400] + '. Reload the page and try again.', 409)


# ---- storage --------------------------------------------------------------------------------------------
def _latest_row(conn, env):
    row = auth_sessions.sql(conn, 'SELECT id, version, rules_json, created_at, created_by, reason FROM "VerificationRules" '
                                  'WHERE environment = ? ORDER BY version DESC LIMIT 1', (env,)).fetchone()
    return dict(row) if row else None


def current(conn, env=None):
    """The active rules: {'version', 'rules', 'environment', 'created_at', 'created_by'}. One indexed query
    (the newest version); the parsed rules are cached by (environment, version), so two workers stay correct."""
    env = env or environment()
    try:
        version_row = auth_sessions.sql(conn, 'SELECT MAX(version) AS v FROM "VerificationRules" WHERE environment = ?', (env,)).fetchone()
    except Exception:   # noqa: BLE001 - an older database without the table: today's behaviour
        return {'version': 0, 'rules': copy.deepcopy(DEFAULTS), 'environment': env, 'created_at': None, 'created_by': None}
    version = (version_row['v'] if version_row else None) or 0
    key = (env, version)
    with _lock:
        hit = _cache.get(key)
    if hit:
        return copy.deepcopy(hit)
    if version == 0:
        value = {'version': 0, 'rules': copy.deepcopy(DEFAULTS), 'environment': env, 'created_at': None, 'created_by': None}
    else:
        row = _latest_row(conn, env)
        value = {'version': row['version'], 'rules': validate(json.loads(row['rules_json'])), 'environment': env,
                 'created_at': row['created_at'], 'created_by': row['created_by']}
    with _lock:
        _cache.clear() if len(_cache) > 32 else None
        _cache[key] = value
    return copy.deepcopy(value)


def history(conn, env=None, limit=50):
    env = env or environment()
    rows = auth_sessions.sql(conn, 'SELECT version, rules_json, diff_json, impact_json, created_at, created_by, reason FROM "VerificationRules" '
                                   'WHERE environment = ? ORDER BY version DESC LIMIT ?', (env, limit)).fetchall()
    return [{'version': r['version'], 'rules': json.loads(r['rules_json']), 'diff': json.loads(r['diff_json'] or '[]'),
             'impact': json.loads(r['impact_json'] or '{}'), 'created_at': r['created_at'], 'created_by': r['created_by'],
             'reason': r['reason']} for r in rows]


def version_rules(conn, version, env=None):
    env = env or environment()
    row = auth_sessions.sql(conn, 'SELECT rules_json FROM "VerificationRules" WHERE environment = ? AND version = ?', (env, version)).fetchone()
    if not row:
        if version == 0:
            return copy.deepcopy(DEFAULTS)
        raise ApiError('not_found', 'That version does not exist.', 404)
    return validate(json.loads(row['rules_json']))


def diff(old, new):
    """Plain old -> new lines, e.g. [{'step': 'FIR', 'setting': 'Requirement', 'from': 'Required', 'to': 'Off'}]."""
    words = {'required': 'Required', 'optional': 'Optional', 'off': 'Off', 'auto': 'Auto-pass clean results', 'manual': 'Always review',
             'salaried': 'Salaried only', 'everyone': 'Everyone', True: 'On', False: 'Off'}
    names = {'requirement': 'Requirement', 'review': 'Review', 'scope': 'Who', 'enabled': 'Final human approval'}
    out = []
    for key in list(STEPS) + [FINAL]:
        for setting, value in new[key].items():
            before = old.get(key, {}).get(setting)
            if before != value:
                out.append({'step': STEPS[key]['label'] if key in STEPS else 'Final human approval', 'key': key, 'field': setting, 'setting': names[setting],
                            'from': words.get(before, str(before)), 'to': words.get(value, str(value))})
    return out


def save(conn, rules, actor, reason, impact=None, env=None):
    env = env or environment()
    clean = validate(rules)
    old = current(conn, env)
    changes = diff(old['rules'], clean)
    if not changes:
        raise ApiError('no_change', 'Nothing changed.', 409)
    now = int(time.time())
    with auth_sessions.transaction(conn):
        version = old['version'] + 1
        auth_sessions.sql(conn, 'INSERT INTO "VerificationRules" (id, environment, version, rules_json, diff_json, impact_json, created_at, created_by, reason) '
                                'VALUES (?,?,?,?,?,?,?,?,?)',
                          (uuid.uuid4().hex, env, version, json.dumps(clean, sort_keys=True), json.dumps(changes), json.dumps(impact or {}), now, actor, reason))
    with _lock:
        _cache.clear()
    return {'version': version, 'rules': clean, 'diff': changes}


# ---- the rules applied to one member --------------------------------------------------------------------
def requirement(rules, key, stats):
    """'required' | 'optional' | 'off' for this member. Employment 'Salaried only' is optional for others.
    Employment is always 'off' while bgv_policy.employment_check_enabled() is false (DHASHU_EMPLOYMENT_CHECK_ENABLED),
    whatever the saved rule says: never queued, shown, reviewed or blocking."""
    if key == 'employment' and not employment_enabled():
        return 'off'
    step = rules[key]
    req = step['requirement']
    if key == 'employment' and req == 'required' and step.get('scope', 'salaried') == 'salaried' and stats.get('employment_category') != 'Salaried':
        return 'optional'
    return req


def needs_manual(rules, key):
    return rules[key]['review'] == 'manual'


def outcome(rules, key, state, review_state):
    """'passed' | 'review' | 'waiting' for one check.
    state: the request row's state (court/FIR: the RESULT row); review_state: 'reviewed_satisfied' /
    'reviewed_not_satisfied' / 'waived' / None for the latest evidence."""
    if review_state in REVIEW_PASSED or (review_state == 'waived' and key in WAIVABLE):
        return 'passed'
    if review_state == 'reviewed_not_satisfied':
        return 'review'
    if state in PASSED:
        return 'review' if needs_manual(rules, key) else 'passed'
    if state in ('queued', 'processing', 'pending', 'result_available', 'not_started', None):
        return 'waiting'
    return 'review'                         # anything found or unclear goes to a person


def blocking(rules, stats, states, final_approved=False):
    """The labels still blocking Verified. states: {key: (state, review_state)} for the four checks."""
    out = []
    for key in STEPS:
        if requirement(rules, key, stats) != 'required':
            continue
        state, review_state = states.get(key, (None, None))
        if outcome(rules, key, state, review_state) != 'passed':
            out.append(STEPS[key]['label'])
    if rules[FINAL]['enabled'] and not final_approved:
        out.append('Final human approval')
    return out


def off_operations(rules):
    """Request operations that must never be queued (no paid call) under these rules."""
    out = set()
    employment = employment_enabled()
    for key, step in STEPS.items():
        if requirement(rules, key, {}) == 'off':
            if key == 'documents':
                if employment:
                    continue                  # the document listing still supplies PAN for employment; never shown or blocking
            out.add(step['search'] or step['operation'])
            out.add(step['operation'])
    if not employment:
        import bgv_policy
        out |= bgv_policy.EMPLOYMENT_OPERATIONS
    return out


def employment_enabled():
    """The employment screening switch (bgv_policy.employment_check_enabled, DHASHU_EMPLOYMENT_CHECK_ENABLED)."""
    import bgv_policy
    return bgv_policy.employment_check_enabled()


# ---- many members at once (impact preview + the rule-change pass): bulk reads, no query per member --------
def _chunks(items, n=400):
    items = list(items)
    for i in range(0, len(items), n):
        yield items[i:i + n]


def _in(conn, sql, values):
    marks = ','.join('?' * len(values))
    return [dict(r) for r in auth_sessions.sql(conn, sql.replace('(?*)', '(' + marks + ')'), tuple(values)).fetchall()]


def member_states(conn, users):
    """{uid: {'stats', 'states': {key: (state, review_state)}, 'ready': bool, 'final_approved': bool}} for many
    members with a handful of queries in total (never one per member)."""
    out = {}
    env = os.getenv('SIGNZY_ENV', 'preproduction')
    for batch in _chunks(users):
        uids = [u['id'] for u in batch]
        cases = {u['id']: u.get('active_bgv_case_id') for u in batch}
        case_ids = [c for c in cases.values() if c]
        if case_ids:
            allowed = {c['id']: c['user_id'] for c in _in(conn, 'SELECT id, user_id, environment FROM "BgvCase" WHERE id IN (?*)', case_ids) if c['environment'] == env}
            cases = {uid: cid if allowed.get(cid) == uid else None for uid, cid in cases.items()}
            case_ids = list(allowed)
        checks = _in(conn, 'SELECT id, case_id, check_definition_id FROM "BgvCaseCheck" WHERE case_id IN (?*)', case_ids) if case_ids else []
        check_by_case = {}
        for c in checks:
            check_by_case.setdefault(c['case_id'], {})[c['check_definition_id']] = c['id']
        reqs = [r for r in _in(conn, 'SELECT id, user_id, operation, state, created_at, case_check_id, environment FROM "BgvRequest" WHERE user_id IN (?*)', uids) if r['environment'] == env]
        check_ids = [c['id'] for c in checks]
        reviews = _in(conn, 'SELECT case_check_id, source_id, decision, created_at FROM "BgvReview" WHERE case_check_id IN (?*)', check_ids) if check_ids else []
        req_ids = [r['id'] for r in reqs]
        attempts = _in(conn, 'SELECT id, request_id, created_at FROM "BgvAttempt" WHERE request_id IN (?*)', req_ids) if req_ids else []
        sessions = _in(conn, 'SELECT id, user_id, state, environment FROM "DigiLockerSession" WHERE user_id IN (?*)', uids)
        faces = {r['id']: r for r in _in(conn, 'SELECT id, state, digilocker_session_id FROM "LivenessSession" WHERE id IN (?*)', uids)}
        paid = {r['user_id'] for r in _in(conn, "SELECT user_id FROM \"BillingPurchase\" WHERE user_id IN (?*) AND product = 'verification' "
                                                "AND payment_status = 'captured' AND refund_status = 'none'", uids)}
        newest_attempt = {}
        for a in sorted(attempts, key=lambda a: a['created_at']):
            newest_attempt[a['request_id']] = a['id']
        newest_review = {}
        for rv in sorted(reviews, key=lambda r: r['created_at']):
            newest_review[rv['case_check_id']] = rv
        session_state = {(s['user_id'], s['id']): s['state'] for s in sessions if s['environment'] == env}
        for u in batch:
            stats = json.loads(u.get('stats_json') or '{}')
            ids = check_by_case.get(cases[u['id']], {})
            mine = sorted((r for r in reqs if r['user_id'] == u['id'] and r['case_check_id'] in ids.values()), key=lambda r: r['created_at'], reverse=True)
            states = {}
            for key, step in STEPS.items():
                row = next((r for r in mine if r['operation'] == step['operation']), None)
                if row is None and step['search']:
                    search = next((r for r in mine if r['operation'] == step['search']), None)
                    state = search['state'] if search else None
                    state = None if state == 'result_available' else state     # a finished search: the result is still to come
                else:
                    state = row['state'] if row else None
                review_state = None
                rv = newest_review.get(ids.get(step['case_check']))
                if rv:
                    source = newest_attempt.get(row['id']) if row else None
                    if key == 'documents':
                        ok = True                                              # reviewed against the DigiLocker session
                    else:
                        ok = rv['decision'] == 'waived' or (source is not None and rv['source_id'] == source)
                    if ok:
                        review_state = 'waived' if rv['decision'] == 'waived' else 'reviewed_' + rv['decision']
                states[key] = (state, review_state)
            sid = stats.get('identity_session_id')
            face = faces.get(u['id'])
            ready = (stats.get('signup_version') == 3 and bool(stats.get('signup_submitted')) and session_state.get((u['id'], sid)) == 'complete'
                     and bool(face) and face['state'] == 'matched' and face['digilocker_session_id'] == sid and bool(cases[u['id']])
                     and (u['id'] in paid or _payment_not_required()))
            out[u['id']] = {'stats': stats, 'states': states, 'ready': ready, 'final_approved': bool(stats.get('final_approved_at'))}
    return out


def _payment_not_required():
    import billing_catalog
    return billing_catalog.payment_bypass() or billing_catalog.mode() == 'disabled'


def _candidates(conn):
    return [dict(r) for r in auth_sessions.sql(conn, 'SELECT id, stats_json, bgv_status, journey_state, active_bgv_case_id FROM "User" '
                                                     'WHERE journey_state = ? AND bgv_status <> ?', ('onboarding', 'verified')).fetchall()]


def impact(conn, new_rules, env=None):
    """What a change would do now: members it verifies, checks it starts (with a ₹ estimate) and members whose
    checks it stops needing. Verified members are never affected."""
    env = env or environment()
    new = validate(new_rules)
    old = current(conn, env)['rules']
    users = _candidates(conn)
    states = member_states(conn, users)
    verify_now, starts, released = [], {}, 0
    for uid, m in states.items():
        before = blocking(old, m['stats'], m['states'], m['final_approved'])
        after = blocking(new, m['stats'], m['states'], m['final_approved'])
        if m['ready'] and before and not after:
            verify_now.append(uid)
        if len(after) < len(before):
            released += 1
        for key in STEPS:
            was = requirement(old, key, m['stats']); now_req = requirement(new, key, m['stats'])
            if was == 'off' and now_req != 'off' and m['states'][key][0] is None and key != 'documents':
                starts[key] = starts.get(key, 0) + 1
    cost = sum(n * (STEPS[k]['cost'] or 0) for k, n in starts.items())
    return {'verify_now': len(verify_now), 'new_checks': [{'step': STEPS[k]['label'], 'members': n} for k, n in starts.items()],
            'cost_estimate_inr': cost if starts else 0, 'members_released': released, 'members_in_progress': len(users),
            '_verify_ids': verify_now}


def apply_change(conn, log=None):
    """After a save: re-run reconcile for members in progress, in batches (idempotent; verified members are
    skipped by reconcile itself and never un-verified). New required checks are queued by the worker's normal
    schedule pass, through the existing idempotent request ids, so nothing is ever charged twice."""
    import logging
    import self_signup
    users = _candidates(conn)
    verified = 0
    for batch in _chunks(users, 100):
        for u in batch:
            try:
                before = u['bgv_status']
                self_signup.reconcile(conn, u['id'])
                after = db.fetch_one(conn, 'User', id=u['id'])['bgv_status']
                verified += int(before != 'verified' and after == 'verified')
            except Exception as exc:   # noqa: BLE001 - one member never stops the pass
                logging.getLogger('dhashu.rules').warning('rule change reconcile failed: %s', type(exc).__name__)
    logging.getLogger('dhashu.rules').info(json.dumps({'event': 'verification_rules_applied', 'members': len(users), 'verified': verified}))
    return {'members': len(users), 'verified': verified}
