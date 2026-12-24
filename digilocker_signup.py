import signzy_guard
"""Account-bound DigiLocker consent and minimal encrypted identity projection.

Human confirmation requests retrieval; only the provider supplies identity data.
Provider IO is outside transactions. Claimed calls are never automatically replayed.
"""
import launch_controls
import os
import secrets
import uuid
from datetime import datetime, timezone, timedelta
import auth_sessions
import db
import bgv_policy
from api_contract import ApiError
from bgv_app import Protection
from signzy.client import Client, Config
from signzy.digilocker_create_url import session as provider_session, https_url
from signzy.digilocker_eaadhaar import identity_fields

VERSION = 'digilocker-identity-photo-v2'
BUNDLE_VERSION = 'digilocker-screening-v3'
# The additional consent covers updating Basics. Existing v3 sessions retain their scope.
BASICS_VERSION = 'digilocker-screening-v4'
SCREENING_VERSIONS = {BUNDLE_VERSION, BASICS_VERSION}
PHOTO_VERSIONS = {VERSION, *SCREENING_VERSIONS}
# The screening consent names employment only while employment screening is switched on
# (bgv_policy.employment_check_enabled, DHASHU_EMPLOYMENT_CHECK_ENABLED). The version id is unchanged: the
# exact text a member agreed to is stored with every queued check (bgv_bundle snapshot 'consent.text').
BUNDLE_CONSENT_EMPLOYMENT = 'I consent to sharing Aadhaar name, date of birth, document address, photo and available mobile number from DigiLocker through Signzy. DhaShu may use these details for criminal court, FIR and current-employer screening and a future selfie-to-document face comparison, and securely store the results.'
BUNDLE_CONSENT_SCREENING = 'I consent to sharing Aadhaar name, date of birth, document address, photo and available mobile number from DigiLocker through Signzy. DhaShu may use these details for criminal court and FIR screening and a future selfie-to-document face comparison, and securely store the results.'


def bundle_consent():
    import bgv_policy
    return BUNDLE_CONSENT_EMPLOYMENT if bgv_policy.employment_check_enabled() else BUNDLE_CONSENT_SCREENING


CONSENT ='I consent to sharing my DigiLocker name, date of birth, document address and document photo with DhaShu through Signzy for identity checks and a future selfie-to-document face comparison.'

def now():
    return datetime.now(timezone.utc)

def cooldown_minutes():
    try:
        minutes=int(os.getenv('DHASHU_DIGILOCKER_COOLDOWN_MINUTES','30'))
        if not 1 <= minutes <= 1440: raise ValueError()
        return minutes
    except ValueError:
        raise ApiError('configuration_error','DigiLocker cooldown configuration needs attention.',503) from None

def cooling(row):
    return bool(row.get('cooldown_until') and now()<datetime.fromisoformat(row['cooldown_until']))

def configuration(uid):
    try:
        if not launch_controls.bgv_enabled() or os.getenv('DHASHU_DIGILOCKER_ENABLED') != '1':
            raise ValueError()
        cfg = Config.from_env(); cfg.validate()
        # No partial production rollout: check the hosted camera and agreement switches, too.
        if cfg.environment == 'production':
            from signzy.runtime import full_flow_ready
            if not full_flow_ready():
                raise ValueError()
        https_url(os.environ['SIGNZY_DIGILOCKER_CALLBACK_BASE'])
        Protection()
        return cfg
    except (ValueError, KeyError):
        raise ApiError('digilocker_unavailable', 'DigiLocker is not enabled for this account yet.', 503) from None

def rows(conn, uid):
    return sorted(db.fetch_all(conn, 'DigiLockerSession', user_id=uid), key=lambda r:r['created_at'], reverse=True)

def owned(conn, uid, sid):
    row = db.fetch_one(conn, 'DigiLockerSession', id=sid, user_id=uid)
    if not row:
        raise ApiError('not_found', 'DigiLocker session not found.', 404)
    return row

def update(conn, sid, **values):
    values['updated_at'] = now().isoformat()
    auth_sessions.sql(conn, 'UPDATE "DigiLockerSession" SET ' + ','.join('"'+k+'"=?' for k in values) + ' WHERE id=?', (*values.values(), sid))

# speed-verify Part B: a temporary provider failure ("Transaction failed at UIDAI", provider
# down, a consent cancelled at DigiLocker) is no longer a dead end: once the cooldown has
# passed the member may start a new link (the daily link limit and provider pause still apply).
RETRY_AFTER_COOLDOWN = {'uidai_unavailable', 'provider_unavailable', 'provider_error', 'invalid_input'}

# digilocker-stuck (2 Dec): Signzy REFUSED the call because of something on our side (key,
# wallet, entitlement, rate). The provider answered with an HTTP status, so nothing ran and
# nothing was charged. While the Signzy pause for digilocker_create_url is active the member
# keeps today's message; once the pause is resolved (and the cooldown has passed) the member
# may start a new link. The daily link limit, payment and consent version still apply in
# create(). outcome_unknown / creating / retrieving are never made restartable here.
OPERATOR_REFUSALS = {'authentication_failed', 'credits_exhausted', 'credits_unavailable', 'payment_required', 'access_denied', 'rate_limited'}
SERVICE_RESTORED_MESSAGE = 'The service is available again. You can start a new DigiLocker link.'

def issue_code(row):
    """The catalogue error code stored for an 'unavailable' session (never provider text)."""
    if row['state'] != 'unavailable' or not row.get('protected_result'):
        return None
    issue = Protection().open(row['protected_result']).get('provider_issue', {}) or {}
    return issue.get('error_code')

def operator_refusal_cleared(conn, cfg, row):
    """True only for an 'unavailable' operator-side refusal whose Signzy pause is no longer active."""
    if conn is None or cfg is None or issue_code(row) not in OPERATOR_REFUSALS:
        return False
    # The new link starts with digilocker_create_url; a per-API pause on the retrieval
    # (access_denied / rate_limited on digilocker_eaadhaar) would only fail later, so both must be clear.
    return not any(signzy_guard.blocked(conn, cfg, op) for op in ('digilocker_create_url', 'digilocker_eaadhaar'))

# Fix 8 (first-time DigiLocker users): a member who has no DigiLocker account leaves to create one, often for
# several minutes, and comes back before sharing. Asking Signzy then answers "not finished" (202 or
# session_incomplete). That used to end the link ('not_confirmed'): the member lost their place and a daily try.
# Now, while the link is still valid, the session goes back to 'awaiting_consent' (same link, same step) and
# remembers the wait; the app shows "Finish setting up DigiLocker, then tap Continue". Provider calls stay
# bounded: at most SETUP_CHECKS checks per link, at least SETUP_GAP_SECONDS apart (a quicker repeat is answered
# here, without calling Signzy). Past that, the old rule applies (the link ends; Try again makes a fresh one).
SETUP_CHECKS = 8
SETUP_GAP_SECONDS = 20
SETUP_MESSAGE = 'Finish setting up DigiLocker and sharing your Aadhaar there, then tap Continue.'

def setup_wait(row):
    """{'checks', 'at'} when this link is waiting for the member to finish DigiLocker setup, else None."""
    if row.get('state') != 'awaiting_consent' or row.get('attempts') or not row.get('protected_result'):
        return None
    try:
        wait = Protection().open(row['protected_result']).get('setup_wait')
    except Exception:   # noqa: BLE001 - an unreadable note is treated as no wait
        return None
    return wait if isinstance(wait, dict) else None

def abandoned_link(row):
    """dec3 (P0): a consent link that was opened but never finished (no retrieval was attempted)."""
    return row['state'] in ('awaiting_consent', 'pending') and not row.get('attempts')

def retry_after_cooldown(row, conn=None, cfg=None):
    if row['state'] == 'reset':
        return True          # payments-verify B6: the owner reset a stuck step
    if cooling(row):
        return False
    if row['state'] == 'not_confirmed':
        return True
    if row['state'] == 'unavailable' and row.get('protected_result'):
        if issue_code(row) in RETRY_AFTER_COOLDOWN:
            return True
        return operator_refusal_cleared(conn, cfg, row)
    return False

def _paid(conn, uid):
    import verification_payment
    try:
        return bool(verification_payment.view(conn, uid).get('can_begin'))
    except ApiError:
        return False

# payments-verify B4 (owner decision): 5 DigiLocker links per member per rolling 24 hours.
# This is OUR limit (here, per member). Signzy's own limits are per account/API key and are
# set by Signzy; they are documented in dev-reports/payments-verify/report.md.
DAILY_LINK_LIMIT = 5

def links_today(previous):
    return sum(datetime.fromisoformat(r['created_at']) > now()-timedelta(days=1) for r in previous)

def view(conn, uid):
    try:
        cfg = configuration(uid)
    except ApiError:
        return {'enabled': False}
    result = {'enabled':True, 'environment':cfg.environment, 'consent_version':BASICS_VERSION, 'consent_text':bundle_consent() + ' I agree that my Aadhaar gender, when supported, will update Gender in Stats.',
              'cooldown_minutes':cooldown_minutes(),
              'session':None, 'overall_approval':False}
    # dec3 (P0): an authentication pause re-checks itself from here too (atomic claim, one probe
    # per back-off step), so a wrong pause clears even when the worker is not running.
    try:
        signzy_guard.recheck_due(conn, cfg)
    except Exception as error:
        import logging
        logging.getLogger('dhashu.digilocker').warning('Signzy re-check skipped: %s', type(error).__name__)
    result['provider_issue']=signzy_guard.public_pause(conn,cfg,'digilocker_create_url')
    latest = [r for r in rows(conn, uid) if r['environment'] == cfg.environment]
    result['daily_link_limit']=DAILY_LINK_LIMIT
    result['attempts_left']=max(0,DAILY_LINK_LIMIT-links_today(latest))
    if latest:
        row = latest[0]
        state = row['state']
        if state in ('awaiting_consent', 'pending') and now() >= datetime.fromisoformat(row['expires_at']):
            state = 'expired'
        item = {k:row[k] for k in ('id','expires_at','updated_at')}
        item['consent_changed'] = row['consent_version'] != BASICS_VERSION
        item['state'] = state
        from verification_progress import stalled
        item['recovery_required']=stalled(row) or state=='outcome_unknown'
        if state=='awaiting_consent' and row['attempts']==0:
            item['consent_url'] = Protection().open(row['protected_session'])['url']
        if state == 'complete':
            saved=Protection().open(row['protected_result'])
            item['identity'] = {k:v for k,v in saved.items() if not k.startswith('_')}
            item['field_verifications']={key:{'status':'received','received_at':saved.get('_received_at'),'verified_at':None} for key in ('name','dob','document_address')}
        item['reference_photo_available']=bool(row.get('protected_photo'))
        photo=Protection().open(row['protected_photo']) if row.get('protected_photo') else {}
        item['portrait_image_available']=bool(photo.get('image_base64'))
        item['portrait_download_state']=photo.get('download_state','not_started')
        item['cooldown_until']=row.get('cooldown_until')
        item['cooling_down']=cooling(row)
        # dec3 (P0): one rule for every restart reason (cancelled, abandoned, expired, refused then
        # resolved, owner reset): offered only when a new link could really start, i.e. tries left
        # today, payment in place and no Signzy pause on the link call. create() enforces the same.
        can=retry_after_cooldown(row, conn, cfg) or abandoned_link(row)
        if can and not (result['attempts_left']>0 and _paid(conn,uid) and not signzy_guard.blocked(conn,cfg,'digilocker_create_url')):
            can=False
        item['can_restart']=can
        # dec3 (P0): the member came back without finishing DigiLocker (left, cancelled, expired).
        # The app offers "Try again" (a fresh link) instead of a step stuck "in progress".
        waiting=setup_wait(row) if state=='awaiting_consent' else None
        item['setup_pending']=bool(waiting)   # Fix 8: back from DigiLocker before finishing: same link, same step
        item['unfinished']=state in ('not_confirmed','expired') or (state=='awaiting_consent' and abandoned_link(row) and not waiting)
        # digilocker-stuck: an operator-side refusal whose pause is resolved is offered again only
        # when a new link could really start (tries left today and the payment still in place).
        restored=item['can_restart'] and issue_code(row) in OPERATOR_REFUSALS
        if restored and not (result['attempts_left']>0 and _paid(conn,uid)):
            item['can_restart']=restored=False
        item['service_restored']=restored
        item['can_request_photo']=state=='complete' and not cooling(row) and (row['consent_version'] not in SCREENING_VERSIONS or not row.get('protected_photo'))
        if restored:
            item['message']=SERVICE_RESTORED_MESSAGE   # never the old pause message once it is resolved
        elif waiting:
            item['message']=SETUP_MESSAGE
        elif state!='complete' and row.get('protected_result'):
            opened=Protection().open(row['protected_result']);issue=opened.get('provider_issue',{})
            if state=='needs_review' and opened.get('adult') is False:
                from verified_identity import UNDERAGE_MESSAGE
                item.update(error_code='underage',can_restart=False,message=UNDERAGE_MESSAGE)
            if opened.get('duplicate_identity'):
                import identity_guard
                item.update(message=identity_guard.MESSAGE,error_code='duplicate_identity')
            if issue: item.update(message=issue.get('user_message'),error_code=issue.get('error_code'))
        result['session'] = item
    result.update(member_view(result))
    return result

# dec3 phone fixes (owner, 3 Dec, A4): ONE member-facing state the app can rely on, so an ordinary failure
# (cancelled, abandoned, expired, refused then cleared, owner reset) is never shown as "the service is not
# available" or "waiting for our team", and a real global pause is never shown as the member's fault.
#   member_state: 'start' | 'action' (open DigiLocker) | 'working' | 'retry' | 'paused' | 'team' | 'done'
#   user_message: the one line to show; can_restart: Try again creates a FRESH Signzy session (new request id);
#   provider_paused: True only while a real Signzy pause blocks DigiLocker (it ends by itself);
#   retry_after: ISO time when Try again opens (cooldown), else None.
RETRY_MESSAGE = "DigiLocker wasn't finished. Try again."
TEAM_STATES = {'outcome_unknown', 'needs_review'}

def member_view(result):
    from signzy.errors import PAUSE_MESSAGE
    s = result.get('session') or {}
    paused = bool((result.get('provider_issue') or {}).get('provider_paused'))
    state = s.get('state')
    can = bool(s.get('can_restart'))
    retry_after = s.get('cooldown_until') if s.get('cooling_down') else None
    if state == 'complete':
        kind, message = 'done', 'DigiLocker details received.'
    elif paused and state not in TEAM_STATES:
        kind, message, can = 'paused', PAUSE_MESSAGE, False
    elif state in ('creating', 'retrieving'):
        kind, message = 'working', 'Working on it…'
    elif state in TEAM_STATES:
        kind, message = 'team', s.get('message') or 'We are checking this step. You do not need to do anything.'
    elif state == 'awaiting_consent' and s.get('consent_url'):
        kind, message = 'action', SETUP_MESSAGE if s.get('setup_pending') else 'Open DigiLocker to share your documents.'
    elif state is None:
        kind, message, can = 'start', 'Share your Aadhaar through DigiLocker.', True
    else:
        # not_confirmed / expired / reset / unavailable / an abandoned link: member-scoped, never a pause.
        kind = 'retry'
        if s.get('service_restored'):
            message = SERVICE_RESTORED_MESSAGE
        elif s.get('error_code') and s.get('error_code') not in OPERATOR_REFUSALS and s.get('message'):
            message = s['message']
        else:
            message = RETRY_MESSAGE
        if not can and retry_after:
            message += ' You can start again in a few minutes.'
        elif not can and result.get('attempts_left') == 0:
            message = "You have used today's DigiLocker tries. Please try again tomorrow."
    return {'member_state': kind, 'user_message': message, 'can_restart': can and kind in ('retry', 'action', 'start'),
            'provider_paused': paused, 'retry_after': retry_after}

def create(conn, uid, body):
    launch_controls.refuse_when_skipped()
    import self_signup   # Fix 1: DigiLocker opens only after Vision, Stats and Chemistry are saved
    self_signup.require_profile_complete(conn,uid)
    import verification_payment
    verification_payment.require_paid(conn,uid)
    cfg = configuration(uid)
    if os.getenv('DHASHU_BGV_POLICY_ENABLED')=='1':
        import signup_markets
        signup_markets.ensure(conn,uid)
    case_check_id=bgv_policy.check_for(conn,uid,'identity_details',cfg.environment)
    try:
        sid = str(uuid.UUID(body['request_id']))
        if body['consent'] is not True or body['consent_version'] not in PHOTO_VERSIONS:
            raise ValueError()
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ApiError('validation_error', 'Confirm identity consent before creating a link.') from None
    protection = Protection()
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)  # perf-rowlock (was a table-wide LOCK TABLE)
        existing = db.fetch_one(conn, 'DigiLockerSession', id=sid)
        if existing:
            if owned(conn, uid, sid)['environment'] != cfg.environment:
                raise ApiError('environment_mismatch', 'Please start a new DigiLocker session.', 409)
            # dec3 phone fixes (A4): "Try again" must never reuse an ended session (not finished, expired,
            # refused, owner reset): a fresh id, so a fresh Signzy session. A live or finished one stays
            # idempotent (a lost response retried returns the same session).
            ended = existing['state'] in ('not_confirmed', 'reset', 'unavailable') or (
                existing['state'] in ('awaiting_consent', 'pending') and now() >= datetime.fromisoformat(existing['expires_at']))
            if not ended:
                return
            sid = str(uuid.uuid4())
        # Request Aadhaar with photo only. Employment screening (only while it is switched on) can use
        # available PAN records. Accept in-flight v3 forms without expanding their consent to gender.
        if body['consent_version'] not in SCREENING_VERSIONS:
            raise ApiError('agreement_changed', 'The DigiLocker consent has been updated. Review it and agree again to continue.', 409)
        previous = [r for r in rows(conn, uid) if r['environment'] == cfg.environment]
        if any(cooling(r) for r in previous):
            raise ApiError('cooldown_active','Wait until your DigiLocker cooldown ends before starting a new session.',429)
        if links_today(previous) >= DAILY_LINK_LIMIT:
            raise ApiError('rate_limited', 'Daily consent-link limit reached. Please try again tomorrow.', 429)
        if previous:
            last = previous[0]
            old_completed=last['state']=='complete' and (last['consent_version'] not in SCREENING_VERSIONS or not last.get('protected_photo'))
            may_retry=retry_after_cooldown(last, conn, cfg)
            # dec3 (P0): a link the member opened and left (still awaiting consent, nothing retrieved)
            # never blocks a fresh start: the old link is closed as not finished and a new one is made.
            abandoned=abandoned_link(last)
            if not old_completed and not may_retry and not abandoned and (last['state'] in ('creating','retrieving','outcome_unknown','complete') or now() < datetime.fromisoformat(last['expires_at'])):
                raise ApiError('session_exists', 'Resume your existing DigiLocker session or contact support.', 409)
            if abandoned:
                update(conn, last['id'], state='not_confirmed', cooldown_until=None)
        signzy_guard.require_available(conn,cfg,'digilocker_create_url')
        stamp = now()
        # dec3: "latest session" is ordered by created_at; on a coarse clock a Try again within the same tick
        # tied with the old row and the old one could be shown. A new session is always strictly newer.
        if previous and stamp <= datetime.fromisoformat(previous[0]['created_at']):
            stamp = datetime.fromisoformat(previous[0]['created_at']) + timedelta(microseconds=1)
        auth_sessions.sql(conn, 'INSERT INTO "DigiLockerSession" (id,user_id,environment,state,protected_session,protected_result,consent_version,created_at,updated_at,expires_at,attempts,case_check_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
            (sid,uid,cfg.environment,'creating',None,None,body['consent_version'],stamp.isoformat(),stamp.isoformat(),(stamp+timedelta(minutes=30)).isoformat(),0,case_check_id))
        if async_enabled():
            # perf-worker: the provider call runs in bgv_worker.py; the app shows
            # 'creating' and refreshes until the link is ready. Idempotent per session.
            import provider_jobs
            provider_jobs.enqueue(conn, 'digilocker_create', uid, sid, 'digilocker_create:'+sid)
    if async_enabled():
        return
    request_link(conn, cfg, sid, body['consent_version'], timeout=20)


def async_enabled():
    """perf-worker: DHASHU_ASYNC_DIGILOCKER=1 moves the consent-link provider call to
    the worker (default 0 = unchanged: the call happens inside the request)."""
    return os.getenv('DHASHU_ASYNC_DIGILOCKER', '0') == '1'


RETURN_PATH = '/public/digilocker/return'

def return_url():
    """dec3 (P0): where Signzy sends the member after Allow or Cancel (successRedirectUrl /
    failureRedirectUrl). It was hard-coded to https://dhashu.com/ (the website). Now:
      SIGNZY_DIGILOCKER_RETURN_URL (optional, https): a page that opens the DhaShu app on the verification
        step, normally Dream-Sim's own https://<api host>/public/digilocker/return (opens
        dhashu://verify/digilocker, with the "Open DhaShu app" web fallback when the app is not installed);
      unset: the same kind of page under the callback base (GET /public/signzy/digilocker/callback/<nonce>).
    Both are validated as real https URLs before use."""
    from signzy.digilocker_create_url import https_url
    custom = os.getenv('SIGNZY_DIGILOCKER_RETURN_URL', '').strip()
    if custom:
        return https_url(custom)
    return https_url(os.environ['SIGNZY_DIGILOCKER_CALLBACK_BASE'].rstrip('/')+'/'+secrets.token_hex(16))

def logo_url():
    """Our dark-on-white logo on the same host as the return page (readable on Signzy's pages).
    SIGNZY_DIGILOCKER_LOGO_URL (optional, https) overrides it."""
    from signzy.digilocker_create_url import https_url, logo_on_host
    custom = os.getenv('SIGNZY_DIGILOCKER_LOGO_URL', '').strip()
    if custom:
        return https_url(custom)
    return logo_on_host(os.environ['SIGNZY_DIGILOCKER_CALLBACK_BASE'])

def request_link(conn, cfg, sid, consent_version, timeout):
    """The DigiLocker consent-link provider call for session sid (state 'creating')."""
    protection = Protection()
    evidence = []; summary={}
    try:
        from signzy.digilocker_create_url import https_url
        callback = https_url(os.environ['SIGNZY_DIGILOCKER_CALLBACK_BASE'].rstrip('/')+'/'+secrets.token_hex(16))
        back = return_url() if os.getenv('SIGNZY_DIGILOCKER_RETURN_URL', '').strip() else callback   # one page when unset
        summary = signzy_guard.execute(conn, cfg, Client(cfg, timeout=timeout), 'digilocker_create_url', {
            'callbackUrl':callback, 'returnUrl':back, 'logoUrl':logo_url(),
            'internalId':'dhashu_'+secrets.token_hex(16), 'serviceName':'DhaShu','includePhoto':True}, consent_confirmed=True, evidence_sink=evidence.append)
        response = evidence[0].get('provider_response') or {}
        if summary.get('http_status') == 200 and not summary.get('error_code'):
            request_id, url = provider_session(response.get('json'))
            linked = {'requestId':request_id, 'url':url}
            protected = protection.seal(linked)
            state = 'awaiting_consent'
        else:
            protected = None
            state = 'outcome_unknown' if summary.get('http_status') is None else 'unavailable'
    except Exception as exc:
        import provider_failure   # bgv-results: never silent
        provider_failure.step_failed('digilocker', 'digilocker_create_url', exc, sid)
        state, protected = 'outcome_unknown', None
    with auth_sessions.transaction(conn):
        update(conn, sid, state=state, protected_session=protected, protected_result=protection.seal({'provider_issue':summary,**provider_detail(evidence)}) if summary.get('error_code') else None)

def provider_detail(evidence):
    """dec3 (A3): the provider's own error line for the owner's card, redacted (signzy.errors.provider_message:
    no digit runs, e-mails or links; <=160 chars). Sealed with the session; never shown to the member."""
    try:
        from signzy.errors import provider_message
        line = provider_message(((evidence or [{}])[0].get('provider_response') or {}).get('json'))
    except Exception:   # noqa: BLE001
        line = None
    return {'provider_detail': {'message': line}} if line else {}

def aadhaar_gender(body):
    # Read only the holder's own fields. Never infer gender from names, relatives or photos.
    result = body.get('result') if isinstance(body, dict) else None
    if not isinstance(result, dict):
        return None
    values = [result[k] for k in ('gender', 'sex') if k in result and result[k] not in (None, '')]
    codes = {'m':'male', 'male':'male', 'f':'female', 'female':'female'}
    normalized = {codes.get(str(value).strip().lower()) for value in values}
    return normalized.pop() if len(normalized) == 1 else None


def projection(body, today=None):
    fields = identity_fields(body)
    if set(fields) != {'name','dob','address'}:
        raise ValueError('Missing identity fields')
    born = datetime.strptime(fields['dob'], '%d/%m/%Y').date()
    today = today or (now()+timedelta(hours=5,minutes=30)).date()
    age = today.year-born.year-((today.month,today.day)<(born.month,born.day))
    if born > today or age > 120:
        raise ValueError('Invalid birth date')
    return {'name':fields['name'], 'dob':born.isoformat(), 'age':age, 'age_as_of':today.isoformat(),
            'document_address':fields['address'], 'source':'digilocker_eaadhaar',
            'adult':age >= 18, 'current_address_verified':False}

def complete(conn, uid, sid, body):
    launch_controls.refuse_when_skipped()
    cfg = configuration(uid)
    if body.get('consent_completed') is not True:
        raise ApiError('validation_error', 'Complete OTP and document consent in DigiLocker first.')
    with auth_sessions.transaction(conn):
        row = owned(conn, uid, sid)
        if row['environment'] != cfg.environment:
            raise ApiError('environment_mismatch', 'Start a session in the current environment.', 409)
        if row['state'] == 'complete':
            import verified_identity
            verified_identity.apply(conn,uid,sid,Protection().open(row['protected_result']),cfg.environment)
            return
        if cooling(row):
            raise ApiError('cooldown_active','This confirmation was already submitted. Wait for the cooldown or contact support.',429)
        if row['state'] != 'awaiting_consent' or row['attempts']!=0:
            raise ApiError('session_busy', 'Refresh status. This request cannot be repeated automatically.', 409)
        if now() >= datetime.fromisoformat(row['expires_at']):
            raise ApiError('expired', 'This consent session has expired. Create a new link.', 409)
        waiting = setup_wait(row)
        if waiting:
            try:
                recent = (now() - datetime.fromisoformat(waiting.get('at'))).total_seconds() < SETUP_GAP_SECONDS
            except (TypeError, ValueError):
                recent = False
            if recent:   # Fix 8: a quick repeat (return link + app resume + Continue) never calls Signzy again
                raise ApiError('digilocker_not_finished', SETUP_MESSAGE, 409)
        # CAS is important on PostgreSQL: concurrent confirmations must make one call.
        signzy_guard.require_available(conn,cfg,'digilocker_eaadhaar')
        claimed_at=now()
        claim = auth_sessions.sql(conn, 'UPDATE "DigiLockerSession" SET state=?, attempts=attempts+1, updated_at=?, cooldown_until=? WHERE id=? AND state=? AND attempts=?',
            ('retrieving',claimed_at.isoformat(),(claimed_at+timedelta(minutes=cooldown_minutes())).isoformat(),sid,row['state'],row['attempts']))
        if claim.rowcount != 1:
            raise ApiError('session_busy', 'Retrieval is already in progress.', 409)
    protection = Protection(); evidence=[]; protected=None; summary={}
    underage = False
    try:
        linked = protection.open(row['protected_session'])
        # Existing pre-photo consent is not silently expanded.
        summary = signzy_guard.execute(conn, cfg, Client(cfg, timeout=20), 'digilocker_eaadhaar', {'requestId':linked['requestId'],'includePhoto':row['consent_version'] in PHOTO_VERSIONS},
            consent_confirmed=True, evidence_sink=evidence.append)
        status = summary.get('http_status')
        if status == 200 and not summary.get('error_code'):
            try:
                identity = projection(evidence[0]['provider_response']['json'])
                if row['consent_version'] == BASICS_VERSION and identity['adult']:
                    gender = aadhaar_gender(evidence[0]['provider_response']['json'])
                    if gender:
                        identity['gender'] = gender
                identity['_received_at']=now().isoformat()
                if row['consent_version'] in SCREENING_VERSIONS:
                    import json
                    declared=json.loads(db.fetch_one(conn,'User',id=uid)['stats_json'] or '{}')
                    import bgv_policy
                    # pan_scope keeps the DigiLocker document listing (the 'documents' name/DOB check). The
                    # employer declaration is bundled only while employment screening is switched on.
                    identity['_bundle']={'version':BUNDLE_VERSION,'accepted_at':row['created_at'],'pan_scope':True,
                                         'employer':declared.get('employer','') if bgv_policy.employment_check_enabled() else ''}
                protected = protection.seal(identity)
                underage = not identity['adult']
                state = 'needs_review' if underage else 'complete'
            except (ValueError, TypeError, KeyError):
                state = 'needs_review'
        elif status == 202 and not summary.get('error_code'):
            state = 'not_confirmed'
        else:
            state = 'outcome_unknown' if status is None else 'needs_review'
    except Exception as exc:
        import provider_failure   # bgv-results: never silent
        provider_failure.step_failed('digilocker', 'digilocker_eaadhaar', exc, sid)
        state = 'outcome_unknown'
    if summary.get('error_code') == 'session_incomplete':
        # dec3 (P0): the member left DigiLocker before finishing (Signzy refused THIS request, the
        # key itself is fine). Member-scoped: no pause, no cooldown, a fresh link at once.
        protected=protection.seal({'provider_issue':{k:summary.get(k) for k in ('error_code','user_message','action_owner','scope','http_status','trace_id')},**provider_detail(evidence)})
        state='not_confirmed'
    elif summary.get('error_code'):
        protected=protection.seal({'provider_issue':summary,**provider_detail(evidence)})
        state='outcome_unknown' if summary.get('http_status') is None else 'unavailable'
    # Fix 8: "not finished" on a link that is still valid keeps the link and the step (see SETUP_CHECKS).
    previous_wait = setup_wait(row) or {}
    keep_link = (state == 'not_confirmed' and int(previous_wait.get('checks') or 0) < SETUP_CHECKS
                 and now() < datetime.fromisoformat(row['expires_at']))
    if keep_link:
        with auth_sessions.transaction(conn):
            note = protection.seal({'setup_wait': {'checks': int(previous_wait.get('checks') or 0) + 1, 'at': now().isoformat()}})
            auth_sessions.sql(conn, 'UPDATE "DigiLockerSession" SET state=?, attempts=0, cooldown_until=NULL, protected_result=?, updated_at=? WHERE id=? AND state=?',
                              ('awaiting_consent', note, now().isoformat(), sid, 'retrieving'))
        raise ApiError('digilocker_not_finished', SETUP_MESSAGE, 409)
    photo=None; duplicate=False
    if state=='complete' and row['consent_version'] in PHOTO_VERSIONS:
        from signzy.document_photo import reference
        found=reference(evidence[0]['provider_response']['json'])
        if found: photo=protection.seal({**found,'consent_version':row['consent_version'],'received_at':now().isoformat()})
    with auth_sessions.transaction(conn):
        # payments-verify B4: a consent the member cancelled at DigiLocker (202, nothing
        # retrieved) is not a failed check: no cooldown, so "Try again" works at once. The
        # daily link limit (DAILY_LINK_LIMIT) still applies.
        extra={'cooldown_until':None} if state=='not_confirmed' else {}
        if state=='complete':
            # One person, one account: this Aadhaar identity must not already belong to another member.
            import identity_guard
            prints=identity_guard.fingerprints(identity,cfg.environment,uid_reference(evidence[0]['provider_response']['json']))
            if not identity_guard.claim(conn,uid,prints):
                duplicate=True;state='needs_review';photo=None
                protected=protection.seal({'duplicate_identity':True})      # nothing else about it is kept
        update(conn, sid, state=state, protected_result=protected,protected_photo=photo,**extra)
        if underage:
            # A known age failure must revoke even an earlier Skip admission.
            auth_sessions.sql(conn, 'UPDATE "User" SET bgv_status=? WHERE id=?', ('unverifiable',uid))
        if state=='complete':
            import verified_identity
            verified_identity.apply(conn,uid,sid,identity,cfg.environment)
    if duplicate:
        import identity_guard
        raise ApiError('duplicate_identity',identity_guard.MESSAGE,409)


def uid_reference(body):
    """The provider's (masked) Aadhaar reference, wherever it sits in the answer; None when absent. Only
    identity_guard hashes it: it is never stored, logged or returned."""
    stack=[body];seen=0
    while stack and seen<200:
        item=stack.pop();seen+=1
        if isinstance(item,dict):
            for key,value in item.items():
                if str(key).lower() in ('uid','maskedaadhaar','aadhaarnumber','maskedaadhaarnumber') and isinstance(value,(str,int)):
                    return str(value)[:64]
            stack.extend(item.values())
        elif isinstance(item,list):stack.extend(item[:20])
    return None


def _job_run(conn, job):
    """Worker handler: never replays a call whose outcome is unknown (max_attempts=1)."""
    row = db.fetch_one(conn, 'DigiLockerSession', id=job['ref'])
    if not row or row['state'] != 'creating':
        return   # already handled (or cancelled): nothing to do
    cfg = configuration(row['user_id'])
    if row['environment'] != cfg.environment:
        raise ValueError('DigiLocker session belongs to a different environment')
    request_link(conn, cfg, row['id'], row['consent_version'], timeout=10)


def _job_dead(conn, job):
    """A worker died mid-call: the provider outcome is unknown; tell the member plainly."""
    row = db.fetch_one(conn, 'DigiLockerSession', id=job['ref'])
    if row and row['state'] == 'creating':
        update(conn, row['id'], state='outcome_unknown')


def _register_jobs():
    import provider_jobs
    provider_jobs.register_kind('digilocker_create', _job_run, on_dead=_job_dead, max_attempts=1, lease=60)


_register_jobs()
