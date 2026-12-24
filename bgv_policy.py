"""Versioned market policy snapshots. No provider calls or account approvals."""
import json
import os
import uuid
# datetime: stamp() now delegates to timestamps.utc_now_iso()
import auth_sessions
import db
from api_contract import ApiError

POLICY_ID='IN-BLR-phase1-v2'
CHECKS=[
    {'key':'identity_details','label':'DigiLocker identity details','phase':'1a','operations':['digilocker_create_url','digilocker_eaadhaar'],'cost':7},
    {'key':'current_employer','label':'Current employer','phase':'1a','operations':['current_employer'],'cost':4},
    {'key':'liveness','label':'Liveness Secure / Face Smart','phase':'1a','operations':['smart_verification'],'cost':6,'blocked_reason':'Vendor upload/capture contract and reference-image source required'},
    {'key':'criminal_court','label':'Criminal court screening','phase':'1b','operations':['individual_search','individual_result'],'cost':80},
    {'key':'fir','label':'FIR screening','phase':'1b','operations':['fir_search','fir_result'],'cost':50},
]

# Employment screening switch. The ONE place that decides whether the employment check exists at all
# (consent wording, PAN prompts, queueing, the worker, approval rules, admin review, the app's employment UI and
# match/REACH summaries). Off by default: nothing employment-related is requested, queued, shown as verified or
# required. The Signzy employment code stays in place behind it so a provider (e.g. OnGrid) can be switched on
# later without re-plumbing. CHECKS above is a published, versioned definition and is deliberately unchanged.
EMPLOYMENT_SWITCH='DHASHU_EMPLOYMENT_CHECK_ENABLED'
EMPLOYMENT_CHECK_KEY='current_employer'                       # BgvCaseCheck key
EMPLOYMENT_OPERATIONS=frozenset({'current_employer','employment_history'})   # request / provider operations
EMPLOYMENT_SKIPPED_STATE='skipped'
EMPLOYMENT_SKIPPED_MESSAGE='Employment screening is switched off. This check was not run and is not required.'

def employment_check_enabled(environ=None):
    """True only when DHASHU_EMPLOYMENT_CHECK_ENABLED is 1 / true / yes / on (any case)."""
    value=os.environ.get('DHASHU_EMPLOYMENT_CHECK_ENABLED','') if environ is None else environ.get(EMPLOYMENT_SWITCH,'')
    return str(value).strip().lower() in ('1','true','yes','on')

def stamp():
    import timestamps
    return timestamps.utc_now_iso()


def _lineage_depth(row, by_id):
    """How many parent hops this BGV request has inside `by_id` (a result-fetch
    child is newer than the request it was fetched for)."""
    depth, seen, parent = 0, set(), row.get('parent_request_id')
    while parent and parent in by_id and parent not in seen:
        seen.add(parent); depth += 1; parent = by_id[parent].get('parent_request_id')
    return depth


def newest_first(rows):
    """Deterministic newest-first order. created_at first; on a tie a child request
    sorts before its parent, then the row id decides (never arbitrary)."""
    by_id = {r['id']: r for r in rows}
    return sorted(rows, key=lambda r: (r['created_at'], _lineage_depth(r, by_id), r['id']), reverse=True)


def seed(conn):
    """Explicit operator setup; never silently change an existing version."""
    policy={'id':POLICY_ID,'checks':CHECKS,'total':147,'currency':None,
            'approval_gate':'not_configured','country':'IN','city':'BLR'}
    raw=json.dumps(policy,sort_keys=True,separators=(',',':'))
    with auth_sessions.transaction(conn):
        existing=db.fetch_one(conn,'BgvPolicy',id=POLICY_ID)
        if existing and existing['definition_json'] != raw:
            raise ValueError('Published policy differs. Create a new version; do not overwrite it.')
        if not existing:
            auth_sessions.sql(conn,'INSERT INTO "BgvPolicy" (id,definition_json,created_at) VALUES (?,?,?)',(POLICY_ID,raw,stamp()))
        # Exact launch market only; there is no assumed global/country fallback.
        auth_sessions.sql(conn,'INSERT INTO "BgvMarketPolicy" (country_code,city_code,policy_id) VALUES (?,?,?) ON CONFLICT (country_code,city_code) DO NOTHING',('IN','BLR',POLICY_ID))
        for check in CHECKS:
            auth_sessions.sql(conn,'INSERT INTO "BgvProviderCoverage" (id,provider,check_key,country_code,city_code,environment,state) VALUES (?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING',
                ('signzy-IN-BLR-'+check['key'],'signzy',check['key'],'IN','BLR','preproduction','contract_missing' if check['key']=='liveness' else 'pilot'))
    return policy

def assign(conn,uid,country,city,reason):
    if os.getenv('SIGNZY_ENV','preproduction')!='preproduction':
        raise ValueError('Pilot assignment is only available in preproduction')
    if not isinstance(reason,str) or not reason.strip() or len(reason)>500:
        raise ValueError('An operator assignment reason is required')
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)  # perf-rowlock (was a table-wide LOCK TABLE)
        user=db.fetch_one(conn,'User',id=uid)
        if not user: raise ValueError('Unknown account')
        if user.get('active_bgv_case_id'): raise ValueError('Account already has an active case; explicit reassessment is required')
        route=db.fetch_one(conn,'BgvMarketPolicy',country_code=country,city_code=city)
        if not route: raise ValueError('No policy configured for this exact market')
        policy=db.fetch_one(conn,'BgvPolicy',id=route['policy_id'])
        if not policy: raise ValueError('Policy definition missing')
        definition=json.loads(policy['definition_json'])
        cid=str(uuid.uuid4())
        auth_sessions.sql(conn,'INSERT INTO "BgvCase" (id,user_id,policy_id,country_code,city_code,environment,definition_json,assignment_reason,created_at) VALUES (?,?,?,?,?,?,?,?,?)',
            (cid,uid,policy['id'],country,city,'preproduction',policy['definition_json'],reason.strip(),stamp()))
        for check in definition['checks']:
            auth_sessions.sql(conn,'INSERT INTO "BgvCaseCheck" (id,case_id,check_definition_id,provider) VALUES (?,?,?,?)',
                (str(uuid.uuid4()),cid,check['key'],'signzy'))
        auth_sessions.sql(conn,'UPDATE "User" SET active_bgv_case_id=? WHERE id=?',(cid,uid))
    return cid

def check_for(conn,uid,key,environment):
    if os.getenv('DHASHU_BGV_POLICY_ENABLED') != '1': return None
    user=db.fetch_one(conn,'User',id=uid)
    case=db.fetch_one(conn,'BgvCase',id=user.get('active_bgv_case_id')) if user and user.get('active_bgv_case_id') else None
    if not case or case['user_id'] != uid or case['environment'] != environment:
        raise ApiError('bgv_plan_required','Support must assign your market verification plan before testing.',409)
    selected=next((c for c in json.loads(case['definition_json'])['checks'] if c['key']==key),None)
    coverage=db.fetch_one(conn,'BgvProviderCoverage',provider='signzy',check_key=key,country_code=case['country_code'],city_code=case['city_code'],environment=environment)
    if not selected or selected.get('blocked_reason') or not coverage or coverage['state'] != ('active' if environment=='production' else 'pilot'):
        raise ApiError('check_unavailable','This check has no enabled provider for your market.',503)
    row=db.fetch_one(conn,'BgvCaseCheck',case_id=case['id'],check_definition_id=key)
    if not row or row['provider']!='signzy': raise ApiError('check_unavailable','This check has no connected provider in your assigned plan.',409)
    return row['id']

def view(conn,uid):
    user=db.fetch_one(conn,'User',id=uid)
    case=db.fetch_one(conn,'BgvCase',id=user.get('active_bgv_case_id')) if user and user.get('active_bgv_case_id') else None
    if not case or case['user_id'] != uid or case['environment'] != os.getenv('SIGNZY_ENV','preproduction'):
        return {'assigned':False,'policy_enforced':os.getenv('DHASHU_BGV_POLICY_ENABLED')=='1'}
    definition=json.loads(case['definition_json'])
    checks=[]
    employment=employment_check_enabled()
    for item in definition['checks']:
        if item['key']==EMPLOYMENT_CHECK_KEY and not employment:continue   # switched off: not part of the plan shown
        check=db.fetch_one(conn,'BgvCaseCheck',case_id=case['id'],check_definition_id=item['key'])
        requests=[r for r in db.fetch_all(conn,'BgvRequest',user_id=uid,case_check_id=check['id']) if r['operation']!='digilocker_details'] if check else []
        sessions=db.fetch_all(conn,'DigiLockerSession',user_id=uid,case_check_id=check['id']) if check else []
        attempts=newest_first(requests+sessions)
        latest=attempts[0] if attempts else None
        entry={'key':item['key'],'label':item['label'],'phase':item['phase'],
            'state':'blocked' if item.get('blocked_reason') else latest['state'] if latest else 'not_started',
            'message':item.get('blocked_reason'), 'provider':check['provider'] if check else None}
        reviews=newest_first(db.fetch_all(conn,'BgvReview',case_check_id=check['id'])) if check else []
        if reviews:
            review=reviews[0]
            attempts=newest_first(db.fetch_all(conn,'BgvAttempt',request_id=latest['id'])) if latest and 'operation' in latest else []
            current_source=attempts[0]['id'] if attempts else latest['id'] if latest else None
            if review['decision']=='waived' or review['source_id']==current_source:
                entry['review_decision']=review['decision']
                entry['state']='waived' if review['decision']=='waived' else 'reviewed_'+review['decision']
        # quick-fixes item 15: the owner's Verification rules for this check (required / optional / off; auto / manual).
        rule_key={'criminal_court':'court','fir':'fir','current_employer':'employment','identity_details':'documents'}.get(item['key'])
        if rule_key:
            import verification_rules
            rules=verification_rules.current(conn)['rules']
            entry['requirement']=verification_rules.requirement(rules,rule_key,json.loads(user.get('stats_json') or '{}'))
            entry['review']=rules[rule_key]['review']
        checks.append(entry)
    return {'assigned':True,'case_id':case['id'],'policy_id':case['policy_id'],'country':case['country_code'],
            'city':case['city_code'],'environment':case['environment'],'checks':checks,
            'approval_gate':definition['approval_gate'],'overall_approval':False}

def review(conn,case_check_id,source_id,decision,reason,reviewer):
    """Private operator decision; never an overall approval or matching unlock."""
    if decision not in ('satisfied','needs_review','not_satisfied','waived') or not isinstance(reason,str) or not reason.strip() or len(reason)>2000 or not isinstance(reviewer,str) or not reviewer.strip() or len(reviewer)>120:
        raise ValueError('Decision, operator identity and a review reason are required')
    # Import lazily: the app imports policy for routing.
    from bgv_app import Protection
    protection=Protection()
    with auth_sessions.transaction(conn):
        check=db.fetch_one(conn,'BgvCaseCheck',id=case_check_id)
        if not check: raise ValueError('Unknown case check')
        if check['check_definition_id']==EMPLOYMENT_CHECK_KEY and not employment_check_enabled():
            raise ValueError('Employment screening is switched off; there is nothing to review')
        case=db.fetch_one(conn,'BgvCase',id=check['case_id'])
        if decision=='waived':
            if source_id: raise ValueError('Waivers are exceptions, not evidence verification; omit source-id')
        else:
            attempt=db.fetch_one(conn,'BgvAttempt',id=source_id)
            source=db.fetch_one(conn,'BgvRequest',id=attempt['request_id']) if attempt else db.fetch_one(conn,'DigiLockerSession',id=source_id)
            if not source or source.get('case_check_id')!=case_check_id or source['user_id']!=case['user_id'] or source['environment']!=case['environment']:
                raise ValueError('Evidence does not belong to this account/case/environment')
            # bgv-results: employment answers that need a person (no current employer confirmed, only past
            # employment, a different employer) can be reviewed too; they are never verified automatically.
            ready=('needs_review','verified','partially_verified','complete')+(('not_confirmed','history_available','record_available','employment_mismatch') if source.get('operation')=='current_employer' else ())
            if source['state'] not in ready:
                raise ValueError('Evidence is not ready for review')
            if source.get('operation') in ('individual_search','fir_search'):
                raise ValueError('Review the linked result, not the search acknowledgement')
        rid=str(uuid.uuid4())
        auth_sessions.sql(conn,'INSERT INTO "BgvReview" (id,case_check_id,source_id,decision,protected_note,created_at) VALUES (?,?,?,?,?,?)',
            (rid,case_check_id,source_id,decision,protection.seal({'reason':reason.strip(),'reviewer':reviewer.strip()}),stamp()))
        if decision=='not_satisfied':
            import push_service   # push batch: "A verification step needs your attention." (no detail)
            push_service.notify(conn,case['user_id'],'verification_attention',rid)
    return {'review_id':rid,'decision':decision,'overall_approval':False}
