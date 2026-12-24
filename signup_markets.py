"""Environment-specific coverage for the three selected launch cities, no user-ID allowlist."""
import json
import auth_sessions
import bgv_policy
from signzy import runtime
import db
import launch_cities
from api_contract import ApiError

def ensure(conn,uid):
    user=db.fetch_one(conn,'User',id=uid)
    if not user:raise ApiError('not_found','Account not found.',404)
    stats=json.loads(user['stats_json'] or '{}')
    city=launch_cities.find(stats.get('city'))
    if not city or not city['enabled']:raise ApiError('launch_city_required','Choose Bangalore, Delhi or Mumbai before verification.',409)
    env=runtime.environment()
    if not (runtime.full_flow_ready() if runtime.production() else runtime.active()):
        raise ApiError('market_unavailable','Verification is temporarily unavailable.',503)
    def existing_case(member):
        case=db.fetch_one(conn,'BgvCase',id=member['active_bgv_case_id'],user_id=uid)
        if not case or case['environment']!=env:
            raise ApiError('environment_mismatch','This account belongs to a different verification environment. Contact support.',409)
        return case['id']
    if user.get('active_bgv_case_id'):return existing_case(user)
    if any(r['environment']!=env for r in db.fetch_all(conn,'DigiLockerSession',user_id=uid)):
        raise ApiError('environment_mismatch','This account belongs to a different verification environment. Contact support.',409)
    code=city['code'];pid=f'IN-{code}-signup-v1'
    checks=[{**check,**({'label':'Liveness Secure','operations':['liveness_secure_create','liveness_secure_data']} if check['key']=='liveness' else {})} for check in bgv_policy.CHECKS]
    for check in checks:check.pop('blocked_reason',None)
    definition=json.dumps({'id':pid,'country':'IN','city':code,'checks':checks,'total':147,'currency':None,'approval_gate':'evidence_required'},sort_keys=True,separators=(',',':'))
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)  # perf-rowlock (was a table-wide LOCK TABLE)
        fresh=db.fetch_one(conn,'User',id=uid)
        if fresh.get('active_bgv_case_id'):return existing_case(fresh)
        existing=db.fetch_one(conn,'BgvPolicy',id=pid)
        if existing and existing['definition_json']!=definition:raise ApiError('policy_version_conflict','This market policy needs a new version.',409)
        auth_sessions.sql(conn,'INSERT INTO "BgvPolicy" (id,definition_json,created_at) VALUES (?,?,?) ON CONFLICT (id) DO NOTHING',(pid,definition,bgv_policy.stamp()))
        auth_sessions.sql(conn,'INSERT INTO "BgvMarketPolicy" (country_code,city_code,policy_id) VALUES (?,?,?) ON CONFLICT (country_code,city_code) DO NOTHING',('IN',code,pid))
        # Retain the pilot's existing policy. Never override disabled live coverage.
        conflict = 'ON CONFLICT DO NOTHING' if runtime.production() else 'ON CONFLICT (id) DO UPDATE SET state=excluded.state'
        for check in checks:
            coverage_id = 'signzy-IN-'+code+'-'+check['key']+('-production' if runtime.production() else '')
            auth_sessions.sql(conn,'INSERT INTO "BgvProviderCoverage" (id,provider,check_key,country_code,city_code,environment,state) VALUES (?,?,?,?,?,?,?) '+conflict,
                (coverage_id,'signzy',check['key'],'IN',code,env,'active' if runtime.production() else 'pilot'))
        import uuid
        cid=str(uuid.uuid4())
        auth_sessions.sql(conn,'INSERT INTO "BgvCase" (id,user_id,policy_id,country_code,city_code,environment,definition_json,assignment_reason,created_at) VALUES (?,?,?,?,?,?,?,?,?)',(cid,uid,pid,'IN',code,env,definition,'Account selected an enabled launch city during authenticated signup.',bgv_policy.stamp()))
        for check in checks:auth_sessions.sql(conn,'INSERT INTO "BgvCaseCheck" (id,case_id,check_definition_id,provider) VALUES (?,?,?,?)',(str(uuid.uuid4()),cid,check['key'],'signzy'))
        auth_sessions.sql(conn,'UPDATE "User" SET active_bgv_case_id=? WHERE id=?',(cid,uid))
    return cid
