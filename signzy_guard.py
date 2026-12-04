"""Durable, credential/environment-scoped provider pauses; never retries paid work.

speed-verify add-on 5 + dec3 phone fixes (owner, 3 Dec): EVERY pause clears itself. A pause that is not
time-boxed (TIMED) re-checks itself after a back-off (5, 15, then every 60 minutes) with ONE provider request
that cannot run a check or use a credit (PROBE, see probe()), and resumes when that request is accepted. The
owner can also resume a pause from the admin (reasoned, audited). Only the error code is ever logged or sent
to Sentry; never the token, response body or member data."""
import hashlib,json,logging,time,uuid,urllib.request,urllib.error
from datetime import datetime,timedelta,timezone
import db,auth_sessions
from api_contract import ApiError
from signzy.errors import action,CREDITS_WORDS,PAUSE_MESSAGE
# credits_exhausted (3 Dec): Signzy's "No remaining API credits" (403 on every API in preproduction) and the
# older "Insufficient wallet balance". credits_unavailable is the pre-3 Dec name for the same thing (kept so
# rows written before the deploy behave identically); new answers are always classified credits_exhausted.
GLOBAL={'credits_exhausted','credits_unavailable','payment_required','authentication_failed'}
TIMED={'rate_limited':60,'provider_unavailable':300}
# Every pause that is not time-boxed re-checks itself (no manual-only pause any more).
AUTO_RECHECK=GLOBAL|{'access_denied'}
BACKOFF=(300,900,3600)
log=logging.getLogger('dhashu.signzy_guard')

def prefix(cfg):return cfg.environment+':'+hashlib.sha256(cfg.token.encode()).hexdigest()[:24]+':'
def blocked(conn,cfg,operation):
 now=int(time.time())
 for scope in ('*',operation):
  r=db.fetch_one(conn,'SignzyGuard',id=prefix(cfg)+scope)
  if r and r['active'] and (r['paused_until']==0 or r['paused_until']>now):return r
 return None

def active_pauses(conn,cfg):
 """4 Dec: every pause blocking this credential now, global ('*') first, then each API. The same rows and the
 same "still active" rule as blocked(); [{operation, error_code}], nothing else (no ids, no token)."""
 now=int(time.time());pre=prefix(cfg)
 rows=[dict(r) for r in auth_sessions.sql(conn,'SELECT operation,error_code,paused_until,active,id FROM "SignzyGuard" WHERE id LIKE ? AND active=1',(pre+'%',)).fetchall()]
 live=[r for r in rows if r['id'].startswith(pre) and (r['paused_until']==0 or r['paused_until']>now)]
 live.sort(key=lambda r:(r['operation']!='*',r['operation']))
 return [{'operation':r['operation'],'error_code':r['error_code']} for r in live]

# 4 Dec: a credits pause is named plainly for the owner wherever it shows (provider status, the stuck list).
CREDITS_CODES={'credits_exhausted','credits_unavailable'}
CREDITS_LABEL='Waiting for Signzy credits'
WAITING_LABEL='Waiting for Signzy'
def is_credits(code):return code in CREDITS_CODES
def waiting_label(code):return CREDITS_LABEL if is_credits(code) else WAITING_LABEL

# The Signzy operations each identity step needs. A pause on any of them (or the global '*') holds the step.
STEP_OPERATIONS={'digilocker':('digilocker_create_url','digilocker_eaadhaar'),'liveness':('liveness_secure_create','liveness_secure_data')}

def pause_for(conn,operations,environment=None,now=None):
 """4 Dec: the active pause that blocks any of these operations, or None: {operation, error_code}. Matched by
 environment (None = any), not by credential, because the admin service may run without the Signzy key (the same
 rule as resume_scope). The global '*' pause first. Same table and "still active" rule as blocked()."""
 now=int(now or time.time())
 try:rows=[dict(r) for r in auth_sessions.sql(conn,'SELECT environment,operation,error_code,paused_until FROM "SignzyGuard" WHERE active=1').fetchall()]
 except Exception:return None   # noqa: BLE001 - no guard table in this database: nothing is paused
 for r in sorted(rows,key=lambda r:r['operation']!='*'):
  if environment and r['environment']!=environment:continue
  if r['operation'] in ('*',*operations) and (r['paused_until']==0 or r['paused_until']>now):
   return {'operation':r['operation'],'error_code':r['error_code']}
 return None

def configured_environment():
 """SIGNZY_ENV of this service (preproduction / production), or None when it is not set or not valid."""
 try:
  from signzy.client import Config
  return Config.from_env().environment
 except Exception:return None   # noqa: BLE001 - not configured here: match any environment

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
 if kind in ('authentication_failed','access_denied','payment_required','provider_error') and CREDITS_WORDS.search(str(summary.get('provider_message') or '')):
  # dec3 phone fixes: a credits answer is never treated as a key or entitlement problem.
  kind='credits_exhausted';summary={**summary,**action(kind)}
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

# dec3 phone fixes (owner, 3 Dec): the probe is a POST of an EMPTY JSON body ({}) to the DigiLocker create-URL
# endpoint, the same authenticated route a real check uses. Why it cannot use a credit: Signzy validates the
# request body before it creates a DigiLocker session, and {} has none of the required fields (callbackUrl,
# docType, purpose...), so no session, link or check is created and nothing billable happens; the answer is a
# validation error. The old probe (a GET on the API base) could never see "No remaining API credits", because
# that answer only comes from a real API route. Results:
#   credits wording (any status)       -> 'credits'      (the pause stays)
#   401, or 403 with key/auth wording  -> 'auth'         (the pause stays)
#   any other 4xx (validation error)   -> 'ok'           (key accepted, credits available: the pause ends)
#   2xx                                 -> 'ok'
#   5xx or no answer                    -> 'unreachable'  (the pause stays)
PROBE_OPERATION='digilocker_create_url'
PROBE_BODY=b'{}'
AUTH_WORDS=('no api key','authentication credentials','invalid api key','unauthori','invalid token','api key')

def probe(cfg):
 """One request that runs no check and uses no credit. Returns 'ok', 'auth', 'credits' or 'unreachable'.
 Tests replace PROBE; test_signzy_recheck.ProbeTests checks what is sent."""
 from signzy.client import BASES,OPERATIONS
 url=BASES[cfg.environment]+OPERATIONS[PROBE_OPERATION].PATH
 req=urllib.request.Request(url,data=PROBE_BODY,method='POST',headers={'Authorization':cfg.token,'x-client-unique-id':getattr(cfg,'client_id','') or '',
  'Content-Type':'application/json','Accept':'application/json','User-Agent':'DhaShu-Signzy-probe/1'})
 try:
  with urllib.request.urlopen(req,timeout=10) as r:
   status=getattr(r,'status',200);raw=r.read(64_000) if hasattr(r,'read') else b''
 except urllib.error.HTTPError as e:
  status=e.code
  try:raw=e.read(64_000) or b''
  except Exception:raw=b''
 except Exception:return 'unreachable'
 try:text=json.dumps(json.loads(raw or b'{}')).casefold()
 except (ValueError,TypeError):text=(raw or b'').decode('utf-8','replace').casefold()
 if not isinstance(raw,(bytes,bytearray)):text=''
 if CREDITS_WORDS.search(text):return 'credits'
 if status==401 or (status==403 and any(w in text for w in AUTH_WORDS)):return 'auth'
 if isinstance(status,int) and status>=500:return 'unreachable'
 return 'ok'
PROBE=probe

def next_recheck_at(row):
 if row['error_code'] not in AUTO_RECHECK or not row['active']:return None
 count=int(row.get('recheck_count') or 0)
 return int(row.get('last_recheck_at') or row['updated_at'])+BACKOFF[min(count,len(BACKOFF)-1)]

def recheck_due(conn,cfg,now=None):
 """Run at most one probe for this credential when any of its pauses is due a re-check (every non-timed
 pause: the global '*' one and per-API ones). Each due row is claimed atomically, so concurrent
 workers/requests never probe twice. Only 'ok' ends a pause: 'credits', 'auth' and 'unreachable' keep it."""
 if not cfg.token:return None
 now=int(now or time.time());pre=prefix(cfg)
 rows=[dict(r) for r in auth_sessions.sql(conn,'SELECT * FROM "SignzyGuard" WHERE id LIKE ? AND active=1',(pre+'%',)).fetchall()]
 due=[r for r in rows if r['id'].startswith(pre) and (next_recheck_at(r) or now+1)<=now]
 claimed=[]
 for r in due:
  with auth_sessions.transaction(conn):
   cur=auth_sessions.sql(conn,'UPDATE "SignzyGuard" SET last_recheck_at=?,recheck_count=recheck_count+1 WHERE id=? AND active=1 AND COALESCE(last_recheck_at,-1)=?',
    (now,r['id'],r['last_recheck_at'] if r['last_recheck_at'] is not None else -1))
   if getattr(cur,'rowcount',1)==1:claimed.append(r)
 if not claimed:return None
 result=PROBE(cfg)
 count_call(conn,cfg,'probe',now)
 for r in claimed:
  if result=='ok':
   with auth_sessions.transaction(conn):
    auth_sessions.sql(conn,'UPDATE "SignzyGuard" SET active=0,updated_at=?,resume_reason=? WHERE id=? AND active=1',
     (now,'Automatic re-check: Signzy accepted the request (key valid, credits available)',r['id']))
   _report(r['error_code'],'resumed after re-check')
  else:
   log.warning('Signzy guard re-check: still paused (%s, probe %s)',r['error_code'],result)
 return result

# dec3 (P0): the admin pause card names the real cause in plain words (never provider text).
REASONS={
 'credits_exhausted':"Signzy credits are used up. Ask Signzy to add credits; checks resume automatically.",
 'credits_unavailable':"Signzy credits are used up. Ask Signzy to add credits; checks resume automatically.",
 'authentication_failed':"Signzy refused DhaShu's API key, confirmed by the guard's own probe. A member leaving DigiLocker or the face check unfinished never causes this pause. Check the key and environment; the pause re-checks itself.",
 'payment_required':'Signzy reports a billing or entitlement problem on the account. Confirm it with Signzy; the pause re-checks itself and resumes automatically.',
 'access_denied':'Signzy refused this API for the configured environment (not a credits answer). Ask Signzy to enable it; the pause re-checks itself and resumes automatically.',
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
   'scope':'all' if r['operation']=='*' else 'api',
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
 if result.get('outcome')!='not_sent_provider_circuit_open':count_call(conn,cfg,operation)
 return record(conn,cfg,operation,result)

def resume(conn,cfg,operation,reason):
 """End one pause for this credential (scope '*' or an operation). Returns True when an active pause ended."""
 if not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise ValueError('Provide a short non-personal recovery reason.')
 with auth_sessions.transaction(conn):
  cur=auth_sessions.sql(conn,'UPDATE "SignzyGuard" SET active=0,updated_at=?,resume_reason=? WHERE id=? AND active=1',(int(time.time()),reason.strip(),prefix(cfg)+operation))
 changed=getattr(cur,'rowcount',1)==1
 if changed:_report(operation if operation=='*' else 'operation','resumed by the owner')
 return changed


def resume_scope(conn,environment,operation,reason):
 """The admin's "Resume now": end the active pause for this environment and scope ('*' or one operation).
 Uses resume() for the configured credential when this service has it; otherwise ends the matching active
 rows by environment and scope (the admin service may run without the Signzy key). Returns rows ended."""
 if not isinstance(reason,str) or not 1<=len(reason.strip())<=200:raise ValueError('Provide a short non-personal recovery reason.')
 try:
  from signzy.client import Config
  cfg=Config.from_env();cfg.validate()
 except ValueError:
  cfg=None
 if cfg and cfg.environment==environment and resume(conn,cfg,operation,reason):return 1
 with auth_sessions.transaction(conn):
  cur=auth_sessions.sql(conn,'UPDATE "SignzyGuard" SET active=0,updated_at=?,resume_reason=? WHERE environment=? AND operation=? AND active=1',
   (int(time.time()),reason.strip(),environment,operation))
 n=max(0,getattr(cur,'rowcount',0) or 0)
 if n:_report(operation if operation=='*' else 'operation','resumed by the owner')
 return n


def public_pause(conn,cfg,operation):
 """What a member sees while a pause blocks this operation: one calm line (every pause ends by itself)."""
 r=blocked(conn,cfg,operation)
 if not r:return {}
 return {'error_code':r['error_code'],'user_message':PAUSE_MESSAGE,'provider_paused':True,'resumes_automatically':True}


# dec3 phone fixes (owner, 3 Dec, A2): "Signzy calls today" for the admin, by operation. No table records every
# provider call (BgvAttempt only covers background checks; DigiLocker, liveness and face-match rows keep only the
# latest attempt), so every request that really left for Signzy is counted here, at the one place all calls pass
# (execute) plus the probe. Stored in the existing AppSetting key/value table (no migration): one row per
# IST day, environment and operation, value = count. Counting never blocks or fails a provider call.
CALL_KEY='signzy_calls:'
CALL_KINDS={'probe':'probe (no credit)','individual_result':'result lookup','fir_result':'result lookup','liveness_secure_data':'result lookup',
            'digilocker_eaadhaar':'document fetch','digilocker_details':'document fetch'}

def _ist_day(now=None):
 return (datetime.fromtimestamp(int(now or time.time()),timezone.utc)+timedelta(hours=5,minutes=30)).date().isoformat()

def count_call(conn,cfg,operation,now=None):
 try:
  key=CALL_KEY+_ist_day(now)+':'+cfg.environment+':'+operation
  with auth_sessions.transaction(conn):
   auth_sessions.sql(conn,'INSERT INTO "AppSetting" (key,value,updated_at,updated_by) VALUES (?,?,?,?) ON CONFLICT (key) DO UPDATE SET '
    'value=CAST(CAST("AppSetting".value AS INTEGER)+1 AS TEXT),updated_at=excluded.updated_at',(key,'1',int(now or time.time()),'signzy_guard'))
 except Exception as error:   # noqa: BLE001 - a counter must never break a provider call
  log.warning('Signzy call count skipped: %s',type(error).__name__)

def calls_today(conn,now=None):
 """[{environment, operation, kind, count}] for today (IST), largest first, and the total."""
 day=_ist_day(now);pre=CALL_KEY+day+':'
 try:rows=auth_sessions.sql(conn,'SELECT key,value FROM "AppSetting" WHERE key LIKE ?',(pre+'%',)).fetchall()
 except Exception:rows=[]   # noqa: BLE001 - no counter table in this database: nothing counted
 out=[]
 for r in rows:
  r=dict(r)
  if not r['key'].startswith(pre):continue
  env,_,op=r['key'][len(pre):].partition(':')
  try:n=int(r['value'])
  except (TypeError,ValueError):continue
  out.append({'environment':env,'operation':op,'kind':CALL_KINDS.get(op,'check (may use a credit)'),'count':n})
 out.sort(key=lambda x:(-x['count'],x['operation']))
 return {'day':day,'rows':out,'total':sum(x['count'] for x in out)}
