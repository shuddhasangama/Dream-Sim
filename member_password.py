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
    matches=[dict(a) for a in db.fetch_all(conn,'Account') if auth.normalize(channel,a.get(channel),stored=True)==normalized]
    if len(matches)!=1:return None
    a=matches[0]
    return a if a['auth_enabled'] and a['verified_'+channel] else None

def login(conn, identifier, password, kind="mobile"):
    contact=identifier if isinstance(identifier,str) else ''
    channel='phone'
    contact=auth.normalize(channel,contact) or contact.strip().lower()[:254]
    address=client_ip.client_ip(request)
    backoff_key=auth.key('password-pair:'+str(len(contact))+':'+contact+':'+address)
    wait=sessions.password_backoff_remaining(conn,backoff_key)
    if wait:
        response,status=auth.failure('Please wait before trying again.',429,'rate_limited')
        response.headers['Retry-After']=str(wait)
        return None,(response,status)
    a=account_for(conn,identifier)
    value=password if isinstance(password,str) and len(password)<=128 else ''
    valid=check_password_hash((a or {}).get('password_hash') or DUMMY,value)
    if not a or not a.get('password_hash') or not valid:
        sessions.record_password_failure(conn,backoff_key)
        return None,auth.failure('Phone number or password was not accepted. Use a code to set or reset your password.',400,'invalid_credentials')
    # Recheck under the same lock used by password reset to prevent old-password races.
    with sessions.transaction(conn):
        suffix=' FOR UPDATE' if db._is_postgres_connection(conn) else ''
        current=sessions.sql(conn,'SELECT * FROM "Account" WHERE id=?'+suffix,(a['id'],)).fetchone()
        if current and current['auth_enabled'] and current['password_hash']==a['password_hash'] and current['verified_'+channel] and auth.normalize(channel,current[channel],stored=True)==contact:
            sessions.sql(conn,'DELETE FROM "AuthThrottle" WHERE id=?',(backoff_key,))
            client_ip.note_identity(address,'member:'+a['user_id'])   # sec-ip safety net
            return sessions.issue_in_transaction(conn,a['user_id'],kind),None
    sessions.record_password_failure(conn,backoff_key)
    return None,auth.failure('Phone number or password was not accepted.',400,'invalid_credentials')

def register(app,get_db,payload):
    @app.post('/api/v1/auth/password/login')
    def auth_password_login():
        body,error=payload(('identifier','password'))
        if error:return error
        result,error=login(get_db(),body['identifier'],body['password'])
        return error if error else jsonify(result)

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
        if not isinstance(password,str) or not 12<=len(password)<=128:return auth.failure('Use a password of 12 to 128 characters.')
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
            result=sessions.issue_in_transaction(conn,a['user_id'])
        return jsonify(result)
