"""Member passwords. OTP-proven setup/reset; existing revocable session machinery."""
import client_ip
import auth
import auth_sessions as sessions
import db
from flask import jsonify, request
from werkzeug.security import generate_password_hash, check_password_hash

# Equal-cost verification for unknown contacts; no contact enumeration.
DUMMY = generate_password_hash('not-a-member-password', method='scrypt')

def account_for(conn, identifier):
    channel = 'phone'
    normalized = auth.normalize(channel, identifier)
    if not normalized:return None
    matches=auth.accounts_for_phone(conn,normalized)
    if len(matches)!=1:return None
    a=matches[0]
    return a if a['auth_enabled'] and a['verified_'+channel] else None

# security 3.2: after LOCK_FAILURES wrong passwords for one number inside LOCK_SECONDS, that
# number is paused for LOCK_SECONDS (same answer whether or not an account exists).
LOCK_FAILURES, LOCK_SECONDS = 5, 900


def _failures(conn, contact):
    row = sessions.sql(conn, 'SELECT attempts, expires_at FROM "AuthThrottle" WHERE id = ?', (auth.key('password-fail:' + contact),)).fetchone()
    return row['attempts'] if row and row['expires_at'] > sessions.now() else 0


def _note_failure(conn, contact):
    """Count the failure and watch for credential stuffing: many networks trying one number,
    or one network trying many numbers. SecurityEvent rows hold hashes only."""
    import time, uuid
    sessions.throttle(conn, [auth.key('password-fail:' + contact)], 10 ** 6, LOCK_SECONDS)
    who = 'contact:' + auth.key('who:' + contact)[:16]
    net = auth.key('net:' + client_ip.client_ip(request))[:16]
    now = int(time.time())
    try:
        with sessions.transaction(conn):
            sessions.sql(conn, 'INSERT INTO "SecurityEvent" (id, user_id, kind, detail, created_at) VALUES (?, ?, ?, ?, ?)',
                         (uuid.uuid4().hex, who, 'login_failed', net, now))
            ips = sessions.sql(conn, 'SELECT COUNT(DISTINCT detail) AS n FROM "SecurityEvent" WHERE user_id = ? AND kind = ? AND created_at >= ?',
                               (who, 'login_failed', now - 3600)).fetchone()['n']
            accounts = sessions.sql(conn, 'SELECT COUNT(DISTINCT user_id) AS n FROM "SecurityEvent" WHERE detail = ? AND kind = ? AND created_at >= ?',
                                    (net, 'login_failed', now - 600)).fetchone()['n']
        import alerts
        if ips >= 5:
            alerts.emit('credential_stuffing', pattern='many_networks_one_number', count=int(ips))
        if accounts >= 10:
            alerts.emit('credential_stuffing', pattern='one_network_many_numbers', count=int(accounts))
    except Exception:   # noqa: BLE001 - detection never changes the member's answer
        pass


def login(conn, identifier, password, kind="mobile"):
    contact=identifier if isinstance(identifier,str) else ''
    channel='phone'
    contact=auth.normalize(channel,contact) or contact.strip().lower()[:254]
    keys=[auth.key('password-ip:'+(client_ip.client_ip(request))),auth.key('password-contact:'+contact.strip().lower())]
    if not sessions.throttle(conn,keys,10,900):return None,auth.failure('Please wait 15 minutes before trying again.',429,'rate_limited',900)
    if _failures(conn,contact)>=LOCK_FAILURES:
        return None,auth.failure('Too many tries. Please wait 15 minutes, or sign in with a code instead.',429,'login_locked',LOCK_SECONDS)
    a=account_for(conn,identifier)
    value=password if isinstance(password,str) and len(password)<=128 else ''
    valid=check_password_hash((a or {}).get('password_hash') or DUMMY,value)
    if not a or not a.get('password_hash') or not valid:
        _note_failure(conn,contact)
        return None,auth.failure('Phone number or password was not accepted. Use a code to set or reset your password.',400,'invalid_credentials')
    if not a['password_hash'].startswith('scrypt:'):
        # security 3.2: an older hash is upgraded to scrypt on the next good sign-in.
        with sessions.transaction(conn):
            sessions.sql(conn,'UPDATE "Account" SET password_hash=? WHERE id=? AND password_hash=?',(generate_password_hash(value,method='scrypt'),a['id'],a['password_hash']))
        a=account_for(conn,identifier)
        if not a:   # adithya-merge (found in review): disabled meanwhile; was a TypeError (500)
            _note_failure(conn,contact)
            return None,auth.failure('Phone number or password was not accepted.',400,'invalid_credentials')
    # Recheck under the same lock used by password reset to prevent old-password races.
    with sessions.transaction(conn):
        suffix=' FOR UPDATE' if db._is_postgres_connection(conn) else ''
        current=sessions.sql(conn,'SELECT * FROM "Account" WHERE id=?'+suffix,(a['id'],)).fetchone()
        if current and current['auth_enabled'] and current['password_hash']==a['password_hash'] and current['verified_'+channel] and auth.normalize(channel,current[channel],stored=True)==contact:
            # adithya-merge: one rule for password failures (security 3.2: LOCK_FAILURES in LOCK_SECONDS
            # per number). From Adithya's back-off work: a good sign-in clears that number's count, and
            # a failure in this locked re-check counts like any other failure.
            sessions.sql(conn,'DELETE FROM "AuthThrottle" WHERE id=?',(auth.key('password-fail:'+contact),))
            client_ip.note_identity(client_ip.client_ip(request),'member:'+a['user_id'])   # sec-ip safety net
            return sessions.issue_in_transaction(conn,a['user_id'],kind),None
    _note_failure(conn,contact)
    return None,auth.failure('Phone number or password was not accepted.',400,'invalid_credentials')

def register(app,get_db,payload):
    @app.post('/api/v1/auth/password/login')
    def auth_password_login():
        body,error=payload(('identifier','password'))
        if error:return error
        result,error=login(get_db(),body['identifier'],body['password'])
        return error if error else jsonify(result)

    @app.get('/api/v1/auth/password/rules')
    def auth_password_rules():
        # security 3.2 / forms 10: the app's strength meter uses the server's own rules.
        import password_policy
        return jsonify(min_length=password_policy.MIN_LENGTH,max_length=password_policy.MAX_LENGTH,
                       common_words=sorted(password_policy.COMMON_WORDS),common=sorted(password_policy.COMMON))

    @app.get('/api/v1/security/notices')
    def auth_security_notices():
        # security 3.3: the member's own recent security notices (codes and dates only).
        if request.headers.get('Authorization') is None:return auth.failure('A bearer token is required.',401,'authentication_required')
        active=auth.resolve(get_db)
        if not active:return auth.failure('Sign in to continue.',401,'authentication_required')
        rows=sessions.sql(get_db(),'SELECT kind, created_at FROM "SecurityEvent" WHERE user_id=? AND kind IN (?,?,?,?) AND created_at>=? ORDER BY created_at DESC',
            (active['user_id'],'new_device_sign_in','password_changed','refresh_token_reuse','refresh_wrong_device',sessions.now()-30*86400)).fetchall()
        return jsonify(notices=[{'kind':r['kind'],'at':r['created_at']} for r in rows[:20]])

    @app.get('/api/v1/auth/password/status')
    def auth_password_status():
        if request.headers.get('Authorization') is None:return auth.failure('A bearer token is required.',401,'authentication_required')
        active=auth.resolve(get_db)
        if not active:return auth.failure('Sign in to continue.',401,'authentication_required')
        a=db.fetch_one(get_db(),'Account',user_id=active['user_id'])
        grant=sessions.sql(get_db(),'SELECT * FROM "PasswordGrant" WHERE session_id=?',(active['id'],)).fetchone()
        return jsonify(password_set=bool(a['password_hash']),can_set=bool(grant and grant['consumed_at'] is None and grant['expires_at']>sessions.now()),phone=auth.normalize('phone',a['phone'],stored=True))

    @app.post('/api/v1/auth/password/set')
    def auth_password_set():
        body,error=payload(('password',))
        if error:return error
        if request.headers.get('Authorization') is None:return auth.failure('A bearer token is required.',401,'authentication_required')
        active=auth.resolve(get_db)
        if not active:return auth.failure('Sign in to continue.',401,'authentication_required')
        password=body['password']
        import password_policy
        own=db.fetch_one(get_db(),'Account',user_id=active['user_id'])
        refused=password_policy.problems(password,(own or {}).get('phone'))
        if refused:return auth.failure(refused[0],400,'weak_password' if isinstance(password,str) and 12<=len(password)<=128 else 'validation_error')
        conn=get_db()
        if not sessions.throttle(conn,[auth.key('password-set:'+active['user_id'])],5,900):return auth.failure('Please wait before trying again.',429,'rate_limited')
        hashed=generate_password_hash(password,method='scrypt')
        with sessions.transaction(conn):
            suffix=' FOR UPDATE' if db._is_postgres_connection(conn) else ''
            a=sessions.sql(conn,'SELECT * FROM "Account" WHERE user_id=?'+suffix,(active['user_id'],)).fetchone()
            if not a or not a['auth_enabled']:return auth.failure('Sign in again.',401,'authentication_required')
            live=sessions.sql(conn,'SELECT id FROM "AuthSession" WHERE id=? AND revoked_at IS NULL AND access_expires_at>?',(active['id'],sessions.now())).fetchone()
            if not live:return auth.failure('Sign in again.',401,'authentication_required')
            grant=sessions.sql(conn,'UPDATE "PasswordGrant" SET consumed_at=? WHERE session_id=? AND consumed_at IS NULL AND expires_at>? RETURNING session_id',(sessions.now(),active['id'],sessions.now())).fetchone()
            if not grant:return auth.failure('Verify a fresh SMS code before setting or resetting your password.',403,'otp_required')
            sessions.sql(conn,'UPDATE "Account" SET password_hash=? WHERE id=?',(hashed,a['id']))
            sessions.sql(conn,'UPDATE "AuthSession" SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL',(sessions.now(),a['user_id']))
            sessions.record_security_event(conn,a['user_id'],'password_changed')   # shown to the member in Settings
            result=sessions.issue_in_transaction(conn,a['user_id'])
        return jsonify(result)
