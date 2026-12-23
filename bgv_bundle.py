"""Consent-bound, durable screening orchestration. GETs never invoke providers.

Deterministic request IDs and case-level suppression prevent repeated paid calls.
Only a worker schedules linked results; uncertain calls require operator review.
"""
import launch_controls
import json
import os
import uuid
import auth_sessions
import db
import bgv_app
import bgv_policy
from api_contract import ApiError
from signzy.digilocker_details import documents
from digilocker_signup import BUNDLE_VERSION, SCREENING_VERSIONS, bundle_consent

AUTO_RESULT_RECHECKS = 10   # next-fixes item 1: re-asks of a pending court/FIR RESULT within its 30-minute window


def automatic_rechecks():
    """How many times the worker re-asks Signzy for a pending court/FIR result by itself. next-fixes item 1
    (owner, 2 Dec): on by default (was 0, so only the member's tap ever collected a result). Only the result
    lookup is re-asked, never the paid search. DHASHU_BGV_AUTO_RESULT_RECHECKS=0 turns it off (0-10)."""
    raw=os.getenv('DHASHU_BGV_AUTO_RESULT_RECHECKS','').strip()
    if not raw:return AUTO_RESULT_RECHECKS
    try:return max(0,min(AUTO_RESULT_RECHECKS,int(raw)))
    except ValueError:return AUTO_RESULT_RECHECKS

def latest(conn,uid,environment):
    rows=[r for r in db.fetch_all(conn,'DigiLockerSession',user_id=uid) if r['environment']==environment]
    return max(rows,key=lambda r:r['created_at']) if rows else None

def consent(conn,uid,body):
    cfg=bgv_app.config()
    if body.get('consent') is not True or body.get('consent_version')!=BUNDLE_VERSION:
        raise ApiError('validation_error','Confirm screening consent first.')
    # Employment screening switched off: an employer sent by an older app is ignored (the self-declared
    # employer stays in Stats); nothing about employment is added to the consent bundle.
    employment=bgv_policy.employment_check_enabled()
    employer=body.get('employer','') if employment else ''
    if not isinstance(employer,str) or len(employer)>200 or any(ord(c)<32 for c in employer):
        raise ApiError('validation_error','Check your declared employer.')
    bgv_policy.check_for(conn,uid,'identity_details',cfg.environment)
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)  # perf-rowlock (was a table-wide LOCK TABLE)
        row=latest(conn,uid,cfg.environment)
        if not row or row['id']!=body.get('session_id') or row['state']!='complete':
            raise ApiError('identity_required','Complete the current DigiLocker session first.',409)
        value=bgv_app.Protection().open(row['protected_result'])
        old=value.get('_bundle',{})
        if not employment:employer=old.get('employer') or ''   # an earlier declaration is kept as it was, never used
        # An employer declaration is immutable once any employer request exists.
        elif old.get('employer')!=employer.strip() and db.fetch_all(conn,'BgvRequest',user_id=uid,operation='current_employer',environment=cfg.environment):
            raise ApiError('already_submitted','Your employer check is already submitted. Contact support to change its declaration.',409)
        value['_bundle']={'version':BUNDLE_VERSION,'accepted_at':old.get('accepted_at',bgv_app.stamp()),
                          'pan_scope':row['consent_version'] in SCREENING_VERSIONS,'employer':employer.strip()}
        auth_sessions.sql(conn,'UPDATE "DigiLockerSession" SET protected_result=? WHERE id=?',
                          (bgv_app.Protection().seal(value),row['id']))

def request_id(sid,operation):
    return str(uuid.uuid5(uuid.NAMESPACE_URL,'dhashu:bgv:'+sid+':'+operation))

def detail_data(request,protection):
    if not request or request['state'] not in ('needs_review','verified') or not request.get('protected_result'):return None
    evidence=protection.open(request['protected_result'])
    response=evidence.get('provider_response') or {}
    if response.get('http_status')!=200:return None
    try:return documents(response.get('json'))
    except ValueError:return None

def schedule(conn, user_id=None, employment_only=False):
    from digilocker_photo_cache import purge_expired
    purge_expired(conn)
    if not launch_controls.bgv_enabled():
        return
    cfg=bgv_app.config(); protection=bgv_app.Protection()
    sessions=sorted(db.fetch_all(conn,'DigiLockerSession',**({'user_id':user_id} if user_id else {})),key=lambda r:r['created_at'],reverse=True)
    # quick-fixes item 15: a check the owner turned Off is never queued (no paid call). Turning it back on lets the
    # next pass queue it once, through the same deterministic request ids (never charged twice).
    import verification_rules
    off=verification_rules.off_operations(verification_rules.current(conn)['rules'])
    seen=set()
    for row in sessions:
        uid=row['user_id']
        if row['environment']!=cfg.environment or uid in seen:continue
        seen.add(uid)
        if row['state']!='complete':continue
        identity=protection.open(row['protected_result']); bundle=identity.get('_bundle',{})
        if bundle.get('version')!=BUNDLE_VERSION:continue
        try:
            identity_check=bgv_policy.check_for(conn,uid,'identity_details',cfg.environment)
            if identity_check!=row.get('case_check_id'):continue
            from digilocker_photo_cache import cache
            cache(conn,row)
            for operation in (() if employment_only else tuple(op for op in ('individual_search','fir_search') if op not in off)):
                inputs={'name':identity['name'],'address':identity['document_address'],'matchType':'exact'}
                if operation=='individual_search':inputs['caseCategory']='criminal'
                queue(conn,row,bundle,operation,inputs,{})
            details_id=request_id(row['id'],'digilocker_details')
            # The document listing serves the 'documents' check (and PAN for employment only while that is switched on).
            if bundle.get('pan_scope') and 'digilocker_details' not in off:
                with auth_sessions.transaction(conn):
                    db.lock_user_rows(conn, uid)  # perf-rowlock
                    if not db.fetch_one(conn,'BgvRequest',id=details_id):
                        linked=protection.open(row['protected_session'])
                        snapshot={'inputs':{'requestId':linked['requestId']},'declared':{},'bundle_session_id':row['id'],
                                  'consent':{'version':BUNDLE_VERSION,'text':bundle_consent(),'user_id':uid,'accepted_at':bundle['accepted_at']}}
                        now=bgv_app.stamp()
                        auth_sessions.sql(conn,'INSERT INTO "BgvRequest" (id,user_id,operation,environment,state,protected_input,created_at,updated_at,case_check_id) VALUES (?,?,?,?,?,?,?,?,?)',
                            (details_id,uid,'digilocker_details',cfg.environment,'queued',protection.seal(snapshot),now,now,identity_check))
            # Employment screening switched off (bgv_policy.employment_check_enabled): 'current_employer' is in `off`,
            # so PAN is never looked up and no employer check is queued.
            if 'current_employer' in off:continue
            detail_request=db.fetch_one(conn,'BgvRequest',id=details_id)
            details=detail_data(detail_request,protection)
            # The listing's account name must agree with the Aadhaar legal name.
            import employment_lookup
            waiting_details=detail_request and detail_request['state'] in ('queued','processing','pending')
            employment_inputs=None if waiting_details else employment_lookup.inputs(conn,uid,identity,details)
            if employment_inputs:
                queue(conn,row,bundle,'current_employer',employment_inputs,{'name':identity['name'],**({'employer':bundle['employer']} if bundle.get('employer') else {})})
        except ApiError as error:
            import logging
            logging.warning('BGV scheduling blocked user=%s code=%s',uid,getattr(error,'code',type(error).__name__))
            # Disabled plan / existing work is not permission to retry a paid call.
            continue
    if employment_only:return
    # Automatic linked result lookups apply only to this explicitly consented workflow.
    for row in db.fetch_all(conn,'BgvRequest',environment=cfg.environment,**({'user_id':user_id} if user_id else {})):
        snapshot=protection.open(row['protected_input'])
        if not snapshot.get('bundle_session_id'):continue
        if row['operation'] in bgv_app.RESULTS and snapshot['inputs'].get('matchType')!='exact':continue
        try:
            if row['operation'] in bgv_app.RESULTS and row['state']=='result_available' and bgv_app.RESULTS[row['operation']] not in off and not db.fetch_all(conn,'BgvRequest',parent_request_id=row['id']):
                bgv_app.fetch_result(conn,row['user_id'],row['id'],request_id(row['id'],'result'))
            elif bgv_app.poll_due(row,automatic_rechecks()):
                # next-fixes item 1: growing gaps (30 s, 1, 2, 4, 8 min) for 30 minutes; the same lookup, no new search.
                bgv_app.auto_poll(conn,row)
        except ApiError:continue

PAN_RETRY_LIMIT = (3, 3600)   # signup-pay: "Try again" after adding PAN in DigiLocker, 3 an hour


def pan_retry(conn, uid):
    """signup-pay (owner, 1 Dec): the member's DigiLocker had no PAN document. After they add it
    in DigiLocker ("PAN Verification Record"), Try again reads the documents of their completed
    consent session again. No new DigiLocker link is created, so none of the 5 daily tries is used,
    and the verified Aadhaar identity stays as it is. Only when PAN really was missing; rate-limited."""
    cfg = bgv_app.config()
    if not bgv_policy.employment_check_enabled():
        # PAN is only used for employment screening, which is switched off: nothing to fetch.
        raise ApiError('not_pending', 'Your PAN does not need to be fetched again.', 409)
    row = latest(conn, uid, cfg.environment)
    if not row or row['state'] != 'complete':
        raise ApiError('not_found', 'Finish DigiLocker first.', 404)
    detail = db.fetch_one(conn, 'BgvRequest', id=request_id(row['id'], 'digilocker_details'), user_id=uid)
    data = detail_data(detail, bgv_app.Protection())
    if not data or data['pan_state'] != 'not_shared':
        raise ApiError('not_pending', 'Your PAN does not need to be fetched again.', 409)
    if not auth_sessions.throttle(conn, ['pan-retry:' + uid], *PAN_RETRY_LIMIT):
        raise ApiError('rate_limited', 'Please wait a little before trying again.', 429)
    with auth_sessions.transaction(conn):
        changed = auth_sessions.sql(conn, 'UPDATE "BgvRequest" SET state=?,updated_at=? WHERE id=? AND user_id=? AND state=?',
                                    ('queued', bgv_app.stamp(), detail['id'], uid, detail['state']))
        if changed.rowcount != 1:
            raise ApiError('request_conflict', 'Your PAN is already being fetched.', 409)


def queue(conn,session,bundle,operation,inputs,declared):
    key={'individual_search':'criminal_court','fir_search':'fir','current_employer':'current_employer'}[operation]
    if operation=='current_employer' and not bgv_policy.employment_check_enabled():return   # switched off: never queued
    try:case_check=bgv_policy.check_for(conn,session['user_id'],key,session['environment'])
    except ApiError:return
    # No automatic reassessment, including after definitive failure or a new consent link.
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, session['user_id'])  # perf-rowlock
        existing=db.fetch_all(conn,'BgvRequest',user_id=session['user_id'],operation=operation,environment=session['environment'])
        if any(r.get('case_check_id')==case_check and (operation=='current_employer' or bgv_app.Protection().open(r['protected_input'])['inputs'].get('matchType')=='exact') for r in existing):return
        provider_operation='employment_history' if operation=='current_employer' else operation
        values=bgv_app.OPERATIONS[provider_operation].payload(inputs)
        now=bgv_app.stamp()
        snapshot={'inputs':values,'declared':declared,'provider_operation':provider_operation,'bundle_session_id':session['id'],
                  'consent':{'version':BUNDLE_VERSION,'text':bundle_consent(),'user_id':session['user_id'],'accepted_at':bundle['accepted_at']}}
        auth_sessions.sql(conn,'INSERT INTO "BgvRequest" (id,user_id,operation,environment,state,protected_input,created_at,updated_at,case_check_id) VALUES (?,?,?,?,?,?,?,?,?)',
            (request_id(session['id'],operation+(':exact-v1' if operation in bgv_app.RESULTS else '')),session['user_id'],operation,session['environment'],'queued',bgv_app.Protection().seal(snapshot),now,now,case_check))

def view(conn,uid):
    try:cfg=bgv_app.config()
    except ApiError:return {'enabled':False}
    row=latest(conn,uid,cfg.environment)
    # Employment screening switched off: no PAN, employer or employment fields at all (the app hides that UI).
    employment=bgv_policy.employment_check_enabled()
    result={'enabled':True,'consent_version':BUNDLE_VERSION,'consent_text':bundle_consent(),'consented':False,'employment_check_enabled':employment,
            **({'pan_state':'not_requested','employer_declared':False} if employment else {})}
    user=db.fetch_one(conn,'User',id=uid)
    stats=json.loads(user.get('stats_json','{}')) if user else {}
    if type(stats.get('age')) is int:result['declared_age']=stats['age']
    if not row or row['state']!='complete':return result
    photo=bgv_app.Protection().open(row['protected_photo']) if row.get('protected_photo') else {}
    result['photo_sources']={'aadhaar_reference_available':bool(row.get('protected_photo')),'aadhaar_image_available':bool(photo.get('image_base64')),
                             'aadhaar_download_state':photo.get('download_state','not_started'),'pan_photo_available':False,
                             'pan_photo_state':'not_provided_by_get_details','avatar_state':'not_generated'}
    value=bgv_app.Protection().open(row['protected_result']); bundle=value.get('_bundle',{})
    result.update(session_id=row['id'],consented=bundle.get('version')==BUNDLE_VERSION)
    detail=db.fetch_one(conn,'BgvRequest',id=request_id(row['id'],'digilocker_details'),user_id=uid)
    data=detail_data(detail,bgv_app.Protection())
    if not employment:
        if data:
            result['mobile_available']=bool(data['mobile'])
            result['identity_name_match']=' '.join((data['name'] or '').casefold().split())==' '.join(value['name'].casefold().split())
        return result
    result['employer_declared']=bool(bundle.get('employer')) or bool(db.fetch_all(conn,'BgvRequest',user_id=uid,operation='current_employer',environment=cfg.environment))
    if data:
        result['pan_state']=data['pan_state']; result['mobile_available']=bool(data['mobile'])
        # signup-pay: DigiLocker had no PAN document; the member can add it there and try again.
        result['pan_retry_available']=data['pan_state']=='not_shared'
        result['identity_name_match']=' '.join((data['name'] or '').casefold().split())==' '.join(value['name'].casefold().split())
    elif detail:result['pan_state']='pending' if detail['state'] in ('queued','processing','pending') else 'unavailable'
    elif bundle.get('pan_scope'):result['pan_state']='pending'
    import employment_lookup
    result['employment_identifier_available']=bool(employment_lookup.inputs(conn,uid,value,data))
    result['pan_source']='DigiLocker issued PAN document; not Aadhaar'
    if not result['employment_identifier_available']:
        result['employment_blocker']='Add your issued PAN document in DigiLocker and use Try again for employment screening.' if not data or not data.get('pan') else 'The DigiLocker account name does not match the Aadhaar name. Support must review before PAN can be used.'
    if not result['consented']:
        result['employment_blocker']='Confirm the current background-check consent.'
    try:
        if bgv_policy.check_for(conn,uid,'identity_details',cfg.environment)!=row.get('case_check_id'):
            result['employment_blocker']='The DigiLocker session belongs to a different verification plan. Support must reconcile it.'
    except ApiError:
        result['employment_blocker']='Your identity verification plan needs support review.'
    if detail and detail['state'] in ('queued','processing','pending'):
        result['employment_blocker']='Waiting for document retrieval to finish. Completed checks stay saved.'
    try:bgv_policy.check_for(conn,uid,'current_employer',cfg.environment)
    except ApiError:result['employment_blocker']='Employment screening is not enabled in your assigned verification plan.'
    return result
