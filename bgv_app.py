import signzy_guard
"""Private queued verification. Provider calls run in a separate worker."""
import launch_controls
import json
import os

import crypto_keys
import uuid
from datetime import datetime, timezone, timedelta
import auth_sessions
import db
import bgv_policy
from api_contract import ApiError
from signzy.client import Client, Config, OPERATIONS
from signzy import runtime
from signzy.verification import binding, ingest

VERSION = 'signzy-checks-v1'
CONSENT = 'I consent to DhaShu sending the details for my selected check to Signzy and securely storing its response to verify my declarations.'
CHECKS = {'current_employer': 'Current employer',
          'individual_search': 'Criminal court screening', 'fir_search': 'FIR screening'}
RESULTS = {'individual_search':'individual_result', 'fir_search':'fir_result'}
RESULT_LABELS = {'individual_result':'Criminal court result', 'fir_result':'FIR result'}
RESULT_SOURCE = {result: search for search, result in RESULTS.items()}

def provider_operation(row, data):
    """The provider call a queued row makes. bgv-results (2 Dec): result lookups queued before the fix
    inherited their search's provider_operation ('individual_search' / 'fir_search'), so work_one refused
    them before any provider call and they ended outcome_unknown. A result row that names its own source
    search is read as its own result operation; any other mismatch is still refused."""
    op = data.get('provider_operation', row['operation'])
    if row['operation'] in RESULT_SOURCE and op == RESULT_SOURCE[row['operation']] and data.get('source_request_id'):
        return row['operation']
    return op

def stamp():
    # Strictly increasing within the process (see timestamps.py): rows created back to
    # back must not tie on created_at.
    import timestamps
    return timestamps.utc_now_iso()

class Protection:
    mode = 'fernet'
    def __init__(self):
        self.cipher = crypto_keys.cipher('SIGNZY_RECEIPT_ENCRYPTION_KEY')  # sec-keys: rotation-aware
    def encrypt(self, raw):
        return self.cipher.encrypt(raw)
    def seal(self, data):
        return self.encrypt(json.dumps(data).encode()).decode()
    def open(self, data):
        return json.loads(self.cipher.decrypt(data.encode()))

def config():
    if not launch_controls.bgv_app_configured():
        raise ApiError('verification_unavailable', 'Verification checks are not enabled yet.', 503)
    try:
        cfg = Config.from_env()
        cfg.validate()
        if runtime.production() and not runtime.full_flow_ready():
            raise ValueError('Incomplete production verification configuration')
        Protection()
        return cfg
    except (ValueError, KeyError):
        raise ApiError('verification_unavailable', 'Verification configuration needs attention.', 503) from None

def view(conn, uid):
    try:
        cfg = config(); enabled = True; environment = cfg.environment
    except ApiError:
        enabled = False; environment = None
    employment=bgv_policy.employment_check_enabled()
    available_checks={k:v for k,v in CHECKS.items() if employment or k!='current_employer'}
    if enabled and os.getenv('DHASHU_BGV_POLICY_ENABLED')=='1':
        available_checks={}
        for operation,key in [('current_employer','current_employer'),('individual_search','criminal_court'),('fir_search','fir')]:
            if operation=='current_employer' and not employment:continue
            try:
                bgv_policy.check_for(conn,uid,key,environment)
                available_checks[operation]=CHECKS[operation]
            except ApiError:
                pass
        enabled=bool(available_checks)
    rows = sorted(db.fetch_all(conn, 'BgvRequest', user_id=uid), key=lambda r:r['created_at'], reverse=True)
    latest = {}
    for row in rows:
        if row['environment'] != runtime.environment():continue
        if row['operation']=='digilocker_details':continue
        # Employment screening switched off: earlier employment rows stay stored but are not shown.
        if row['operation']=='current_employer' and not employment:continue
        key = (row['operation'], row['environment'])
        if key not in latest:
            latest[key] = {'id': row['id'], 'operation': row['operation'], 'state': row['state'],
                'environment': row['environment'], 'updated_at': row['updated_at'], 'parent_request_id':row.get('parent_request_id'),
                **json.loads(row['summary_json'])}
            item = latest[key]
            from verification_progress import request_progress
            item.update(request_progress(row,protection=Protection()))
            if enabled and row['environment']==cfg.environment and row['state']=='queued':
                op=Protection().open(row['protected_input']).get('provider_operation',row['operation'])
                pause=signzy_guard.blocked(conn,cfg,op)
                if pause:
                    from signzy.errors import action
                    issue=action(pause['error_code'])
                    item.update(message=issue['user_message'],error_code=issue['error_code'],provider_paused=True)
            children = [r for r in rows if r.get('parent_request_id') == row['id']]
            last_child = children[0] if children else None
            item['can_fetch_result'] = bool(row['operation'] in RESULTS and
                row['state'] == 'result_available' and not last_child)
            item['can_check_again'] = bool(row['operation'] in RESULTS.values() and row['state']=='pending'
                and datetime.now(timezone.utc)-datetime.fromisoformat(row['updated_at']) >= timedelta(seconds=60))
    paused=launch_controls.bgv_paused()
    pause_info={}
    if paused:
        user = db.fetch_one(conn, 'User', id=uid) or {}
        stats = db.load_json_field(user.get('stats_json'), {}) or {}
        pause_info = {'verification_paused': True, 'signup_submitted': bool(stats.get('signup_submitted'))}
    return {**pause_info, 'enabled': enabled, 'environment': environment, 'consent_version': VERSION,
            'consent_text': CONSENT, 'checks': available_checks, 'employment_check_enabled': employment, 'result_labels':RESULT_LABELS, 'results': [item for item in latest.values() if item['operation'] not in RESULTS.values() or not item.get('parent_request_id') or item['parent_request_id']==latest.get((next(op for op,result in RESULTS.items() if result==item['operation']),item['environment']),{}).get('id')],
            'bundle': __import__('bgv_bundle').view(conn,uid),
            'overall_approval': 'Separate BGV review required; these checks do not unlock matching.'}

def submit(conn, uid, body):
    launch_controls.refuse_when_skipped()
    cfg = config()
    try:
        rid = str(uuid.UUID(body['request_id']))
        operation = body['operation']
        if operation not in CHECKS or body.get('consent') is not True or body.get('consent_version') != VERSION:
            raise ValueError()
        if operation == 'current_employer' and not bgv_policy.employment_check_enabled():
            raise ValueError('Employment screening is switched off')
        values = OPERATIONS[operation].payload(body['inputs'])
        if operation in ('individual_search','fir_search') and values.get('matchType')!='exact':
            raise ValueError('App screening requires exact matching')
        if operation == 'individual_search':
            if values.get('caseCategory') != 'criminal' or values.get('matchType') != 'exact':
                raise ValueError('Phase 1 requires explicit criminal exact matching')
        declared = binding(uid, body.get('declared', {}))['declared_fields']
        if len(json.dumps(body)) > 12000:
            raise ValueError()
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ApiError('validation_error', 'Check the required details and consent before submitting.') from None
    protection = Protection()
    key={'current_employer':'current_employer','individual_search':'criminal_court','fir_search':'fir'}[operation]
    case_check_id=bgv_policy.check_for(conn,uid,key,cfg.environment)
    snapshot = {'inputs': values, 'declared': declared, 'consent': {'version': VERSION,
                'text': CONSENT, 'accepted_at': stamp(), 'user_id': uid, 'operation': operation}}
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)  # perf-rowlock (was a table-wide LOCK TABLE)
        previous = db.fetch_one(conn, 'BgvRequest', id=rid)
        if previous:
            if previous['user_id'] != uid:
                raise ApiError('request_conflict', 'Use a new request reference.', 409)
            old = protection.open(previous['protected_input'])
            if previous['operation'] != operation or old['inputs'] != values or old['declared'] != declared:
                raise ApiError('request_conflict', 'This request reference has already been used.', 409)
            return
        active = db.fetch_all(conn, 'BgvRequest', user_id=uid, operation=operation, environment=cfg.environment)
        if any(r['state'] in ('queued', 'processing', 'pending', 'outcome_unknown','result_available') and (operation not in RESULTS or protection.open(r['protected_input'])['inputs'].get('matchType')==values['matchType']) for r in active):
            raise ApiError('check_in_progress', 'A check is already in progress or awaiting review. Do not resubmit.', 409)
        now = stamp()
        auth_sessions.sql(conn, 'INSERT INTO "BgvRequest" '
            '(id,user_id,operation,environment,state,protected_input,created_at,updated_at,case_check_id) VALUES (?,?,?,?,?,?,?,?,?)',
            (rid, uid, operation, cfg.environment, 'queued', protection.seal(snapshot), now, now,case_check_id))

def fetch_result(conn, uid, source_id, request_id):
    """Queue one linked lookup. Never accept a provider ID from the app."""
    cfg = config(); protection = Protection()
    try:
        rid = str(uuid.UUID(request_id))
    except (ValueError, TypeError, AttributeError):
        raise ApiError('validation_error', 'Use a valid request reference.') from None
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)  # perf-rowlock (was a table-wide LOCK TABLE)
        source = db.fetch_one(conn,'BgvRequest',id=source_id,user_id=uid)
        if not source or source['environment'] != cfg.environment:
            raise ApiError('not_found','Search request not found.',404)
        prior = db.fetch_one(conn,'BgvRequest',id=rid)
        if prior:
            if prior['user_id'] != uid or prior.get('parent_request_id') != source_id:
                raise ApiError('request_conflict','Use a new request reference.',409)
            return
        if source['operation'] not in RESULTS or source['state'] != 'result_available':
            raise ApiError('result_unavailable','This search has no confirmed result identifier. Refresh or contact support.',409)
        if db.fetch_all(conn,'BgvRequest',parent_request_id=source_id):
            raise ApiError('result_exists','The result lookup already exists. Refresh its status.',409)
        evidence = protection.open(source['protected_result'])
        provider = evidence.get('provider_response') or {}
        if provider.get('http_status') not in (200,202):
            raise ApiError('result_unavailable','The search did not succeed.',409)
        body = provider.get('json')
        from signzy.fir_search import result_identifier
        operation = RESULTS[source['operation']]
        try:
            inputs = ({'caseId':body.get('caseId')} if operation=='individual_result' else
                      {'verifyId':result_identifier(body)})
            inputs = OPERATIONS[operation].payload(inputs)
        except (ValueError, AttributeError):
            raise ApiError('contract_review','The provider identifier requires support review.',409) from None
        snapshot = protection.open(source['protected_input'])
        # bgv-results: the result lookup names its OWN provider call, never the paid search's.
        snapshot = {**snapshot,'inputs':inputs,'source_request_id':source_id,'provider_operation':operation}
        stamp_now = stamp()
        auth_sessions.sql(conn,'INSERT INTO "BgvRequest" (id,user_id,operation,environment,state,protected_input,created_at,updated_at,parent_request_id,case_check_id) VALUES (?,?,?,?,?,?,?,?,?,?)',
            (rid,uid,operation,cfg.environment,'queued',protection.seal(snapshot),stamp_now,stamp_now,source_id,source.get('case_check_id')))

def check_again(conn, uid, rid):
    cfg=config()
    with auth_sessions.transaction(conn):
        row=db.fetch_one(conn,'BgvRequest',id=rid,user_id=uid)
        if not row or row['environment'] != cfg.environment:
            raise ApiError('not_found','Result request not found.',404)
        queue_pending_result(conn, row)


def queue_pending_result(conn, row):
    """Inside the caller's transaction, queue only the original result lookup."""
    rid = row['id']
    if row['operation'] not in RESULTS.values() or row['state'] != 'pending':
        raise ApiError('not_pending','Only a provider-confirmed pending result can be checked again.',409)
    if datetime.now(timezone.utc)-datetime.fromisoformat(row['updated_at']) < timedelta(seconds=60) or row.get('poll_count',0)>=5:
        raise ApiError('rate_limited','Wait before checking again, or contact support.',429)
    # CAS protects simultaneous refreshes on PostgreSQL.
    changed=auth_sessions.sql(conn,'UPDATE "BgvRequest" SET state=?,updated_at=?,poll_count=poll_count+1 WHERE id=? AND state=?',
        ('queued',stamp(),rid,'pending'))
    if changed.rowcount != 1:
        raise ApiError('request_conflict','A result lookup is already queued.',409)

# next-fixes item 1 (owner, 2 Dec evening): court and FIR results stayed "processing" until the member tapped
# "Retrieve … result". Root cause: a result lookup that Signzy answered "still processing" (state pending) was only
# ever re-asked by that tap (check_again) or by bgv_bundle.schedule when DHASHU_BGV_AUTO_RESULT_RECHECKS was set,
# and it defaulted to 0. The worker now re-asks by itself with growing gaps for RESULT_WINDOW_SECONDS after the
# lookup was created; after that the owner sees it under "Needs your action". Only the RESULT lookup is re-asked:
# the paid search (individual_search / fir_search) is never queued again.
RESULT_WINDOW_SECONDS = 30 * 60
POLL_GAPS = (30, 60, 120, 240, 480)          # seconds before re-asking, by how many times we already asked

def _age(value, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        moment = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return 0
    return (now - (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc))).total_seconds()

def poll_gap(poll_count):
    return POLL_GAPS[min(max(int(poll_count or 0), 0), len(POLL_GAPS) - 1)]

def result_overdue(row, now=None):
    """A court/FIR result lookup Signzy still calls "processing" after the automatic window."""
    return bool(row and row['operation'] in RESULTS.values() and row['state'] == 'pending'
                and _age(row['created_at'], now) >= RESULT_WINDOW_SECONDS)

def poll_due(row, limit, now=None):
    return bool(row['operation'] in RESULTS.values() and row['state'] == 'pending' and not result_overdue(row, now)
                and (row.get('poll_count') or 0) < limit and _age(row['updated_at'], now) >= poll_gap(row.get('poll_count')))

def auto_poll(conn, row):
    """Queue the SAME result lookup again (pending -> queued). Compare-and-set: two workers never both queue it."""
    with auth_sessions.transaction(conn):
        changed = auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET state=?,updated_at=?,poll_count=poll_count+1 WHERE id=? AND state=?',
                                    ('queued', stamp(), row['id'], 'pending'))
    return changed.rowcount == 1

def settle_member(conn, uid):
    """next-fixes item 1: a finished check decides the member at once (no member tap, no admin tap). The same
    idempotent reconcile the app and the admin run; a failure here never loses the saved result."""
    try:
        import self_signup
        self_signup.settle(conn, uid)   # Fix 6: submit a finished sign-up, then reconcile
    except Exception as exc:   # noqa: BLE001 - reconcile runs again when the member next opens the app
        import contextlib
        with contextlib.suppress(Exception):   # a broken connection cannot roll back; the error below is what counts
            conn.rollback()
        import provider_failure
        provider_failure.step_failed('bgv', 'reconcile', exc, uid, 'unchanged')

def _plain_name(value):
    import re
    return ' '.join(re.sub(r'[^\w\s]', ' ', value or '').casefold().split())

def _plain_dob(value):
    if not isinstance(value, str) or not value.strip():
        return None
    for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%d%m%Y'):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None

def details_state(conn, snapshot, body, protection):
    """next-fixes item 3: DigiLocker details match. 'verified' only when the listing's name AND date of birth are
    present and agree with the Aadhaar identity of the SAME DigiLocker session; anything else is 'needs_review'.
    Whether 'verified' passes by itself is the owner's rule (Auto-pass); verification_rules decides that."""
    from signzy.digilocker_details import documents
    try:
        documents(body)
    except ValueError:
        return 'needs_review'
    user = body['result']['userDetails']
    session = db.fetch_one(conn, 'DigiLockerSession', id=snapshot.get('bundle_session_id')) if snapshot.get('bundle_session_id') else None
    if not session or session.get('state') != 'complete' or not session.get('protected_result'):
        return 'needs_review'
    identity = protection.open(session['protected_result'])
    name, dob = user.get('name'), _plain_dob(user.get('dob'))
    if not isinstance(name, str) or not _plain_name(name) or not dob:
        return 'needs_review'
    if _plain_name(name) != _plain_name(identity.get('name')) or dob != _plain_dob(identity.get('dob')):
        return 'needs_review'
    return 'verified'

def public_message(operation,state,summary):
    if state=='outcome_unknown':return 'The provider outcome is unknown. Contact support before resubmitting.'
    if state=='unavailable':return 'Provider access or availability needs support review.'
    if state=='pending':return 'The provider is still processing this check. Check its status again later.'
    if state=='result_available':return 'Search accepted. The linked result lookup will follow.'
    if state=='verified':return 'Selected fields match.'
    if state=='partially_verified':return 'Some fields match; review the remaining details.'
    if operation in RESULTS.values():
        if summary.get('processing_complete'):
            count=summary.get('cases_returned') if operation=='individual_result' else summary.get('candidates_returned')
            if count==0:return 'Search completed with no candidate records returned.'
            return 'Possible candidate records returned. Identity matching and BGV review are required.'
        return 'The provider response format needs support review. Your details have not been marked incorrect.'
    if operation=='current_employer':
        if summary.get('is_employed') is False:return 'Current employment was not confirmed by this data source. Review is required; this does not establish unemployment.'
        return 'The returned employment evidence needs comparison with your declaration.'
    return 'The provider result needs support review.'

def reproject_saved(conn,uid):
    """Reinterpret existing sandbox receipts; never call, retry or approve a provider check."""
    cfg=config();protection=Protection();changed=0
    if cfg.environment!='preproduction':raise ValueError('Saved-result pilot repair is sandbox-only')
    for row in db.fetch_all(conn,'BgvRequest',user_id=uid,environment=cfg.environment):
        # Employment screening switched off: earlier employment results are left exactly as stored.
        if row['operation']=='current_employer' and not bgv_policy.employment_check_enabled():continue
        if row['operation'] not in {*RESULTS.values(),'current_employer'} or row['state'] not in ('needs_review','pending','verified','partially_verified','not_confirmed','history_available','record_available','employment_mismatch','unavailable') or not row.get('protected_result'):continue
        if row.get('case_check_id') and db.fetch_all(conn,'BgvReview',case_check_id=row['case_check_id']):continue
        if os.getenv('DHASHU_BGV_POLICY_ENABLED')=='1':
            key={'individual_result':'criminal_court','fir_result':'fir','current_employer':'current_employer'}[row['operation']]
            try:
                if bgv_policy.check_for(conn,uid,key,cfg.environment)!=row.get('case_check_id'):continue
            except ApiError:continue
        evidence=protection.open(row['protected_result']);provider=evidence.get('provider_response') or {}
        if provider.get('http_status') not in (200,202):continue
        summary=OPERATIONS[evidence.get('operation',row['operation'])].summarize(provider['http_status'],provider.get('json'))
        import bgv_result_policy
        if row['operation'] in RESULTS.values():state,extra=bgv_result_policy.legal(conn,row,summary,protection)
        elif evidence.get('operation')=='employment_history':
            import employment_lookup
            state,extra=employment_lookup.assess(provider.get('json'),evidence.get('binding',{}).get('declared_fields',{}))
        else:
            from signzy.verification import evaluate
            comparison=evaluate(evidence)[0]
            state,extra=bgv_result_policy.employment(provider.get('json'),summary,comparison,bool(evidence.get('binding',{}).get('declared_fields',{}).get('employer')))
        public={**json.loads(row['summary_json']),**extra}
        from verification_progress import record_dates
        record_dates(public,state,stamp())
        encoded=json.dumps(public)
        if state==row['state'] and encoded==row['summary_json']:continue
        with auth_sessions.transaction(conn):
            result=auth_sessions.sql(conn,'UPDATE "BgvRequest" SET state=?,summary_json=? WHERE id=? AND user_id=? AND state=? AND protected_result=? AND summary_json=?',
                (state,encoded,row['id'],uid,row['state'],row['protected_result'],row['summary_json']))
            changed+=result.rowcount
    return changed

def claim_candidates(conn, environment):
    """perf-rowlock: queued requests this worker may claim, locked FOR UPDATE SKIP
    LOCKED inside the caller's transaction. Rows another worker is claiming are
    skipped, never waited on, so two workers never claim the same job."""
    if db._is_postgres_connection(conn):
        return [dict(r) for r in auth_sessions.sql(conn,
            'SELECT * FROM "BgvRequest" WHERE state=? AND environment=? ORDER BY created_at, id FOR UPDATE SKIP LOCKED',
            ('queued', environment)).fetchall()]
    return db.fetch_all(conn, 'BgvRequest', state='queued', environment=environment)

def work_one(conn, request_id=None):
    cfg = config(); protection = Protection()
    skipped = False
    with auth_sessions.transaction(conn):
        queued = claim_candidates(conn, cfg.environment)
        if not bgv_policy.employment_check_enabled():
            # Employment screening switched off: a queued employer check is closed as skipped (not failed, never
            # sent, never blocking). Its consent snapshot stays; nothing else about the row changes.
            for r in queued:
                if r['operation'] in bgv_policy.EMPLOYMENT_OPERATIONS and (request_id is None or r['id'] == request_id):
                    auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET state=?, summary_json=?, updated_at=? WHERE id=? AND state=?',
                        (bgv_policy.EMPLOYMENT_SKIPPED_STATE, json.dumps({'message': bgv_policy.EMPLOYMENT_SKIPPED_MESSAGE, 'not_required': True}), stamp(), r['id'], 'queued'))
                    skipped = True
            queued = [r for r in queued if r['operation'] not in bgv_policy.EMPLOYMENT_OPERATIONS]
        rows = sorted((r for r in queued
                       if r['operation'] in {*CHECKS,*RESULTS.values(),'digilocker_details'} and (request_id is None or r['id']==request_id)), key=lambda r:r['created_at'])
        rows = [r for r in rows if not signzy_guard.blocked(conn,cfg,provider_operation(r,protection.open(r['protected_input'])))]
        if not rows:
            return skipped
        row = rows[0]
        auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET state=?, updated_at=? WHERE id=?', ('processing', stamp(), row['id']))
    # Claim is committed before the external call. Interrupted attempts are never resent automatically.
    try:
        data = protection.open(row['protected_input'])
        if row['operation']=='current_employer' and not (data['inputs'].get('pan') or data['inputs'].get('panNumber')):
            with auth_sessions.transaction(conn):
                auth_sessions.sql(conn,'UPDATE "BgvRequest" SET state=?,summary_json=?,updated_at=? WHERE id=?',
                    ('unavailable',json.dumps({'message':'PAN is required for employment screening. Share an issued PAN document through DigiLocker; support must reconcile this previous request.'}),stamp(),row['id']))
            return True

        if row['operation'] in RESULTS and (data['inputs'].get('matchType')!='exact' or row['operation']=='individual_search' and data['inputs'].get('caseCategory')!='criminal'):
            with auth_sessions.transaction(conn):
                auth_sessions.sql(conn,'UPDATE "BgvRequest" SET state=?,summary_json=?,updated_at=? WHERE id=?',
                    ('unavailable',json.dumps({'message':'This queued search is outside the current exact-screening scope. Support review required.'}),stamp(),row['id']))
            return True
        if os.getenv('DHASHU_BGV_POLICY_ENABLED')=='1':
            key={'current_employer':'current_employer','individual_search':'criminal_court','individual_result':'criminal_court','fir_search':'fir','fir_result':'fir','digilocker_details':'identity_details'}[row['operation']]
            try:
                allowed=bgv_policy.check_for(conn,row['user_id'],key,cfg.environment)
                if allowed != row.get('case_check_id'):
                    raise ApiError('case_mismatch','Queued check does not belong to the active plan.',409)
            except ApiError:
                with auth_sessions.transaction(conn):
                    auth_sessions.sql(conn,'UPDATE "BgvRequest" SET state=?,summary_json=?,updated_at=? WHERE id=?',
                        ('unavailable',json.dumps({'message':'The assigned plan or provider is not enabled. Support review required.'}),stamp(),row['id']))
                return True
        evidence = []
        provider_op=provider_operation(row,data)
        if provider_op!=row['operation'] and not (row['operation']=='current_employer' and provider_op=='employment_history'):
            raise ValueError('Unsupported provider operation mapping')
        summary = signzy_guard.execute(conn, cfg, Client(cfg), provider_op, data['inputs'], consent_confirmed=True, evidence_sink=evidence.append)
        item = evidence[0]
        item['binding'] = binding(row['user_id'], data['declared'])
        item['consent'] = data['consent']
        state = 'needs_review'
        if summary.get('error_code') or summary.get('http_status') not in (200, 202):
            state = 'unavailable'
        # full-journey (owner, 1 Dec live check): "No record(s) found" is a valid OUTCOME, not an outage:
        # it follows the same rule as an empty record list (below), never "could not run, we will try again".
        if summary.get('error_code') == 'no_records_found':
            state = 'needs_review'
        if summary.get('outcome') == 'transport_error_outcome_unknown':
            state = 'outcome_unknown'
        elif summary.get('http_status') == 202 and not summary.get('error_code'):
            state = 'pending'
        if row['operation'] in RESULTS and summary.get('http_status') in (200,202) and not summary.get('error_code'):
            try:
                body = (item.get('provider_response') or {}).get('json')
                if row['operation'] == 'fir_search':
                    from signzy.fir_search import result_identifier
                    result_identifier(body)
                else:
                    OPERATIONS['individual_result'].payload({'caseId':body.get('caseId')})
                state = 'result_available'
            except (ValueError, AttributeError):
                state = 'needs_review'
        if row['operation'] in RESULTS.values() and summary.get('outcome') == 'accepted_pending_confirmation' and not summary.get('error_code'):
            state = 'pending'
        public = {'fields': {}, 'message': 'Results require review.'}
        # Persist raw evidence before comparison so a comparison failure never loses a paid result.
        with auth_sessions.transaction(conn):
            auth_sessions.sql(conn,'INSERT INTO "BgvAttempt" (id,request_id,protected_evidence,created_at) VALUES (?,?,?,?)',
                (item['receipt_id'],row['id'],protection.seal(item),stamp()))
            auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET protected_result=? WHERE id=?', (protection.seal(item), row['id']))
        if row['operation'] == 'current_employer' and provider_op!='employment_history' and state == 'needs_review':
            status = ingest(conn, item, protection)
            saved = db.fetch_one(conn, 'BgvEvidence', id=item['receipt_id'])
            public['fields'] = json.loads(saved['fields_json'])
            state = status if status in ('verified', 'partially_verified') else 'needs_review'
        public['message']=summary.get('user_message') or public_message(row['operation'],state,summary)
        if summary.get('error_code'):
            public.update({k:summary[k] for k in ('error_code','action_owner','next_action','retry_automatically') if k in summary})
        if state not in ('unavailable','outcome_unknown'):
            import bgv_result_policy
            if row['operation'] in RESULTS.values():
                state,extra=bgv_result_policy.legal(conn,row,summary,protection)
                public.update(extra)
            elif row['operation']=='current_employer' and provider_op=='employment_history':
                import employment_lookup
                # "No record(s) found" (404) is the same outcome as an empty record list: the existing rule.
                body={'result':[]} if summary.get('error_code')=='no_records_found' else item['provider_response'].get('json')
                state,extra=employment_lookup.assess(body,data['declared'])
                public.update(extra)
            elif row['operation']=='current_employer':
                state,extra=bgv_result_policy.employment(item['provider_response'].get('json'),summary,state,bool(data.get('declared',{}).get('employer')))
                public.update(extra)
            elif row['operation']=='digilocker_details' and state=='needs_review' and summary.get('http_status')==200 and not summary.get('error_code'):
                # next-fixes item 3: a clean, consistent listing is 'verified' (it never was before, so it never auto-passed).
                state=details_state(conn,data,(item.get('provider_response') or {}).get('json'),protection)
                public['message']=('Name and date of birth match your Aadhaar.' if state=='verified'
                                   else 'Name or date of birth needs a person to compare with your Aadhaar.')
        from verification_progress import record_dates
        record_dates(public,state,stamp())
        with auth_sessions.transaction(conn):
            auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET state=?,summary_json=?,updated_at=? WHERE id=?',
                (state, json.dumps(public), stamp(), row['id']))
        if state not in ('queued','processing','pending','result_available'):
            settle_member(conn,row['user_id'])   # next-fixes item 1: verify with no member or admin tap
    except Exception as exc:
        # bgv-results: never silent. One structured line + a scrubbed Sentry event (class only),
        # then the same safe state: nothing is re-sent automatically.
        import provider_failure
        provider_failure.step_failed('bgv', row['operation'], exc, row['id'])
        with auth_sessions.transaction(conn):
            auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET state=?,summary_json=?,updated_at=? WHERE id=?',
                ('outcome_unknown', json.dumps({'message':'Support review needed. Please do not resubmit.'}), stamp(), row['id']))
    return True
