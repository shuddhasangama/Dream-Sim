"""Durable, credential/environment-scoped provider pauses; never retries paid work.

speed-verify add-on 5: an authentication_failed pause re-checks itself after a back-off
(5, 15, then every 60 minutes) with ONE lightweight, non-billable provider call (PROBE),
and resumes on success. Billing/credit pauses keep the manual resume. Only the error code
is ever logged or sent to Sentry; never the token, response body or member data."""
import hashlib,logging,time,uuid,urllib.request,urllib.error
import db,auth_sessions
from api_contract import ApiError
from signzy.errors import action
GLOBAL={'credits_unavailable','payment_required','authentication_failed'}
TIMED={'rate_limited':60,'provider_unavailable':300}
AUTO_RECHECK={'authentication_failed'}
BACKOFF=(300,900,3600)
log=logging.getLogger('dhashu.signzy_guard')

def prefix(cfg):return cfg.environment+':'+hashlib.sha256(cfg.token.encode()).hexdigest()[:24]+':'
def blocked(conn,cfg,operation):
 now=int(time.time())
 for scope in ('*',operation):
  r=db.fetch_one(conn,'SignzyGuard',id=prefix(cfg)+scope)
  if r and r['active'] and (r['paused_until']==0 or r['paused_until']>now):return r
 return None

def require_available(conn,cfg,operation):
 r=blocked(conn,cfg,operation)
 if r:raise ApiError('provider_paused',action(r['error_code'])['user_message'],503)

# dec3 (P0): calls made with ONE member's own provider request (a DigiLocker requestId, a liveness
# token). A 401/403 on these usually means that member's session was not finished, was cancelled,
# expired or is unknown to Signzy: it is never a reason to stop every member.
REQUEST_SCOPED={'digilocker_eaadhaar','liveness_secure_data'}

def record(conn,cfg,operation,summary):
 """Record a pause for this credential when the result proves one is needed, and return the
 summary the caller should act on (possibly re-classified, never with provider text).

 dec3 (P0, 3 Dec): an authentication_failed answer pauses EVERY member only when the guard's
 own probe confirms that Signzy refuses the credentials (PROBE returns 'auth'). An unconfirmed
 401/403 on a request-scoped call becomes 'session_incomplete' for that member alone (calm
 "Try again", no pause, no admin reset); on any other call it is a temporary
 'provider_unavailable' for that request (no pause)."""
 kind=summary.get('error_code')
 if kind in ('authentication_failed','access_denied'):
  confirmed=kind=='authentication_failed' and _credentials_refused(cfg)
  if confirmed:
   pass                                   # a real key/credential failure: global pause below
  elif operation in REQUEST_SCOPED:
   log.info('Signzy %s refused one member request (%s): member-scoped, no pause',operation,kind)
   out={**summary,**action('session_incomplete'),'scope':'request','provider_code':kind}
   if operation.startswith('liveness'):out['user_message']="The face check wasn't finished. Try again."
   return out
  elif kind=='authentication_failed':
   log.warning('Signzy %s answered authentication_failed but the probe accepted the key: no pause',operation)
   return {**summary,**action('provider_unavailable'),'scope':'request','provider_code':kind}
 if kind not in GLOBAL|{'access_denied'}|set(TIMED):return summary
 scope='*' if kind in GLOBAL else operation;now=int(time.time())
 with auth_sessions.transaction(conn):
  auth_sessions.sql(conn,'INSERT INTO "SignzyGuard" (id,environment,operation,error_code,paused_until,active,updated_at) VALUES (?,?,?,?,?,1,?) ON CONFLICT (id) DO UPDATE SET error_code=excluded.error_code,paused_until=excluded.paused_until,active=1,updated_at=excluded.updated_at,resume_reason=NULL,recheck_count=0,last_recheck_at=NULL',
    (prefix(cfg)+scope,cfg.environment,scope,kind,now+TIMED[kind] if kind in TIMED else 0,now))

  _report(kind,'paused')
 return summary

def _credentials_refused(cfg):
 """True only when the guard's own non-billable probe gets 401 for this credential."""
 try:return PROBE(cfg)=='auth'
 except Exception:return False

def _report(code,event):
 # Code only: no token, no provider body, no member or request identifiers.
 log.warning('Signzy guard %s: %s',event,code)
 try:
  import sentry_sdk
  sentry_sdk.capture_message('Signzy guard '+event+': '+code,level='warning')
 except Exception:pass

def probe(cfg):
 """One lightweight authenticated request that runs no check and costs nothing: a GET on
 the API base. 401/403-with-auth-text means the credentials are still refused; any other
 answer means they were accepted. Returns 'ok', 'auth' or 'unreachable'. Tests replace PROBE."""
 from signzy.client import BASES
 req=urllib.request.Request(BASES[cfg.environment],method='GET',headers={'Authorization':cfg.token,'Accept':'application/json'})
 try:
  with urllib.request.urlopen(req,timeout=10) as r:return 'ok' if r.status!=401 else 'auth'
 except urllib.error.HTTPError as e:return 'auth' if e.code==401 else 'ok'
 except Exception:return 'unreachable'
PROBE=probe

def next_recheck_at(row):
 if row['error_code'] not in AUTO_RECHECK or not row['active']:return None
 count=int(row.get('recheck_count') or 0)
 return int(row.get('last_recheck_at') or row['updated_at'])+BACKOFF[min(count,len(BACKOFF)-1)]

def recheck_due(conn,cfg,now=None):
 """Run at most one re-check for this credential's authentication pause when its back-off
 has passed. The claim is atomic, so concurrent workers/requests never probe twice."""
 if not cfg.token:return None
 now=int(now or time.time());gid=prefix(cfg)+'*'
 r=db.fetch_one(conn,'SignzyGuard',id=gid)
 due=r and next_recheck_at(dict(r))
 if not due or due>now:return None
 with auth_sessions.transaction(conn):
  cur=auth_sessions.sql(conn,'UPDATE "SignzyGuard" SET last_recheck_at=?,recheck_count=recheck_count+1 WHERE id=? AND active=1 AND COALESCE(last_recheck_at,-1)=?',
   (now,gid,r['last_recheck_at'] if r['last_recheck_at'] is not None else -1))
  claimed=getattr(cur,'rowcount',1)==1
 if not claimed:return None
 result=PROBE(cfg)
 if result=='ok':
  with auth_sessions.transaction(conn):
   auth_sessions.sql(conn,'UPDATE "SignzyGuard" SET active=0,updated_at=?,resume_reason=? WHERE id=?',(now,'Automatic re-check: credentials accepted',gid))
  _report(r['error_code'],'resumed after re-check')
 else:
  log.warning('Signzy guard re-check: still paused (%s)',r['error_code'])
 return result

# dec3 (P0): the admin pause card names the real cause in plain words (never provider text).
REASONS={
 'authentication_failed':"Signzy refused DhaShu's API key, confirmed by the guard's own probe. A member leaving DigiLocker or the face check unfinished never causes this pause. Check the key and environment; the pause re-checks itself.",
 'credits_unavailable':'The Signzy wallet has no credit left. Top it up, then resume.',
 'payment_required':'Signzy reports a billing or entitlement problem on the account. Confirm it with Signzy, then resume.',
 'access_denied':'Signzy has not enabled this product for the configured environment. Ask Signzy to enable it, then resume.',
 'rate_limited':'Signzy asked us to slow down. This pause ends by itself after its cooldown.',
 'provider_unavailable':'Signzy was unavailable. This pause ends by itself after its cooldown.',
}

def status(conn):
 """Owner view: every pause with code, timing and re-check state. No tokens (ids are hashed)."""
 rows=auth_sessions.sql(conn,'SELECT * FROM "SignzyGuard" ORDER BY updated_at DESC').fetchall()
 out=[]
 for r in rows:
  r=dict(r);due=next_recheck_at(r)
  out.append({'environment':r['environment'],'operation':r['operation'],'error_code':r['error_code'],'active':bool(r['active']) and (r['paused_until']==0 or r['paused_until']>int(time.time())),
   'paused_at':r['updated_at'],'paused_until':r['paused_until'] or None,'resume':'automatic' if r['error_code'] in AUTO_RECHECK else 'timed' if r['error_code'] in TIMED else 'manual',
   'recheck_count':int(r.get('recheck_count') or 0),'last_recheck_at':r.get('last_recheck_at'),'next_recheck_at':due,'resume_reason':r.get('resume_reason'),
   'reason':REASONS.get(r['error_code'],action(r['error_code'])['next_action'])})
 return out

def execute(conn,cfg,client,operation,values,**kwargs):
 r=blocked(conn,cfg,operation)
 if r:
  # A race may pause between claim and send. Return explicit local evidence,
  # never pretend a provider request was sent or a provider response received.
  summary={**action(r['error_code']),'http_status':None,'outcome':'provider_paused','provider_request_sent':False}
  sink=kwargs.get('evidence_sink')
  if sink:sink({'receipt_id':uuid.uuid4().hex,'operation':operation,'environment':cfg.environment,'provider_response':None,'wrapper_summary':summary,'provider_request_sent':False})
  return summary
 result=client.execute(operation,values,**kwargs)
 return record(conn,cfg,operation,result)

def resume(conn,cfg,operation,reason):
 if not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise ValueError('Provide a short non-personal recovery reason.')
 with auth_sessions.transaction(conn):
  auth_sessions.sql(conn,'UPDATE "SignzyGuard" SET active=0,updated_at=?,resume_reason=? WHERE id=?',(int(time.time()),reason.strip(),prefix(cfg)+operation))


def public_pause(conn,cfg,operation):
 r=blocked(conn,cfg,operation)
 if not r:return {}
 issue=action(r['error_code'])
 return {'error_code':issue['error_code'],'user_message':issue['user_message'],'provider_paused':True}
