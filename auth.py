"""Phone/SMS OTP identity, session integration and secure beta route guards."""
import client_ip
import hashlib
import hmac
import os
import time
import re
import secrets
from urllib.parse import unquote, urlsplit

from flask import abort, current_app, g, has_request_context, jsonify, redirect, render_template, request, session

import auth_delivery
import auth_sessions as sessions
import db

CHALLENGE_SECONDS = 600
GENERIC_SENT = 'If delivery is available for this contact, a code will arrive shortly.'


def enabled():
    if current_app.config.get('AUTH_ENABLED', True):
        return True
    # Disabling real auth is a request-scoped local harness exception. If any
    # part of that boundary is missing, keep the secure behavior enabled.
    if not has_request_context():
        return True
    # local_harness.request_allowed() re-checks every condition for this request:
    # flag, no production marker, loopback socket peer, no forwarding header and a
    # local Host, including the Android emulator's 10.0.2.2 alias (a localhost-only
    # check here treated emulator requests as deployed ones and signed the
    # "Pick a local user" member out).
    import local_harness
    try:
        return not local_harness.request_allowed()
    except ValueError:   # malformed Host header: keep the secure behaviour
        return True


def normalize(channel, value, stored=False):
    if stored and isinstance(value, str) and value.startswith('enc1:'):
        import member_crypto   # sec-enc: stored phones may be encrypted
        value = member_crypto.open_value(value)
    if not isinstance(value, str) or len(value) > 254:
        return None
    if channel == 'email':
        value = value.strip().lower()
        return value if re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', value) else None
    if channel == 'phone':
        value = value.strip()
        if stored and re.fullmatch(r'[1-9][0-9]{7,14}', value):
            value = '+' + value
        from phone_country import allowed
        return value if re.fullmatch(r'\+[1-9][0-9]{7,14}', value) and (stored or allowed(value)) else None
    return None


def key(value):
    return hmac.new(current_app.secret_key.encode(), value.encode(), hashlib.sha256).hexdigest()


def same_origin():
    supplied = request.headers.get('Origin') or request.headers.get('Referer', '')
    try:
        parsed = urlsplit(supplied)
    except ValueError:
        return False
    origin = parsed.scheme + '://' + parsed.netloc
    return origin == current_app.config['AUTH_PUBLIC_ORIGIN']


def safe_next(url):
    """Return a local return path, or the dashboard for an unsafe target."""
    fallback = '/dashboard'
    if not isinstance(url, str) or len(url) > 2048 or not url.startswith('/'):
        return fallback
    candidate = url
    for _ in range(3):
        if (candidate.startswith('//') or candidate.startswith('/\\')
                or '\\' in candidate
                or any(ord(char) < 32 or ord(char) == 127 for char in candidate)):
            return fallback
        decoded = unquote(candidate)
        if decoded == candidate:
            return url
        candidate = decoded
    return fallback


def local_referrer():
    """This request's Referer as a local path when it points at this same host
    (browsers send an absolute URL), else the raw value for safe_next to judge."""
    referrer = request.referrer
    if not referrer:
        return None
    try:
        parts = urlsplit(referrer)
    except ValueError:
        return None
    if parts.scheme in ('http', 'https') and parts.netloc and parts.netloc == request.host:
        return (parts.path or '/') + ('?' + parts.query if parts.query else '')
    return referrer


def resolve(get_db):
    if not enabled():
        return None
    if 'auth_resolved' in g:
        return g.auth_session
    g.auth_resolved = True
    g.auth_session = None
    authorization = request.headers.get('Authorization')
    if authorization is not None:
        parts = authorization.split()
        if not request.path.startswith('/api/v1/') or len(parts) != 2 or parts[0].lower() != 'bearer':
            return None
        token, kind = parts[1], 'mobile'
    else:
        token, kind = session.get('auth_token'), 'web'
    if token:
        g.auth_session = sessions.authenticate(get_db(), token, kind)
        if g.auth_session is not None and os.getenv('DHASHU_ACTIVITY_ENABLED') == '1':
            import member_activity
            member_activity.record(g.auth_session['user_id'],kind,request.headers.get('User-Agent',''))
    return g.auth_session


# API error codes for a 401. The mobile app signs the member out ONLY on
# 'authentication_required' (the session itself is missing, expired, revoked or
# locked). A route that refuses a session the API has already accepted, because
# it needs the app's own sign-in, answers APP_SESSION_REQUIRED instead: the app
# keeps the member signed in and shows that one part as unavailable.
APP_SESSION_REQUIRED = 'app_session_required'


def bearer_session():
    """Session for a native-app (Bearer) request to a bearer-only member route.

    The secure sign-in session from resolve(); otherwise, on a local backend
    with the local harness active, the harness session from the emulator's
    "Pick a local user" (validated in local_harness.bearer_user_id). The harness
    is refused when AUTH_ENABLED is on or any production marker is present, so
    production only ever accepts resolve()'s session here. Call after the API's
    before_request has resolved the user. None means: not signed in in the app.
    """
    if not request.headers.get('Authorization', '').startswith('Bearer '):
        return None
    active = g.get('auth_session')
    if active:
        return active
    import local_harness
    return local_harness.bearer_session()


def failure(message, status=400, code='validation_error', retry_after=None):
    response = jsonify(error=message, code=code)
    response.status_code = status
    if retry_after:
        response.headers['Retry-After'] = str(int(retry_after))   # security 4.2: the real wait, not a guess
    return response, status


# security Part 3: an app install sends X-DhaShu-Device (a random id made on the phone, no
# hardware identifiers). It adds a per-device budget next to the per-number and per-IP ones.
DEVICE_ID = re.compile(r'[A-Za-z0-9-]{16,64}')


def device_id():
    value = request.headers.get('X-DhaShu-Device', '')
    return value if DEVICE_ID.fullmatch(value) else None


# OTP send budgets (count, seconds): the per-number steps make a growing back-off
# (1 a minute, then 3 in 10 minutes, then 4 an hour, then the daily cap).
SEND_BUDGETS = {'send-contact': (1, 60), 'send-contact-10m': (3, 600), 'send-contact-1h': (4, 3600)}
SEND_IP_DAY = 200
SEND_DEVICE_HOUR = 10
CHECK_CONTACT_DAY = 10      # wrong-code guesses per number per day, across every code sent
CHECK_DEVICE = (30, 600)


def accounts_for_phone(conn, phone):
    """Find both canonical and legacy stored forms without scanning Account."""
    if not isinstance(phone, str) or normalize('phone', phone) != phone:
        return []
    matches = {}
    for stored in (phone, phone.lstrip('+')):
        for row in db.fetch_all(conn, 'Account', phone=stored):
            if normalize('phone', row.get('phone'), stored=True) == phone:
                matches[row['id']] = row
    # adithya-merge (found in review): an encrypted phone stored without its blind index
    # (sealed before DHASHU_BLIND_INDEX_KEY was set) cannot be found by the indexed lookup.
    # Missing it would let OTP sign-in create a SECOND account for an existing number, so
    # while any such row exists, fall back to the old full comparison (same result as before).
    if not matches and sessions.sql(conn, 'SELECT 1 FROM "Account" WHERE phone LIKE ? AND phone_index IS NULL LIMIT 1',
                                    ('enc1:%',)).fetchone():   # LIKE pattern as a parameter (psycopg treats a bare % as a placeholder)
        for row in db.fetch_all(conn, 'Account'):
            if normalize('phone', row.get('phone'), stored=True) == phone:
                matches[row['id']] = row
    return list(matches.values())


def start_challenge(conn, channel, destination, kind, signup=False):
    if channel != 'phone':
        return None, failure('Use your registered phone number for SMS verification.')
    if not auth_delivery.configured():
        return None, failure('Sign-in delivery is not configured yet.', 503, 'auth_unavailable')
    import otp_policy
    # sec-otp: only allowed countries; the global breaker and the per-number daily limit
    # apply to every request (known number or not), so they reveal nothing about accounts.
    if not otp_policy.country_allowed(destination):
        return None, failure('SMS sign-in is not available for this country yet.', 400, 'country_unavailable')
    if otp_policy.globally_paused(conn):
        return None, failure('Sign-in codes are paused for a short time. Please try again later.', 503, 'otp_paused')
    visitor = client_ip.client_ip(request)
    client_ip.note_identity(visitor, 'number:' + destination)   # sec-ip safety net: many numbers behind one key
    if not sessions.throttle(conn, [key('send-ip:' + visitor)], 20, 600):
        return None, failure('Please wait before requesting another code.', 429, 'rate_limited', 600)
    if not sessions.throttle(conn, [key('send-ip-day:' + visitor)], SEND_IP_DAY, 86400):
        return None, failure('Too many codes were requested from this network today. Try again tomorrow.', 429, 'rate_limited', 86400)
    device = device_id()
    if device and not sessions.throttle(conn, [key('send-device:' + device)], SEND_DEVICE_HOUR, 3600):
        return None, failure('Please wait before requesting another code.', 429, 'rate_limited', 3600)
    for name, (count, seconds) in SEND_BUDGETS.items():
        if not sessions.throttle(conn, [key(name + ':' + channel + ':' + destination)], count, seconds):
            return None, failure('Please wait before requesting another code.', 429, 'rate_limited', seconds)
    if not sessions.throttle(conn, [key('send-contact-day:' + channel + ':' + destination)], otp_policy.per_number_day(), 86400):
        return None, failure('Daily code limit reached for this number. Try again tomorrow.', 429, 'rate_limited', 86400)
    matches = accounts_for_phone(conn, destination)
    # Canonical duplicates fail closed instead of guessing the account owner.
    account = matches[0] if len(matches) == 1 and matches[0].get('auth_enabled') else None
    raw = secrets.token_urlsafe(32)
    provider_sid = None
    if account or (signup and channel=='phone' and kind=='mobile' and not matches):
        try:
            otp_policy.record_send(conn)
            provider_sid = auth_delivery.start(channel, destination)
            if channel == 'phone':
                import delivery_signal   # provider-levels: non-personal "last OTP SMS sent" time for Provider status
                delivery_signal.record(conn, auth_delivery.provider(), True)
        except auth_delivery.DeliveryUnavailable as exc:
            current_app.logger.warning('OTP delivery unavailable: http_status=%s provider_code=%s signup=%s',
                                       exc.http_status, exc.provider_code, signup)
            if channel == 'phone':
                import delivery_signal
                delivery_signal.record(conn, auth_delivery.provider(), False)
            if signup:
                return None, failure('We could not send the SMS. Please try again shortly or contact support.', 503, 'otp_delivery_failed')
    with sessions.transaction(conn):
        sessions.sql(conn, 'DELETE FROM "AuthChallenge" WHERE expires_at < ?', (sessions.now() - 86400,))
        if account:
            sessions.sql(conn, 'UPDATE "AuthChallenge" SET consumed_at = ? WHERE account_id = ? AND channel = ? AND consumed_at IS NULL',
                         (sessions.now(), account['id'], channel))
        sessions.sql(conn, '''INSERT INTO "AuthChallenge"
            (id, account_id, channel, destination, provider_sid, kind, expires_at, signup)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
            (sessions.digest(raw), account['id'] if account else None, channel,
             destination, provider_sid, kind, sessions.now() + CHALLENGE_SECONDS, int(bool(signup))))
    return {'challenge_id': raw, 'expires_in': CHALLENGE_SECONDS, 'message': GENERIC_SENT}, None


ACCOUNT_EXISTS = 'You already have a DhaShu account with this number. Sign in to continue where you left off.'


def _proved(row, code):
    """The mark left on a sign-up challenge whose code was right but whose number already has an account."""
    return 'proved:' + key('signup-code:' + row['id'] + ':' + code)


def verify_challenge(conn, challenge, code, kind):
    """A session, None (wrong or expired code), or {'account_exists': True}: the code of a SIGN-UP was right
    but the number already has an account. Only someone holding that phone ever learns this; the request
    step still answers the same for every number. Sending the same code again (the app's "Sign in"
    button) signs in to that account without another SMS."""
    if not sessions.valid_token(challenge) or not isinstance(code, str) or not re.fullmatch(r'[0-9]{4,10}', code):
        return None
    if not sessions.throttle(conn, [key('check-ip:' + (client_ip.client_ip(request)))], 30, 600):
        return None
    device = device_id()
    if device and not sessions.throttle(conn, [key('check-device:' + device)], *CHECK_DEVICE):
        return None
    with sessions.transaction(conn):
        row = sessions.sql(conn, '''UPDATE "AuthChallenge" SET attempts = attempts + 1
            WHERE id = ? AND kind = ? AND consumed_at IS NULL AND attempts < 5 AND expires_at > ?
            RETURNING *''', (sessions.digest(challenge), kind, sessions.now())).fetchone()
    if not row or row['channel'] != 'phone' or not row['provider_sid']:
        return None
    row = dict(row)
    # security 3.1: at most CHECK_CONTACT_DAY guesses per number per day, across all its codes.
    if not sessions.throttle(conn, [key('check-contact:' + row['destination'])], CHECK_CONTACT_DAY, 86400):
        return None
    try:
        approved = hmac.compare_digest(row['provider_sid'], _proved(row, code)) if row['signup'] == 2 else auth_delivery.check(row['provider_sid'], code)
    except auth_delivery.DeliveryUnavailable:
        current_app.logger.warning('OTP verification unavailable')
        return None
    if not approved:
        return None
    with sessions.transaction(conn):
        # Recheck expiry/consumption after the external call. Exactly one
        # request can redeem a challenge even if the provider repeats approval.
        suffix = ' FOR UPDATE' if db._is_postgres_connection(conn) else ''
        current=sessions.sql(conn,'SELECT * FROM "AuthChallenge" WHERE id=?'+suffix,(row['id'],)).fetchone()
        if not current or current['consumed_at'] is not None or current['expires_at']<=sessions.now():return None
        if row['account_id'] is None and kind=='mobile' and row['channel']=='phone':
            # Only signup/request sends a provider challenge for an unknown phone.
            db.advisory_lock(conn, 'account-contact:phone:'+row['destination'])  # perf-rowlock: only this phone waits
            matches=accounts_for_phone(conn,row['destination'])
            if len(matches)>1 or matches and not matches[0]['auth_enabled']:return None
            if matches:account=matches[0]
            elif row['signup']==2:return None      # that account was deleted meanwhile
            else:
                import self_signup
                account=self_signup.create_account(conn,row['destination'])
            sessions.sql(conn,'UPDATE "AuthChallenge" SET account_id=? WHERE id=?',(account['id'],row['id']))
        else:
            account=sessions.sql(conn,'SELECT * FROM "Account" WHERE id=?'+suffix,(row['account_id'],)).fetchone()
        if not account or not account['auth_enabled'] or normalize(row['channel'],account[row['channel']],stored=True)!=row['destination']:return None
        if row['signup']==1 and (row['account_id'] is not None or matches):
            sessions.sql(conn,'UPDATE "AuthChallenge" SET signup=2,account_id=?,provider_sid=? WHERE id=? AND consumed_at IS NULL',(account['id'],_proved(row,code),row['id']))
            return {'account_exists':True}
        redeemed=sessions.sql(conn,'UPDATE "AuthChallenge" SET consumed_at=? WHERE id=? AND consumed_at IS NULL AND expires_at>? RETURNING account_id',(sessions.now(),row['id'],sessions.now())).fetchone()
        if not redeemed:return None
        verified_column = 'verified_email' if row['channel'] == 'email' else 'verified_phone'
        sessions.sql(conn, 'UPDATE "Account" SET ' + verified_column + ' = 1 WHERE id = ?', (account['id'],))
        result = sessions.issue_in_transaction(conn, account['user_id'], kind)
        client_ip.note_identity(client_ip.client_ip(request), 'member:' + account['user_id'])
        sessions.sql(conn, 'INSERT INTO "PasswordGrant" (session_id,expires_at) VALUES (?,?)', (result['session_id'],sessions.now()+600))
        return result


def pad_response(started):
    """sec-session: an OTP request for a known number waits on the SMS provider, one for
    an unknown number does not. Answer no sooner than DHASHU_OTP_MIN_RESPONSE_MS
    (default 600) after the request started, so timing cannot reveal which numbers
    have accounts (bodies are already identical)."""
    try:
        minimum = max(0, int(os.environ.get('DHASHU_OTP_MIN_RESPONSE_MS', '600'))) / 1000
    except ValueError:
        minimum = 0.6
    remaining = minimum - (time.monotonic() - started)
    if remaining > 0:
        time.sleep(remaining)


def register_auth(app, get_db):
    import member_lock

    @app.errorhandler(member_lock.AccountLocked)
    def account_locked(_exc):
        # feat-lock: a clear message on every sign-in route (API JSON / web page).
        if request.path.startswith('/api/'):
            return failure(member_lock.MESSAGE, 403, 'account_locked')
        return member_lock.MESSAGE, 403

    raw_auth = os.environ.get('AUTH_ENABLED', '')
    auth_disabled = raw_auth.strip().lower() in ('0', 'false', 'no', 'off')
    app.config['AUTH_ENABLED'] = not auth_disabled
    if auth_disabled:
        import local_harness
        if not local_harness.flag_set():
            raise RuntimeError('AUTH_ENABLED may be disabled only with DHASHU_LOCAL_HARNESS=1.')
        local_harness.assert_safe_startup()
    app.config['AUTH_PUBLIC_ORIGIN'] = os.environ.get('AUTH_PUBLIC_ORIGIN', '').rstrip('/')
    if app.config['AUTH_ENABLED']:
        origin = urlsplit(app.config['AUTH_PUBLIC_ORIGIN'])
        if origin.scheme != 'https' or not origin.netloc or origin.path or origin.query or origin.fragment:
            raise RuntimeError('AUTH_PUBLIC_ORIGIN must be an HTTPS origin without a path.')
        if not os.environ.get('SECRET_KEY') or len(app.secret_key) < 32:
            raise RuntimeError('Secure sign-in requires a strong SECRET_KEY of at least 32 characters.')
        if not auth_delivery.configured():
            raise RuntimeError('Secure sign-in requires SMS OTP configuration: MSG91_AUTH_KEY and MSG91_TEMPLATE_ID '
                               '(or DHASHU_SMS_PROVIDER=twilio with the TWILIO_* settings).')
        app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                          SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_NAME='dhashu_auth',
                          MAX_CONTENT_LENGTH=1024 * 1024)

    @app.before_request
    def secure_boundary():
        # Exact provider webhook only: authenticated by raw-body HMAC in billing_api.
        # Browser origin/session checks do not apply to server-to-server delivery.
        if request.path == '/billing/webhooks/razorpay' and request.method == 'POST':
            return None
        # PayU: its webhook (authenticated by PayU's hash, then confirmed with PayU's API) and the
        # browser it sends back by a cross-site form post. The return is named by a signed token and
        # reads no session; the payment is always confirmed server-side (pay_service.payu_return).
        if request.method == 'POST' and (request.path == '/api/v1/payments/payu/webhook' or request.path.startswith('/pay/payu/return/')):
            return None
        # The public waitlist owns its origin allowlist, consent and rate limit.
        # It accepts website interest only; it cannot create accounts/sessions.
        if request.path == '/public/waitlist' and request.method == 'POST':
            return None
        # Sandbox acknowledgement only: never reads data or approves identity.
        if request.endpoint == 'signzy_digilocker_callback' and request.method == 'POST':
            return None
        if not enabled():
            if request.path == '/signin':
                return redirect('/signup')
            if request.path.startswith('/api/v1/auth/'):
                return failure('Secure sign-in is not enabled.', 503, 'auth_unavailable')
            return None
        # No alternate route may mint a trusted identity or reveal simulation data.
        if (request.path == '/pool' or request.path.startswith(('/login/', '/admin', '/demo'))
                or request.path == '/verify/simulate' or request.path.startswith('/verify-contact')):
            abort(404)
        if request.path == '/signup' or request.path.startswith('/onboarding/'):
            return redirect('/signin')
        if request.path.startswith('/api/v1/auth/'):
            if request.content_length and request.content_length > 4096:
                return failure('Request body is too large.', 413, 'validation_error')
        # prd-waitlist: the public invite check reads no cookie and changes nothing, like /auth/.
        is_mobile_auth = request.path.startswith('/api/v1/auth/') or request.path == '/api/v1/invites/check'
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and not is_mobile_auth:
            bearer = request.path.startswith('/api/v1/') and request.headers.get('Authorization') is not None
            if bearer:
                if resolve(get_db) is None:
                    return failure('Sign in to continue.', 401, 'authentication_required')
            elif not same_origin():
                return failure('This request must come from this site.', 403, 'forbidden')

    @app.after_request
    def auth_headers(response):
        if enabled() and (request.path == '/signin' or request.path.startswith('/api/v1/') or session.get('auth_token')) \
                and not g.get('cacheable'):   # perf-static: only the public catalog lists opt out
            response.headers['Cache-Control'] = 'no-store'
            response.headers['Referrer-Policy'] = 'same-origin'
        if enabled() and request.path.startswith('/api/v1/'):
            if response.status_code == 401:
                response.headers['WWW-Authenticate'] = 'Bearer realm="DhaShu API"'
            elif response.status_code == 429:
                response.headers.setdefault('Retry-After', '600')   # security 4.2: keep a route's own real wait
        return response

    @app.context_processor
    def auth_context():
        return {'secure_auth_enabled': enabled()}

    def payload(fields):
        if not request.is_json:
            return None, failure('Use application/json.', 415, 'unsupported_media_type')
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != set(fields):
            return None, failure('Expected fields: ' + ', '.join(fields))
        return body, None

    import member_password
    member_password.register(app, get_db, payload)

    @app.post('/api/v1/auth/request')
    def auth_request():
        body, error = payload(('channel', 'destination'))
        if error:
            return error
        destination = normalize(body['channel'], body['destination'])
        if destination is None:
            return failure('Enter +91 followed by exactly 10 digits. Only India is enabled.')
        started = time.monotonic()
        result, error = start_challenge(get_db(), body['channel'], destination, 'mobile')
        pad_response(started)   # sec-session: same timing for known and unknown numbers
        return error if error else (jsonify(result), 202)

    @app.post('/api/v1/auth/signup/request')
    def auth_signup_request():
        body,error=payload(('channel','destination'))
        if error:return error
        destination=normalize(body['channel'],body['destination'])
        if body['channel']!='phone' or destination is None:return failure('Enter your own Indian mobile number: +91 followed by exactly 10 digits.')
        started=time.monotonic()
        result,error=start_challenge(get_db(),'phone',destination,'mobile',signup=True)
        pad_response(started)
        if error:return error
        result['message']='If SMS delivery is available, a code will arrive shortly.'
        return jsonify(result),202

    @app.post('/api/v1/auth/tester')
    def auth_tester():
        body, error = payload(('phone',))
        if error:
            return error
        phone = normalize('phone', body['phone'])
        if phone is None:
            return failure('Enter +91 followed by exactly 10 digits. Only India is enabled.')
        conn = get_db()
        if not sessions.throttle(conn, [key('tester-ip:' + (client_ip.client_ip(request)))], 20, 600):
            return failure('Please wait before trying again.', 429, 'rate_limited')
        with sessions.transaction(conn):
            suffix = ' FOR UPDATE' if db._is_postgres_connection(conn) else ''
            matches = accounts_for_phone(conn, phone)
            account = matches[0] if len(matches) == 1 else None
            if account:
                account = sessions.sql(conn, 'SELECT * FROM "Account" WHERE id=?' + suffix,
                                       (account['id'],)).fetchone()
            if account and normalize('phone', account['phone'], stored=True) != phone:
                account = None
            if not account or not account['auth_enabled'] or not sessions.tester_allowed(account['user_id']):
                return failure('OTP-free testing is not enabled for this profile. Use SMS sign-in.', 403, 'forbidden')
            # Never mark phone/email/BGV as verified. Session is revocable and
            # rejected immediately when the flag or allowlist is removed.
            result = sessions.issue_in_transaction(conn, account['user_id'], tester=True)
        return jsonify(result)

    @app.post('/api/v1/auth/verify')
    def auth_verify():
        body, error = payload(('challenge_id', 'code'))
        if error:
            return error
        result = verify_challenge(get_db(), body['challenge_id'], body['code'], 'mobile')
        if result and result.get('account_exists'):
            return failure(ACCOUNT_EXISTS, 409, 'account_exists')
        return jsonify(result) if result else failure('Code is invalid or expired. Request a new code.', 401, 'invalid_code')

    @app.post('/api/v1/auth/refresh')
    def auth_refresh():
        body, error = payload(('refresh_token',))
        if error:
            return error
        if not sessions.throttle(get_db(), [key('refresh-ip:' + (client_ip.client_ip(request)))], 60, 60):
            return failure('Please wait and try again.', 429, 'rate_limited')
        result = sessions.refresh(get_db(), body['refresh_token'])
        return jsonify(result) if result else failure('Sign in again.', 401, 'authentication_required')

    @app.post('/api/v1/auth/logout')
    def auth_logout():
        return logout_api(False)

    @app.post('/api/v1/auth/logout-all')
    def auth_logout_all():
        return logout_api(True)

    def logout_api(all_sessions):
        # These endpoints are bearer-only: a cookie cannot bypass CSRF checks.
        if request.headers.get('Authorization') is None:
            return failure('A bearer token is required.', 401, 'authentication_required')
        active = resolve(get_db)
        if not active:
            return failure('Sign in to continue.', 401, 'authentication_required')
        sessions.revoke(get_db(), active['id'], active['user_id'], all_sessions)
        return jsonify(logged_out=True)

    @app.route('/signin', methods=['GET', 'POST'])
    def signin():
        message = error = None
        challenge = session.get('login_challenge')
        if request.method == 'POST':
            if request.form.get('action') == 'password':
                result, problem = member_password.login(get_db(),request.form.get('destination'),request.form.get('password'),'web')
                if result:
                    active=resolve(get_db)
                    if active:sessions.revoke(get_db(),active['id'],active['user_id'])
                    session.clear();session['auth_token']=result['access_token'];session['user_id']=result['user_id']
                    return redirect('/dashboard')
                error='Phone number or password was not accepted, or too many attempts. Use a code to sign in.'
            elif request.form.get('action') == 'request':
                channel = request.form.get('channel')
                destination = normalize(channel, request.form.get('destination'))
                if destination is None:
                    error = 'Enter a valid email or phone number including its country code.'
                else:
                    result, failure_response = start_challenge(get_db(), channel, destination, 'web')
                    if failure_response:
                        error = 'Sign-in is unavailable or too many codes were requested. Please try later.'
                    else:
                        active = resolve(get_db)
                        if active:
                            sessions.revoke(get_db(), active['id'], active['user_id'])
                        session.clear()
                        challenge = result['challenge_id']
                        session['login_challenge'] = challenge
                        message = GENERIC_SENT
            elif request.form.get('action') == 'verify':
                result = verify_challenge(get_db(), challenge, request.form.get('code'), 'web')
                if result:
                    session.clear()
                    session['auth_token'] = result['access_token']
                    session['user_id'] = result['user_id']
                    return redirect('/dashboard')
                error = 'Code is invalid or expired. Request a new code.'
        return render_template('signin.html', challenge=challenge, message=message, error=error)
