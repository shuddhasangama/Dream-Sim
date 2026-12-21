"""Dedicated admin HTTP application. No member/admin route sharing or public signup."""
import client_ip
import launch_controls
import hmac
import os
import re
import time
import uuid
from urllib.parse import urlsplit
from flask import Flask, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException
import auth_sessions
import billing_catalog
import db
from paging import page_number
from . import reports, security

# problems/guru/signzy are owner sections with their own owner-only routes (they were missing here, so their tabs never showed).
SECTIONS = {'overview','users','sessions','checks','marketing','audit','activities','markets','waitlist','problems','guru','signzy','payments','resets','providers','rules','restaurants'}
PERMISSIONS = {'owner':SECTIONS,'support':{'overview','users','sessions','checks'},'marketing':{'marketing'}}

def payment_mode_label():
    """full-journey (admin fix 8): the header chip says the real payment mode, the same words as
    the Payments page: Test payments / Live payments / Payments off / Bypass (dev)."""
    if billing_catalog.payment_bypass():
        return 'Bypass (dev)'
    mode = os.getenv('DHASHU_BILLING_MODE', 'disabled')
    return {'test': 'Test payments', 'sandbox': 'Test payments', 'live': 'Live payments', 'live_pilot': 'Live payments'}.get(mode, 'Payments off')


def body_keys(body, keys):
    """quick-fixes bug 3: exactly these keys, except that "reason" may be left out (the server stores a default).
    A present reason must be text or null; its length is checked by admin_reason.clean (at most 1,000)."""
    return (type(body) is dict and set(body) in (set(keys), set(keys) - {'reason'})
            and (body.get('reason') is None or isinstance(body['reason'], str)))


def missing_setting(exc):
    """admin-fixes: a KeyError from a missing environment setting becomes a plain sentence naming
    the setting (never the raw "'WAITLIST_HASH_KEY'" text). Other KeyErrors get a general sentence."""
    import re
    name = exc.args[0] if exc.args and isinstance(exc.args[0], str) else ''
    if re.fullmatch(r'[A-Z][A-Z0-9_]{2,63}', name):
        return f'Set {name} on dhashu-admin. This setting is missing, so this action cannot run yet.'
    return 'A required setting is missing on dhashu-admin, so this action cannot run yet.'


def marketing_filters():
    """Marketing polish: ?days=7|30|90|all (default all) and ?city= (at most 80 characters). (False, '') if invalid."""
    raw=request.args.get('days','all'); city=request.args.get('city','').strip()
    if raw not in ('7','30','90','all') or len(city)>80:
        return False,''
    return (None if raw=='all' else int(raw)),city


def marketing_waitlist(conn, days=None, city=''):
    """admin-fixes: website (waitlist) registrations for Marketing, counts only. Read through the
    admin's own database connection (the read-only report role cannot open the encrypted waitlist)."""
    if not os.environ.get('WAITLIST_ENCRYPTION_KEY'):
        return {'unavailable': 'Set WAITLIST_ENCRYPTION_KEY on dhashu-admin to count website registrations.'}
    import waitlist_service
    try:
        return waitlist_service.marketing_counts(conn, days, city)
    except Exception:   # noqa: BLE001 - a key that cannot open the rows: say so, never the error text
        return {'unavailable': 'Website registrations cannot be read with the current WAITLIST_ENCRYPTION_KEY.'}


PROVIDER_CHECK_DEFAULT = 20


def provider_check_limit():
    """provider-limit: checks per 10 minutes on Provider status (DHASHU_PROVIDER_CHECK_LIMIT, 1-60).
    A missing or bad value falls back to 20 with one log line naming the setting; never unlimited."""
    raw = os.getenv('DHASHU_PROVIDER_CHECK_LIMIT', '').strip()
    if not raw:
        return PROVIDER_CHECK_DEFAULT
    try:
        value = int(raw)
        if 1 <= value <= 60:
            return value
    except ValueError:
        pass
    import logging
    logging.getLogger('dhashu.admin').warning('DHASHU_PROVIDER_CHECK_LIMIT must be a whole number from 1 to 60; using %d.', PROVIDER_CHECK_DEFAULT)
    return PROVIDER_CHECK_DEFAULT


def create_app():
    billing_catalog.validate_bypass()   # same bypass rule as the member service
    app = Flask(__name__)
    app.config.update(MAX_CONTENT_LENGTH=8192)
    app.json.sort_keys=False
    origin = os.getenv('ADMIN_PUBLIC_ORIGIN','').rstrip('/')
    parsed = urlsplit(origin)
    local = os.getenv('ADMIN_ALLOW_HTTP')=='1' and parsed.hostname in ('127.0.0.1','localhost') and parsed.scheme=='http'
    if parsed.path or parsed.query or parsed.fragment or not parsed.netloc or (parsed.scheme!='https' and not local):
        raise ValueError('Set ADMIN_PUBLIC_ORIGIN to the exact HTTPS origin; HTTP is restricted to explicit localhost development.')
    security.protection()  # Fail closed when the independent MFA encryption key is missing/invalid.
    if not local and not os.getenv('DATABASE_URL','').startswith(('postgres://','postgresql://')):
        raise ValueError('Production admin requires an explicit PostgreSQL DATABASE_URL.')
    cookie = 'dhashu_admin_local' if local else '__Host-dhashu_admin'
    csrf_cookie = cookie+'_csrf'

    def get_db():
        if 'admin_db' not in g:
            g.admin_db=db.get_connection(os.getenv('ADMIN_LOCAL_DB_PATH',db.DEFAULT_DB_PATH))
            import platform_settings
            platform_settings.refresh(g.admin_db)      # the live gateway / BGV switches and saved keys
        return g.admin_db

    @app.teardown_appcontext
    def close(_error):
        conn=g.pop('admin_db',None)
        if conn is not None: conn.close()

    @app.before_request
    def guard():
        if request.path=='/healthz': return None
        if request.host != parsed.netloc: return jsonify(error='Unrecognised dashboard host.'),400
        if not local and request.headers.get('X-Forwarded-Proto',request.scheme)!='https':
            return jsonify(error='HTTPS is required.'),400
        if request.method not in ('GET','HEAD','OPTIONS') and request.headers.get('Origin')!=origin:
            return jsonify(error='Request origin rejected.'),403
        if not request.path.startswith('/api/') or request.path=='/api/login': return None
        token=request.cookies.get(cookie)
        actor=security.resolve(get_db(),token)
        if not actor:
            # dec3: a session that timed out (30 min idle / 8 h absolute) or was ended says so in its own code; the
            # page maps it to "Session ended, please sign in again". Its cookies are cleared in the same answer.
            if security.ended(get_db(),token):
                response=jsonify(error='Session ended, please sign in again.',code='session_expired')
                for name in (cookie,csrf_cookie):response.delete_cookie(name,path='/',secure=not local,httponly=name==cookie,samesite='Strict')
                return response,401
            return jsonify(error='Sign in with your admin account.',code='authentication_required'),401
        g.admin=actor
        # Background status refreshes must not extend an idle owner's session.
        if request.endpoint == 'provider_transactions':
            return None
        if request.method not in ('GET','HEAD','OPTIONS'):
            value=request.headers.get('X-CSRF-Token','')
            if not value or not hmac.compare_digest(security.digest(value),actor['csrf_hash']):
                return jsonify(error='Refresh the page and try again.'),403
        with auth_sessions.transaction(get_db()):
            auth_sessions.sql(get_db(),'UPDATE "AdminSession" SET last_seen_at=? WHERE id=?',(int(time.time()),actor['id']))

    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control':'no-store','Pragma':'no-cache','X-Content-Type-Options':'nosniff',
            'X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex, nofollow, noarchive',
            'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        if not local:response.headers['Strict-Transport-Security']='max-age=31536000'
        return response

    @app.get('/healthz')
    def health():return jsonify(status='ok',service='dhashu-admin')

    @app.get('/')
    def index():return render_template('dashboard.html')

    @app.get('/favicon.ico')
    def favicon():                             # full-journey: browsers ask for it at the root
        from flask import send_from_directory
        return send_from_directory(app.static_folder, 'favicon.ico', mimetype='image/x-icon', max_age=86400)

    @app.get('/robots.txt')
    def robots():return 'User-agent: *\nDisallow: /\n',200,{'Content-Type':'text/plain'}

    @app.post('/api/login')
    def login():
        data=request.get_json(silent=True) or {}
        if type(data) is not dict:return jsonify(error='Invalid request.'),400
        values,issue=security.login(get_db(),data.get('email',''),data.get('password',''),data.get('code',''),client_ip.client_ip(request))
        if issue=='throttled':
            # admin-fixes item 10: the real wait time (same lockout rule; nothing about the account is revealed).
            minutes=max(1,-(-security.throttle_wait(get_db(),data.get('email',''),client_ip.client_ip(request))//60))
            return jsonify(error=f'Too many attempts. Try again in {minutes} minute{"s" if minutes!=1 else ""}.',code='throttled',retry_after_minutes=minutes),429
        # dec3 (owner, 3 Dec): one message for any wrong part (never says which); the page shows its own copy.
        if issue:return jsonify(error='Email, password or code is incorrect.',code='invalid_credentials'),401
        response=jsonify(ok=True)
        # dec3: session cookies (no Max-Age / Expires): they end with the browser. The server still ends the
        # session after 30 minutes idle and 8 hours in all (security.IDLE_SECONDS / ABSOLUTE_SECONDS).
        response.set_cookie(cookie,values['token'],secure=not local,httponly=True,samesite='Strict',path='/')
        response.set_cookie(csrf_cookie,values['csrf'],secure=not local,httponly=False,samesite='Strict',path='/')
        return response

    @app.get('/api/session')
    def session():return jsonify(email=g.admin['email'],role=g.admin['role'],sections=sorted(PERMISSIONS.get(g.admin['role'],set())),csrf=request.cookies.get(csrf_cookie,''),expires_at=g.admin['expires_at'],idle_seconds=security.IDLE_SECONDS,demo=local and os.getenv('ADMIN_LOCAL_DEMO')=='1',payment_bypass=billing_catalog.payment_bypass(),payment_mode=payment_mode_label())

    @app.post('/api/logout')
    def logout():
        with auth_sessions.transaction(get_db()):
            auth_sessions.sql(get_db(),'UPDATE "AdminSession" SET revoked_at=? WHERE id=?',(int(time.time()),g.admin['id']))
            security.audit(get_db(),g.admin['admin_id'],'logout')
        response=jsonify(ok=True)
        for name in (cookie,csrf_cookie):response.delete_cookie(name,path='/',secure=not local,httponly=name==cookie,samesite='Strict')
        return response

    # ---- markets-admin: City readiness (owner, 2 Dec 12:15) ----------------------------------------
    # One compact table: a row per city with members (app accounts), the six switches and the status.
    # Business rule unchanged (discovery.status / market()['ready']). Turning a city Live, pausing or
    # un-pausing needs a reason (10-300 characters); every change is audited and kept in the history
    # (who, when, city, before -> after, reason). Owner only; CSRF is checked in before_request.
    def market_view(conn, city, members):
        import discovery
        item = dict(name=city['name'], **discovery.market(conn, city['name']))
        state, needs = discovery.status(item)
        return {**item, 'status': state, 'needs': needs, 'members': members.get(city['name'], 0)}

    def market_members(conn):
        city = reports.js(conn, 'city')
        return {r['city']: int(r['members']) for r in reports.rows(conn, 'SELECT ' + city + ' AS city, COUNT(*) AS members FROM "Account" a JOIN "User" u ON u.id=a.user_id '
                'WHERE a.auth_enabled=1 GROUP BY ' + city) if r['city']}

    @app.get('/api/reports/markets')
    def discovery_markets():
        if g.admin['role']!='owner':return jsonify(error='Owner access required.'),403
        with auth_sessions.transaction(get_db()):security.audit(get_db(),g.admin['admin_id'],'report_view','markets')
        import discovery,launch_cities
        members = market_members(get_db())
        markets = [market_view(get_db(), c, members) for c in launch_cities.CITIES]
        order = {'live': 0, 'not_ready': 1, 'paused': 2}
        markets.sort(key=lambda m: (order[m['status']], -m['members'], m['name']))
        history = discovery.readiness_history(get_db())
        emails = {r['id']: r['email'] for r in reports.rows(get_db(), 'SELECT id, email FROM "AdminIdentity"')}
        for h in history:
            h['by'] = emails.get(h.pop('changed_by'), 'An administrator')
        summary = {k: sum(1 for m in markets if m['status'] == k) for k in ('live', 'not_ready', 'paused')}
        return jsonify(markets=markets, summary=summary, history=history,
                       restaurant_simulation=os.environ.get('DHASHU_RESTAURANT_MODE', 'disabled') == 'simulation',
                       rule='One row per city. Members are app accounts with sign-in on, counted once each, by the city they chose.',
                       generated_at=int(time.time()))

    @app.route('/api/markets/<code>/neighbourhoods', methods=['GET', 'POST'])
    def market_areas(code):
        import neighbourhood_catalog as areas
        import launch_cities
        from api_contract import ApiError
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        if code not in {city['code'] for city in launch_cities.CITIES}:
            return jsonify(error='Choose a known city.'), 404
        if request.method == 'GET':
            return jsonify(areas.admin_view(code, get_db()))
        try:
            return jsonify(areas.save(get_db(), g.admin['admin_id'], code, request.get_json(silent=True)))
        except ApiError as error:
            return jsonify(error=error.message), error.status
        except ValueError as error:
            return jsonify(error=str(error)), 400

    @app.post('/api/markets/readiness')
    def discovery_market_update():
        if g.admin['role']!='owner':return jsonify(error='Owner access required.'),403
        from api_contract import ApiError
        import discovery,launch_cities
        body=request.get_json(silent=True)
        if type(body) is not dict or set(body) not in ({'code','values'},{'code','values','reason'}):return jsonify(error='Provide city and readiness.'),400
        city = next((c for c in launch_cities.CITIES if c['code'] == body['code']), None)
        values = body['values']
        if city is None or type(values) is not dict or set(values) != set(discovery.READINESS_FIELDS) or any(type(v) is not bool for v in values.values()):
            return jsonify(error='Choose a known city and all readiness switches.'), 400
        reason = body.get('reason')
        before = discovery.flags(discovery.market(get_db(), city['name']))
        # quick-fixes bug 3 (owner, 2 Dec; deliberately changed from 10-300 required): optional, up to 1,000;
        # an impactful change (Live / Pause / un-pause) stores the default reason when none is given.
        import admin_reason
        try:
            if discovery.impactful(before, values) or reason is not None:
                reason = admin_reason.clean(reason, 'readiness')
        except ApiError as exc:
            return jsonify(error=exc.message, code=exc.code), 400
        try:
            discovery.configure_market(get_db(), city['code'], values, actor=g.admin['admin_id'], reason=reason)
            with auth_sessions.transaction(get_db()):security.audit(get_db(),g.admin['admin_id'],'market_readiness',str(city['code']))
        except ApiError as exc:return jsonify(error=exc.message),exc.status
        return jsonify(ok=True, market=market_view(get_db(), city, market_members(get_db())), before=before)
    # ---- end markets-admin ----------------------------------------------------------------------------

    @app.get('/api/reports/activities')
    def activity_report():
        if g.admin['role']!='owner':return jsonify(error='Owner access required.'),403
        try:page=page_number(request.args.get('page','1'))
        except ValueError:
            return jsonify(error='Invalid page.'),400
        with auth_sessions.transaction(get_db()):security.audit(get_db(),g.admin['admin_id'],'report_view','activities')
        import activity_catalog,onboarding
        result=db.fetch_page(get_db(),'ActivitySuggestion',page=page,page_size=50,
                             order_by=('updated_at','id'),descending=True)
        return jsonify(suggestions=result['rows'],page=result['page'],has_more=result['has_more'],
                       activity_options=onboarding.ACTIVITIES,generated_at=int(time.time()))

    @app.post('/api/activities/review')
    def activity_review():
        if g.admin['role']!='owner':return jsonify(error='Owner access required.'),403
        from api_contract import ApiError
        import activity_catalog
        body=request.get_json(silent=True)
        if type(body) is not dict or set(body)!={'name','canonical'}:return jsonify(error='Provide suggestion and canonical activity.'),400
        try:
            activity_catalog.review(get_db(),body['name'],body['canonical'],g.admin['admin_id'])
            with auth_sessions.transaction(get_db()):
                security.audit(get_db(),g.admin['admin_id'],'activity_alias_review',body['name'])
        except ApiError as exc:return jsonify(error=exc.message),exc.status
        return jsonify(ok=True)

    @app.get('/api/reports/<section>')
    def report(section):
        if section not in PERMISSIONS.get(g.admin['role'],set()):return jsonify(error='This section is not available for your role.'),403
        try: page=page_number(request.args.get('page','1'))
        except ValueError:return jsonify(error='Invalid page.'),400
        with auth_sessions.transaction(get_db()):security.audit(get_db(),g.admin['admin_id'],'report_view',section)
        with reports.connection() as conn:
            if section=='users':
                if request.args.get('q'):return jsonify(error='Use the private search form.'),400
                filter_name=request.args.get('filter','')
                if filter_name:
                    try:reports.cohort(conn,filter_name)
                    except ValueError:return jsonify(error='Invalid account filter.'),400
                sort=request.args.get('sort','')
                if sort and sort not in reports.USER_SORTS:return jsonify(error='Invalid sort.'),400
                value=reports.users(conn,'',page,filter_name,sort)
            elif section=='sessions':
                member=request.args.get('member','').strip(); status=request.args.get('status','').strip()
                if len(member)>128 or (status and status not in reports.SESSION_STATUSES):return jsonify(error='Invalid filter.'),400
                value=reports.sessions(conn,page,member,status)
                if g.admin['role']!='owner':
                    for row in value['rows']:row.pop('_session_id',None)      # the full id is for the owner's Revoke only
            elif section=='marketing':
                # Marketing polish: date range (7/30/90 days or all) and city, kept in the page address.
                days,city=marketing_filters()
                if days is False:return jsonify(error='Invalid filter.'),400
                value=reports.marketing(conn,page,days,city)   # perf-limit (Adithya): the city list is paged
                if page==1:value['waitlist']=marketing_waitlist(get_db(),days,city)   # admin-fixes: website registrations
            elif section=='checks':value=reports.checks(conn,request.args.get('errors')=='all')   # bgv-results: errors of the last 7 days unless 'all'
            else:value={'overview':reports.overview,'audit':reports.audit_log}[section](conn)
            # admin fix 13: counts only, through the admin's own connection (the limited reporting user
            # cannot read every table these cards count); an unreadable count shows as "—".
            if section=='overview' and g.admin['role']=='owner':value['launch']=reports.launch(get_db())
            if section=='overview':
                # admin-fixes (feature F + D): read-only health chips (no provider call) and open problem reports.
                from admin_dashboard import features
                value['health']=features.health(get_db())
                if g.admin['role']=='owner':value['open_problems']=features.open_problem_count(get_db())
        return jsonify({**value,'generated_at':int(time.time()),'timezone':'Asia/Kolkata'})

    @app.get('/api/check-records')
    def check_records():
        if 'checks' not in PERMISSIONS.get(g.admin['role'],set()):return jsonify(error='This section is not available for your role.'),403
        try:page=page_number(request.args.get('page','1'))
        except ValueError:return jsonify(error='Invalid page.'),400
        values=[request.args.get(k,'') for k in ('operation','environment','state')]
        if not 1<=page<=10000 or any(not 1<=len(v)<=100 for v in values):return jsonify(error='Invalid filter.'),400
        with auth_sessions.transaction(get_db()):security.audit(get_db(),g.admin['admin_id'],'report_view','checks')
        with reports.connection() as conn:
            try:value=reports.check_records(conn,*values,page)
            except ValueError:return jsonify(error='Invalid filter.'),400
        return jsonify({**value,'generated_at':int(time.time()),'timezone':'Asia/Kolkata'})

    @app.post('/api/search/users')
    def search_users():
        if 'users' not in PERMISSIONS.get(g.admin['role'],set()):return jsonify(error='This section is not available for your role.'),403
        body=request.get_json(silent=True) or {}
        if type(body) is not dict:return jsonify(error='Invalid search.'),400
        try:page=int(body.get('page',1))
        except (ValueError,TypeError):return jsonify(error='Invalid page.'),400
        if not 1<=page<=10000 or not isinstance(body.get('q',''),str):return jsonify(error='Invalid search.'),400
        if set(body)-{'q','page','sort','filter'}:return jsonify(error='Invalid search.'),400
        # admin-fixes: the text is checked here (128 characters, no control characters) and is never
        # logged or audited: the audit records only that a search happened.
        try:text=reports.search_text(body.get('q',''))
        except ValueError:return jsonify(error=f'Search text must be {reports.SEARCH_MAX} characters or fewer, with no control characters.'),400
        sort=body.get('sort','');filter_name=body.get('filter','')
        if not isinstance(sort,str) or (sort and sort not in reports.USER_SORTS) or not isinstance(filter_name,str) or len(filter_name)>100:
            return jsonify(error='Invalid search.'),400
        # admin-fixes (feature G): the header search and the Users page share this route: 60 a minute per admin.
        if not auth_sessions.throttle(get_db(),['admin-search:'+auth_sessions.digest(g.admin['admin_id'])],60,60):
            return jsonify(error='Too many searches. Wait a minute and try again.',code='rate_limited'),429
        with auth_sessions.transaction(get_db()):security.audit(get_db(),g.admin['admin_id'],'report_search','users')
        names=reports.name_matches(get_db(),text)   # blind-index lookup on the admin's own connection
        with reports.connection() as conn:
            if filter_name:
                try:reports.cohort(conn,filter_name)
                except ValueError:return jsonify(error='Invalid account filter.'),400
            value=reports.users(conn,text,page,filter_name,sort,names)
        return jsonify({**value,'generated_at':int(time.time()),'timezone':'Asia/Kolkata'})

    @app.get('/api/members/<user_id>')
    def member_detail(user_id):
        # full-journey (admin fix 12): owner/support, read-only, masked, audited.
        if 'users' not in PERMISSIONS.get(g.admin['role'], set()):
            return jsonify(error='This section is not available for your role.'), 403
        if not 1 <= len(user_id) <= 128:
            return jsonify(error='Invalid member.'), 400
        with reports.connection() as conn:
            value = reports.member_detail(conn, user_id)
        if value is None:
            return jsonify(error='Member not found.'), 404
        # push 6d: "Push: on (Android) / off (reason)". PushDevice is read on the admin's own connection
        # (the read-only report role has no access to it); platforms and a reason only, never a token.
        try:
            import push_service
            value['account']['push'] = push_service.admin_line(get_db(), user_id)
        except Exception:   # noqa: BLE001 - the member page still opens
            value['account']['push'] = 'unknown (could not be read)'
        try:
            import avatar_service
            value['avatar'] = avatar_service.wait_status(get_db(), user_id)
        except Exception:   # noqa: BLE001 - the member page still opens, without the avatar control
            value['avatar'] = None
        try:   # Fix 3: a payment stuck at "Confirming your payment" (owner/support can clear it)
            import admin_payments
            value['stuck_payments'] = admin_payments.stuck(get_db(), user_id)
        except Exception:   # noqa: BLE001 - the member page still opens, without the control
            value['stuck_payments'] = None
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'member_detail_view', 'users')
        return jsonify({**value, 'generated_at': int(time.time())})

    @app.post('/api/user-summary')
    def user_summary():
        if 'users' not in PERMISSIONS.get(g.admin['role'],set()):return jsonify(error='This section is not available for your role.'),403
        body=request.get_json(silent=True) or {}
        uid=body.get('user_id') if isinstance(body,dict) else None
        if not isinstance(uid,str) or not 1<=len(uid)<=128:return jsonify(error='Invalid account reference.'),400
        with auth_sessions.transaction(get_db()):security.audit(get_db(),g.admin['admin_id'],'user_summary_view','users')
        with reports.connection() as conn:value=reports.user_summary(conn,uid)
        if value is None:return jsonify(error='Account not found.'),404
        return jsonify({**value,'can_lock':g.admin['role']=='owner','generated_at':int(time.time()),'timezone':'Asia/Kolkata'})

    def member_lock_change(action):
        # feat-lock: owner only, reason required, revokes sessions on lock, audited.
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        import member_lock
        body = request.get_json(silent=True)
        if not body_keys(body, {'user_id', 'reason'}) or not isinstance(body['user_id'], str) or not 1 <= len(body['user_id']) <= 128:
            return jsonify(error='Choose the member. A reason is optional (up to 1,000 characters).'), 400
        try:
            (member_lock.lock if action == 'lock' else member_lock.unlock)(get_db(), body['user_id'], g.admin['admin_id'], body.get('reason'))
        except KeyError as exc:      # admin-fixes: a missing setting, not "not found"
            return jsonify(error=missing_setting(exc)), 503
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'member_' + action, 'users')
        return jsonify(ok=True, locked=action == 'lock')

    @app.get('/api/reports/deletions')
    def pending_deletions():
        # feat-delete: owner only, audited; ids and dates only.
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        try:page=page_number(request.args.get('page','1'))
        except ValueError:
            return jsonify(error='Invalid page.'),400
        rows = auth_sessions.sql(get_db(), '''SELECT user_id, deletion_requested_at, deletion_due_at FROM "Account"
            WHERE deletion_due_at IS NOT NULL ORDER BY deletion_due_at,user_id LIMIT ? OFFSET ?''',
            (51,(page-1)*50)).fetchall()
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'deletions')
        return jsonify(rows=[{'user_id': r['user_id'], 'requested_at': r['deletion_requested_at'], 'due_at': r['deletion_due_at']} for r in rows[:50]],
                       page=page,has_more=len(rows)>50,generated_at=int(time.time()))

    @app.post('/api/deleted-contacts/lookup')
    def deleted_contact_lookup():
        # Client answer 7: owner only, audited. The contact is typed in and hashed; it is
        # never stored, logged or echoed back. Answers only "left before, and how".
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        body = request.get_json(silent=True)
        if type(body) is not dict or set(body) != {'contact'} or not isinstance(body['contact'], str):
            return jsonify(error='Provide one phone number or email.'), 400
        import account_deletion
        if not account_deletion.lookup_hashes(body['contact']):
            return jsonify(error='Enter a full phone number (+91...) or email address.'), 400
        rows = account_deletion.find_deleted_contact(get_db(), body['contact'])
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'deleted_contact_lookup', 'deletions')
        return jsonify(found=bool(rows), records=rows, generated_at=int(time.time()))

    # guru-batch F + Part 5: Guru reply ratings (counts per topic, no text) and the
    # owner's "Test Guru AI". Owner only; every view and test is audited.
    @app.get('/api/reports/guru')
    def guru_report():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        import guru_extras, guru_provider
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'guru')
        import pay_service, billing_catalog as catalog_
        testers = len(pay_service.guru_testers({'DHASHU_GURU_TESTERS': os.environ.get('DHASHU_GURU_TESTERS', '')})) if catalog_.mode() == 'test' else 0   # guru-testers: test billing only
        return jsonify(guided=launch_controls.GUIDED_GURU, rows=guru_extras.feedback_summary(get_db()),
                       ai_configured=not launch_controls.GUIDED_GURU and guru_provider.available(),
                       model=os.environ.get('DHASHU_GURU_MODEL') or None, guru_testers=testers, billing_mode=catalog_.mode(),
                       generated_at=int(time.time()))

    # ── guru-admin (owner, 2 Dec 12:11) ─────────────────────────────────────────────────────
    # Admin › Guru: subscriptions status (from the last cached Provider status check: no paid call on
    # load), counts-only usage, subscribers, members with Guru access, free-access gifts and the
    # Paid / Free switch. Owner only for every read and write; every write audited (refusals too).
    GURU_UID = r'[A-Za-z0-9_\-]{1,128}'

    def guru_owner():
        return None if g.admin['role'] == 'owner' else (jsonify(error='Owner access required.'), 403)

    def guru_write(kind, run):
        from api_contract import ApiError
        try:
            if launch_controls.GUIDED_GURU:
                raise ApiError('guru_disabled', 'Guided Guru is free. Paid mode and gifts are disabled.', 409)
            result = run()
        except ApiError as exc:
            with auth_sessions.transaction(get_db()):
                security.audit(get_db(), g.admin['admin_id'], kind + '_refused', 'guru')
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], kind, 'guru')
        return jsonify(result)

    @app.get('/api/guru/admin')
    def guru_admin_page():
        if guru_owner(): return guru_owner()
        import re
        import guru_admin
        query = request.args.get('q', '')
        try:
            page = max(1, min(200, int(request.args.get('page', '1'))))
        except ValueError:
            return jsonify(error='Invalid page.'), 400
        if len(query) > 64 or (query and not re.fullmatch(r'[A-Za-z0-9_\- ]+', query)):
            return jsonify(error='Search by member id (letters, digits, _ and -).'), 400
        if not launch_controls.GUIDED_GURU:
            guru_admin.sweep_ended(get_db())
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'guru_admin')
        if launch_controls.GUIDED_GURU:
            return jsonify(guided=True, mode='free_for_all', active_subscribers=guru_admin.active_subscribers(get_db()),
                           generated_at=int(time.time()))
        return jsonify(status=guru_admin.status_strip(get_db()), mode=guru_admin.access_mode(get_db()),
                       mode_history=guru_admin.mode_history(get_db()), active_subscribers=guru_admin.active_subscribers(get_db()),
                       usage=guru_admin.usage(get_db()), subscribers=guru_admin.subscribers(get_db()),
                       members=guru_admin.members(get_db(), query.strip(), page), max_days=guru_admin.MAX_DAYS,
                       default_days=guru_admin.DEFAULT_DAYS, price_label='₹199/month', generated_at=int(time.time()))

    @app.get('/api/guru/members/<uid>/access')
    def guru_member_access(uid):
        if guru_owner(): return guru_owner()
        import re
        import guru_admin
        if not re.fullmatch(GURU_UID, uid):
            return jsonify(error='Invalid account reference.'), 400
        if launch_controls.GUIDED_GURU:
            return jsonify(guided=True, user_id=uid, free_access=True, ends_at=None, since=None, generated_at=int(time.time()))
        gift = guru_admin.active_grant(get_db(), uid)
        return jsonify(user_id=uid, free_access=bool(gift), ends_at=gift['ends_at'] if gift else None,
                       since=gift['starts_at'] if gift else None, generated_at=int(time.time()))

    @app.post('/api/guru/status/check')
    def guru_status_check():
        if owner_only(): return owner_only()
        return jsonify(error='Choose a pending transaction in Provider status.'), 409

    @app.post('/api/guru/mode')
    def guru_mode():
        if guru_owner(): return guru_owner()
        import guru_admin
        body = request.get_json(silent=True)
        if not body_keys(body, {'mode', 'reason'}) or body['mode'] not in guru_admin.MODES:
            return jsonify(error='Choose Paid or Free for everyone. A reason is optional (up to 1,000 characters).'), 400
        return guru_write('guru_mode_' + body['mode'], lambda: guru_admin.set_mode(get_db(), body['mode'], body.get('reason'), g.admin['admin_id']))

    @app.post('/api/guru/grants')
    def guru_grant():
        if guru_owner(): return guru_owner()
        import re
        import guru_admin
        body = request.get_json(silent=True)
        if (type(body) is not dict or 'user_id' not in body or set(body) - {'user_id', 'reason', 'days', 'until_removed'}
                or not isinstance(body['user_id'], str) or not re.fullmatch(GURU_UID, body['user_id']) or not (body.get('reason') is None or isinstance(body['reason'], str))
                or type(body.get('until_removed', False)) is not bool or ('days' in body and type(body['days']) is not int)):
            return jsonify(error='Choose the member and the end date. A reason is optional (up to 1,000 characters).'), 400
        return guru_write('guru_free_access_given', lambda: guru_admin.grant(
            get_db(), body['user_id'], g.admin['admin_id'], body.get('reason'), body.get('days', guru_admin.DEFAULT_DAYS),
            body.get('until_removed', False), is_owner=g.admin['role'] == 'owner'))

    @app.post('/api/guru/grants/revoke')
    def guru_revoke():
        if guru_owner(): return guru_owner()
        import re
        import guru_admin
        body = request.get_json(silent=True)
        if not body_keys(body, {'user_id', 'reason'}) or not isinstance(body['user_id'], str) or not re.fullmatch(GURU_UID, body['user_id']):
            return jsonify(error='Choose the member. A reason is optional (up to 1,000 characters).'), 400
        return guru_write('guru_free_access_removed', lambda: guru_admin.revoke(get_db(), body['user_id'], g.admin['admin_id'], body.get('reason')))

    @app.get('/api/guru/members/export')
    def guru_members_export():
        if guru_owner(): return guru_owner()
        if not auth_sessions.throttle(get_db(), ['admin-export:' + auth_sessions.digest(g.admin['admin_id'])], 5, 600):
            return jsonify(error='Five exports per 10 minutes. Try again shortly.', code='rate_limited'), 429
        import guru_admin
        from admin_dashboard import features
        rows = []
        for page in range(1, 41):                           # at most 2,000 rows
            value = guru_admin.members(get_db(), '', page)
            rows.extend(value['rows'])
            if not value['has_more']: break
        for r in rows:
            r['access'] = r['access_label']
            r['phone'] = r['phone'] or ''
        headers = ['user_id', 'phone', 'access', 'status', 'ends_at', 'last_used_at', 'messages']
        body = features.to_csv(headers, rows)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], f'export_guru_members rows={len(rows)}', 'exports')
        response = app.response_class(body.encode('utf-8'), mimetype='text/csv')
        response.headers['Content-Disposition'] = f'attachment; filename="{features.export_name("guru-members")}"'
        response.headers['Cache-Control'] = 'no-store'
        return response
    # ── end guru-admin ──────────────────────────────────────────────────────────────────────

    # speed-verify add-on 5: Signzy provider pauses (code, timing, automatic re-check state).
    # Owner only, audited. No tokens or provider bodies: ids are credential hashes, not returned.
    @app.get('/api/reports/signzy')
    def signzy_report():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        import signzy_guard
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'signzy')
        return jsonify(rows=signzy_guard.status(get_db()), backoff_minutes=[b // 60 for b in signzy_guard.BACKOFF],
                       calls_today=signzy_guard.calls_today(get_db()), can_resume=True,   # dec3 (A1/A2): owner only here
                       generated_at=int(time.time()))

    # dec3 phone fixes (owner, 3 Dec, A1): "Resume now" on an ACTIVE pause. Owner only, CSRF-checked
    # (before_request), a short non-personal reason (1-200 characters), audited (who/when in AdminAudit, why kept
    # as the pause's resume reason). Runs signzy_guard.resume(), the same call as signzy_guard_admin.py.
    PAUSE_REASON_PERSONAL = re.compile(r'@|\d{6,}|https?://', re.I)

    @app.post('/api/signzy/resume')
    def signzy_resume():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        body = request.get_json(silent=True)
        if type(body) is not dict or set(body) != {'environment', 'operation', 'reason'} or not all(isinstance(body[k], str) for k in body):
            return jsonify(error='Choose the pause and give a short reason.'), 400
        reason = ' '.join(body['reason'].split())
        if not 1 <= len(reason) <= 200 or PAUSE_REASON_PERSONAL.search(reason):
            return jsonify(error='Write a short reason (1–200 characters) without personal details.', code='validation_error'), 400
        if not auth_sessions.throttle(get_db(), ['admin-signzy-resume:' + auth_sessions.digest(g.admin['admin_id'])], 10, 600):
            return jsonify(error='Please wait a few minutes before resuming again.'), 429
        import signzy_guard
        changed = signzy_guard.resume_scope(get_db(), body['environment'], body['operation'], 'Resumed by the owner: ' + reason)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'signzy_resume' if changed else 'signzy_resume_refused', 'signzy')
        if not changed:
            return jsonify(error='This pause is not active any more. Refresh the page.', code='state_conflict'), 409
        return jsonify(ok=True, resumed=changed, rows=signzy_guard.status(get_db()))

    # payments-verify A5: Admin › Payments. Owner only; every view and refund audited.
    # Opaque member ids; never card data, keys or provider text.
    def owner_only():
        return None if g.admin['role'] == 'owner' else (jsonify(error='Owner access required.'), 403)

    def api_error(exc):
        return jsonify(error=exc.message, code=exc.code), exc.status

    @app.get('/api/reports/restaurants')
    def restaurants_report():
        if owner_only(): return owner_only()
        import manual_restaurants
        value = manual_restaurants.report(get_db())
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'restaurants')
        return jsonify(value)

    @app.post('/api/restaurants/<action>')
    def restaurants_write(action):
        if owner_only(): return owner_only()
        import manual_restaurants
        from api_contract import ApiError
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(error='Supply a booking form.'), 400
        handlers = {'rules': manual_restaurants.save_rules, 'slot': manual_restaurants.save_slot,
                    'confirm': manual_restaurants.confirm_reservation}
        if action not in handlers:
            return jsonify(error='Unknown booking action.'), 404
        try:
            handlers[action](get_db(), g.admin['admin_id'], body)
        except ApiError as exc:
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'restaurant_' + action, 'restaurants')
        return jsonify(manual_restaurants.report(get_db()))

    PAYMENT_FILTERS = ('status', 'product', 'mode', 'provider', 'from', 'to')

    @app.post('/api/payments/search')
    def payments_search():
        # The same list for one member (id, phone, email or full name). A POST, so the text is never in an
        # address or a log; the audit records only that a search happened.
        if owner_only(): return owner_only()
        import admin_payments
        from api_contract import ApiError
        body = request.get_json(silent=True)
        if type(body) is not dict or set(body) - {*PAYMENT_FILTERS, 'q'} or any(not isinstance(v, str) for v in body.values()):
            return jsonify(error='Invalid search.'), 400
        if not auth_sessions.throttle(get_db(), ['admin-search:' + auth_sessions.digest(g.admin['admin_id'])], 60, 60):
            return jsonify(error='Too many searches. Wait a minute and try again.', code='rate_limited'), 429
        try:
            text = reports.search_text(body.get('q', ''))
            filters = {k: body[k] for k in PAYMENT_FILTERS if body.get(k)}
            if text:
                names = reports.name_matches(get_db(), text)
                filters['members'] = {r['user_id'] for r in reports.users(get_db(), text, 1, '', '', names)['rows']}
            result = admin_payments.listing(get_db(), filters)
        except ValueError:
            return jsonify(error='Invalid search.'), 400
        except ApiError as exc:
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_search', 'payments')
        return jsonify({**result, 'generated_at': int(time.time())})

    @app.get('/api/reports/payments')
    def payments_report():
        if owner_only(): return owner_only()
        import admin_payments
        from api_contract import ApiError
        filters = {k: request.args[k] for k in PAYMENT_FILTERS if request.args.get(k)}
        try:
            result = admin_payments.listing(get_db(), filters)
        except ApiError as exc:
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'payments')
        return jsonify({**result, 'generated_at': int(time.time())})

    # admin-fixes: the member's receipt for one payment. Owner only, audited, masked payment id.
    @app.post('/api/payments/receipt/<purchase_id>/printed')
    def payment_receipt_printed(purchase_id):
        # Payments polish: the owner printed / saved a receipt as PDF (the browser does it). Audited, nothing else.
        if owner_only(): return owner_only()
        import admin_payments
        from api_contract import ApiError
        try:
            admin_payments.receipt(get_db(), purchase_id)
        except ApiError as exc:
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'payment_receipt_print', 'payments')
        return jsonify(ok=True)

    @app.get('/api/payments/receipt/<purchase_id>')
    def payments_receipt(purchase_id):
        if owner_only(): return owner_only()
        import admin_payments
        from api_contract import ApiError
        try:
            result = admin_payments.receipt(get_db(), purchase_id)
        except ApiError as exc:
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'payment_receipt_view', 'payments')
        return jsonify(result)

    @app.post('/api/payments/refund')
    def payments_refund():
        if owner_only(): return owner_only()
        body = request.get_json(silent=True)
        if not body_keys(body, {'purchase_id', 'reason'}):
            # full-control: 'amount' (paise, a partial refund) and 'request_id' (the same refund if it is sent twice) are optional
            extra = {k: body[k] for k in ('amount', 'request_id') if type(body) is dict and k in body}
            if not extra or not body_keys({k: v for k, v in body.items() if k not in extra}, {'purchase_id', 'reason'}):
                return jsonify(error='Choose a payment. A reason is optional (up to 1,000 characters).'), 400
        if not auth_sessions.throttle(get_db(), ['admin-refund:' + auth_sessions.digest(g.admin['admin_id'])], 10, 600):
            return jsonify(error='Please wait a few minutes before refunding again.'), 429
        import admin_payments
        from api_contract import ApiError
        try:
            result = admin_payments.refund(get_db(), body['purchase_id'], body.get('reason'), g.admin['admin_id'], body.get('amount'), body.get('request_id'))
        except ApiError as exc:
            with auth_sessions.transaction(get_db()):
                security.audit(get_db(), g.admin['admin_id'], 'payment_refund_refused', 'payments')
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'payment_refund', 'payments')
        return jsonify(result)

    # payments-verify B6: "Reset this step" for verification stuck as outcome unknown / stalled.
    @app.get('/api/reports/resets')
    def resets_report():
        if owner_only(): return owner_only()
        import verification_reset
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'resets')
        return jsonify(rows=verification_reset.candidates(get_db()), history=verification_reset.history(get_db()),
                       generated_at=int(time.time()))

    @app.post('/api/verification/reset')
    def verification_reset_route():
        if owner_only(): return owner_only()
        body = request.get_json(silent=True)
        if not body_keys(body, {'user_id', 'step', 'reason', 'provider_checked'}) or not isinstance(body['user_id'], str) or not 1 <= len(body['user_id']) <= 128:
            return jsonify(error='Choose the member and step and confirm the provider check. A reason is optional (up to 1,000 characters).'), 400
        import verification_reset
        from api_contract import ApiError
        try:
            result = verification_reset.reset(get_db(), g.admin['admin_id'], body['user_id'], body['step'], body.get('reason'), body['provider_checked'])
        except ApiError as exc:
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'verification_reset_' + body['step'], 'resets')
        return jsonify(result)

    # bgv-results (2 Dec): background checks for one member, with the owner's Re-check result and
    # Satisfied / Not satisfied / Waive. Plain states and next steps only; never provider bodies or
    # documents. Viewing follows the Verification & errors permission; every action is owner only,
    # CSRF-checked (before_request), needs a 10-300 character reason and is audited (also refusals).
    UID_RE = r'[A-Za-z0-9_\-]{1,128}'
    BGV_ACTION_LIMIT = (30, 600)   # owner review actions per admin per 10 minutes

    def bgv_member(uid):
        import bgv_repair
        value = bgv_repair.member_checks(get_db(), uid)
        return {**value, 'can_act': g.admin['role'] == 'owner'}

    @app.get('/api/verification/member/<uid>')
    def verification_member(uid):
        import re
        from api_contract import ApiError
        if 'checks' not in PERMISSIONS.get(g.admin['role'], set()):
            return jsonify(error='This section is not available for your role.'), 403
        if not re.fullmatch(UID_RE, uid):
            return jsonify(error='Invalid account reference.'), 400
        try:
            value = bgv_member(uid)
        except ApiError as exc:
            return api_error(exc)
        except KeyError as exc:
            return jsonify(error=missing_setting(exc), code='setting_missing'), 503
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'bgv_member_view', 'checks')
        return jsonify({**value, 'generated_at': int(time.time())})

    # bgv-results "Verification page": who needs the team, in plain words, with the owner's buttons
    # (and a Reset only where verification_reset allows it). Members, not provider operations.
    @app.get('/api/verification/board')
    def verification_board():
        import bgv_repair
        if 'checks' not in PERMISSIONS.get(g.admin['role'], set()):
            return jsonify(error='This section is not available for your role.'), 403
        try:
            value = bgv_repair.board(get_db(), can_act=g.admin['role'] == 'owner')
        except KeyError as exc:
            return jsonify(error=missing_setting(exc), code='setting_missing'), 503
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'bgv_board_view', 'checks')
        return jsonify({**value, 'generated_at': int(time.time())})

    # ---- quick-fixes item 15: Verification rules (owner only) ------------------------------------------------
    # Which background checks are required / optional / off and auto / manual review, plus final human approval.
    # Every write: owner only, CSRF (before_request), a FRESH admin TOTP code (replay-guarded like sign-in), an
    # optional reason (default stored, at most 1,000), the live-mode guard (typed CONFIRM before Court/FIR become
    # optional or off while Signzy production or live billing is on), a rate limit, and an Access audit entry.
    # Policy rows are never deleted; any version can be restored with the same confirmations.
    RULES_WRITE_LIMIT = (10, 600)

    def fresh_totp(code):
        """True when `code` is a current, unused TOTP code for the signed-in admin (and burns it)."""
        if not isinstance(code, str) or len(code) != 6 or not code.isdigit():
            return False
        with auth_sessions.transaction(get_db()):
            suffix = ' FOR UPDATE' if db._is_postgres_connection(get_db()) else ''
            row = auth_sessions.sql(get_db(), 'SELECT id, protected_totp, last_totp_counter FROM "AdminIdentity" WHERE id=?' + suffix, (g.admin['admin_id'],)).fetchone()
            if not row:
                return False
            secret = security.protection().decrypt(row['protected_totp'].encode()).decode()
            counter = security.counter_for(secret, code)
            if counter is None or counter <= row['last_totp_counter']:
                return False
            auth_sessions.sql(get_db(), 'UPDATE "AdminIdentity" SET last_totp_counter=? WHERE id=?', (counter, row['id']))
        return True

    from . import payment_routes
    payment_routes.register(app, get_db, owner_only, fresh_totp)

    # Owner switch: block screenshots / screen recording in the member app (default on). Audited,
    # rate-limited, needs a fresh authenticator code to change, like the other live switches.
    @app.get('/api/settings/screen-protection')
    def screen_protection_view():
        if owner_only(): return owner_only()
        import screen_protection
        value = screen_protection.view(get_db())
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'screen_protection_view', 'payments')
        return jsonify({**value, 'generated_at': int(time.time())})

    @app.post('/api/settings/screen-protection')
    def screen_protection_change():
        if owner_only(): return owner_only()
        import admin_reason
        import screen_protection
        from api_contract import ApiError
        body = request.get_json(silent=True)
        if type(body) is not dict or not {'enabled', 'code'} <= set(body) or set(body) - {'enabled', 'code', 'reason'}:
            return jsonify(error='Choose on or off and enter your authenticator code.', code='validation_error'), 400
        def audit(action):
            with auth_sessions.transaction(get_db()):
                security.audit(get_db(), g.admin['admin_id'], action, 'payments')
        if not auth_sessions.throttle(get_db(), ['admin-screen-protection:' + auth_sessions.digest(g.admin['admin_id'])], 20, 600):
            return jsonify(error='Too many changes in a short time. Wait a few minutes.', code='rate_limited'), 429
        if not fresh_totp(body.get('code')):
            audit('screen_protection_changed_refused')
            return jsonify(error='Enter a current 6-digit code from your authenticator app. Each code works once.', code='totp_required'), 403
        try:
            result = screen_protection.set_enabled(get_db(), body['enabled'],
                admin_reason.clean(body.get('reason'), 'screen_protection'), g.admin['admin_id'])
        except ApiError as exc:
            audit('screen_protection_changed_refused')
            return jsonify(error=exc.message, code=exc.code), exc.status
        audit('screen_protection_changed')
        return jsonify({**result, 'ok': True})

    def rules_payload():
        import verification_rules as vr
        conn = get_db()
        active = vr.current(conn)
        emails = {r['id']: r['email'] for r in auth_sessions.sql(conn, 'SELECT id, email FROM "AdminIdentity"').fetchall()}
        history = vr.history(conn, active['environment'])
        for h in history:
            h['created_by'] = emails.get(h['created_by'], 'an administrator')
        steps = [{'key': k, 'label': v['label'], 'what': v['what'], 'cost': v['cost'], 'reviewable': True,
                  'requirements': list(vr.REQUIREMENTS), 'scopes': list(vr.SCOPES) if k == 'employment' else None} for k, v in vr.STEPS.items()]
        if not vr.employment_enabled():
            # DHASHU_EMPLOYMENT_CHECK_ENABLED is off: the employment card is locked and its saved setting is ignored.
            for step in steps:
                if step['key'] == 'employment':
                    step.update(switched_off=True, reviewable=False, cost=None,
                                what='Switched off on the server (DHASHU_EMPLOYMENT_CHECK_ENABLED). Not requested, queued, shown or required.')
        return {'environment': active['environment'], 'live': active['environment'] == 'live', 'version': active['version'],
                'rules': active['rules'], 'defaults': vr.DEFAULTS, 'steps': steps, 'fixed': vr.FIXED,
                'changed_at': active['created_at'], 'changed_by': emails.get(active['created_by']) if active['created_by'] else None,
                'history': history, 'employment_check_enabled': vr.employment_enabled(), 'generated_at': int(time.time())}

    @app.get('/api/reports/rules')
    def rules_report():
        if owner_only(): return owner_only()
        value = rules_payload()
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'rules')
        return jsonify(value)

    def live_guard(new_rules, confirm):
        """Court/FIR made optional or off while live: the owner must also type CONFIRM."""
        import verification_rules as vr
        if vr.environment() != 'live':
            return None
        old = vr.current(get_db())['rules']
        weakened = [vr.STEPS[k]['label'] for k in ('court', 'fir')
                    if old[k]['requirement'] == 'required' and new_rules[k]['requirement'] != 'required']
        if weakened and confirm != 'CONFIRM':
            return jsonify(error=f'Live mode: type CONFIRM to make {" and ".join(weakened)} optional or off.', code='confirm_required'), 400
        return None

    @app.post('/api/verification/rules/preview')
    def rules_preview():
        if owner_only(): return owner_only()
        import verification_rules as vr
        from api_contract import ApiError
        body = request.get_json(silent=True)
        if type(body) is not dict or set(body) != {'rules'}:
            return jsonify(error='Send the rules to preview.'), 400
        if not auth_sessions.throttle(get_db(), ['admin-rules-preview:' + auth_sessions.digest(g.admin['admin_id'])], 30, 600):
            return jsonify(error='Too many previews in a short time. Wait a few minutes.', code='rate_limited'), 429
        try:
            new = vr.validate(body['rules'])
            result = vr.impact(get_db(), new)
        except ApiError as exc:
            return jsonify(error=exc.message, code=exc.code), exc.status
        result.pop('_verify_ids', None)
        return jsonify({**result, 'diff': vr.diff(vr.current(get_db())['rules'], new)})

    def rules_write(kind, new_rules_of, body, keys, declared=False):
        import admin_reason
        import verification_rules as vr
        from api_contract import ApiError
        if owner_only(): return owner_only()
        if not body_keys(body, keys | {'reason'}) and not body_keys(body, keys | {'reason', 'confirm'}):
            return jsonify(error='Send the change, your authenticator code and (optionally) a reason.'), 400
        if not auth_sessions.throttle(get_db(), ['admin-rules-write:' + auth_sessions.digest(g.admin['admin_id'])], *RULES_WRITE_LIMIT):
            return jsonify(error='Too many rule changes in a short time. Wait a few minutes.', code='rate_limited'), 429
        try:
            reason = admin_reason.clean(body.get('reason'), 'rules')
            if declared:
                # quick-fixes item 19: every setting explicit, and nothing changes that the owner did not touch.
                new = vr.validate_complete(new_rules_of(body))
                vr.check_declared(vr.current(get_db())['rules'], new, body.get('changes'))
            else:
                new = vr.validate(new_rules_of(body))
        except ApiError as exc:
            with auth_sessions.transaction(get_db()):
                security.audit(get_db(), g.admin['admin_id'], 'verification_rules_refused', 'rules')
            return jsonify(error=exc.message, code=exc.code), exc.status
        if not fresh_totp(body.get('code')):
            with auth_sessions.transaction(get_db()):
                security.audit(get_db(), g.admin['admin_id'], 'verification_rules_refused', 'rules')
            return jsonify(error='Enter a current 6-digit code from your authenticator app.', code='totp_required'), 403
        guard = live_guard(new, body.get('confirm'))
        if guard:
            return guard
        try:
            preview = vr.impact(get_db(), new)
            preview.pop('_verify_ids', None)
            saved = vr.save(get_db(), new, g.admin['admin_id'], reason, impact=preview)
        except ApiError as exc:
            return jsonify(error=exc.message, code=exc.code), exc.status
        applied = vr.apply_change(get_db())
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], kind, 'rules')
        return jsonify({**saved, 'impact': preview, 'applied': applied})

    @app.post('/api/verification/rules')
    def rules_save():
        body = request.get_json(silent=True)
        return rules_write('verification_rules_saved', lambda b: b['rules'], body, {'rules', 'code', 'changes'}, declared=True)

    @app.post('/api/verification/rules/restore')
    def rules_restore():
        import verification_rules as vr
        body = request.get_json(silent=True)
        if isinstance(body, dict) and type(body.get('version')) is not int:
            return jsonify(error='Choose a version to restore.'), 400
        return rules_write('verification_rules_restored', lambda b: vr.version_rules(get_db(), b['version']), body, {'version', 'code'})

    @app.post('/api/verification/approve')
    def verification_approve():
        import bgv_repair
        body = request.get_json(silent=True)
        return bgv_action('final_approval_given', lambda: bgv_repair.approve(get_db(), body['user_id'], body.get('reason'), g.admin['admin_id']),
                          body, {'user_id', 'reason'})
    # ---- end quick-fixes item 15 --------------------------------------------------------------------------------

    def bgv_action(kind, run, body, keys):
        import re
        from api_contract import ApiError
        if owner_only():
            return owner_only()
        if not body_keys(body, keys) or not all(isinstance(body[k], str) for k in keys - {'reason'}) or not re.fullmatch(UID_RE, body['user_id']):
            return jsonify(error='Choose the member and check. A reason is optional (up to 1,000 characters).'), 400
        if not auth_sessions.throttle(get_db(), ['admin-bgv-action:' + auth_sessions.digest(g.admin['admin_id'])], *BGV_ACTION_LIMIT):
            return jsonify(error='Too many review actions in a short time. Wait a few minutes and try again.', code='rate_limited'), 429
        try:
            result = run()
        except ApiError as exc:
            with auth_sessions.transaction(get_db()):
                security.audit(get_db(), g.admin['admin_id'], kind + '_refused', 'checks')
            return api_error(exc)
        except KeyError as exc:
            return jsonify(error=missing_setting(exc), code='setting_missing'), 503
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], kind, 'checks')
        return jsonify(result)

    @app.post('/api/verification/recheck')
    def verification_recheck():
        import bgv_repair
        body = request.get_json(silent=True)
        return bgv_action('bgv_result_recheck', lambda: bgv_repair.recheck_result(get_db(), body['user_id'], body['request_id'], body.get('reason')),
                          body, {'user_id', 'request_id', 'reason'})

    @app.post('/api/verification/review')
    def verification_review():
        import bgv_repair
        body = request.get_json(silent=True)
        return bgv_action('bgv_review_' + (body.get('decision', '') if isinstance(body, dict) and body.get('decision') in bgv_repair.DECISIONS else 'invalid'),
                          lambda: bgv_repair.review_check(get_db(), body['user_id'], body['check'], body['decision'], body.get('reason'), g.admin['admin_id']),
                          body, {'user_id', 'check', 'decision', 'reason'})

    @app.post('/api/guru/test-ai')
    def guru_test_ai():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        if launch_controls.GUIDED_GURU:
            return jsonify(error='Guided Guru uses prewritten answers. AI testing is disabled.'), 409
        if not auth_sessions.throttle(get_db(), ['admin-guru-test:' + auth_sessions.digest(g.admin['admin_id'])], 5, 600):
            return jsonify(error='Please wait a few minutes before testing again.'), 429
        import guru_provider
        result = guru_provider.diagnose()     # one fixed prompt; never the key, never member text
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'guru_ai_test_' + result['result'], 'guru')
        return jsonify(result)

    # full-journey: Provider status. Owner only; a live check runs only on "Check now"; each run
    # audited with its result. Never a key, never member data.
    # provider-limit (owner, 2 Dec): DHASHU_PROVIDER_CHECK_LIMIT checks per 10 minutes per admin account
    # (default 20, allowed 1-60), shared by every check and test button. The paid avatar test image keeps
    # its own stricter limit (AVATAR_TEST_LIMIT), as the Guru AI test does (5 per 10 minutes).
    PROVIDER_WINDOW = 600
    AVATAR_TEST_LIMIT = (5, 600)

    def provider_refusal(key, limit, window, what):
        row = auth_sessions.sql(get_db(), 'SELECT expires_at FROM "AuthThrottle" WHERE id = ?', (key,)).fetchone()
        minutes = max(1, -(-(int(row['expires_at']) - int(auth_sessions.now())) // 60)) if row else window // 60
        return jsonify(error=f'Limit reached: {limit} {what} per {window // 60} minutes. Try again in {minutes} minute{"s" if minutes != 1 else ""}.',
                       code='rate_limited', retry_after_minutes=minutes), 429

    def provider_gate(kind):
        if owner_only(): return owner_only()
        limit = provider_check_limit()
        key = 'admin-provider-check:' + auth_sessions.digest(g.admin['admin_id'])
        if not auth_sessions.throttle(get_db(), [key], limit, PROVIDER_WINDOW):
            return provider_refusal(key, limit, PROVIDER_WINDOW, 'checks')
        if kind == 'avatar':
            key = 'admin-provider-avatar:' + auth_sessions.digest(g.admin['admin_id'])
            if not auth_sessions.throttle(get_db(), [key], *AVATAR_TEST_LIMIT):
                return provider_refusal(key, AVATAR_TEST_LIMIT[0], AVATAR_TEST_LIMIT[1], 'test images (they cost money)')
        return None

    @app.get('/api/reports/providers')
    def providers_report():
        if owner_only(): return owner_only()
        import provider_status
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'providers')
        return jsonify(providers=list(provider_status.CHECKS), owner_member_set=bool(os.getenv('DHASHU_OWNER_MEMBER_ID')),
                       check_limit=provider_check_limit(), check_window_minutes=PROVIDER_WINDOW // 60,
                       avatar_test_limit=AVATAR_TEST_LIMIT[0], generated_at=int(time.time()))

    @app.get('/api/providers/transactions/<provider>')
    def provider_transactions(provider):
        if owner_only(): return owner_only()
        from admin_dashboard import transaction_checks
        from api_contract import ApiError
        if provider not in transaction_checks.PROVIDERS:
            return jsonify(error='Unknown provider.'), 404
        try:
            return jsonify(transaction_checks.report(get_db(), provider))
        except ApiError as exc:
            return jsonify(error=exc.message, code=exc.code), exc.status

    @app.post('/api/providers/check')
    def providers_check():
        body = request.get_json(silent=True)
        import provider_status
        from admin_dashboard import transaction_checks
        from api_contract import ApiError
        key = body.get('provider') if type(body) is dict else None
        if not isinstance(key, str) or key not in (*provider_status.CHECKS, *transaction_checks.PROVIDERS):
            return jsonify(error='Choose a provider to check.'), 400
        # PayU is both: a key check (no transaction_id) and its payments' status checks (with one).
        if key in transaction_checks.PROVIDERS and (key != 'payu' or 'transaction_id' in body):
            ref = body.get('transaction_id')
            if (set(body) != {'provider', 'transaction_id'} or not isinstance(ref, str)
                    or not ref.strip() or len(ref) > 128):
                return jsonify(error='Choose a transaction to check.'), 400
            refused = provider_gate('check')
            if refused: return refused
            try:
                return jsonify(transaction_checks.queue(get_db(), key, ref, g.admin['admin_id'])), 202
            except ApiError as exc:
                return jsonify(error=exc.message, code=exc.code), exc.status
        if set(body) != {'provider'}:
            return jsonify(error='Choose a provider to check.'), 400
        refused = provider_gate('check')
        if refused: return refused
        result = provider_status.run(key, get_db(), os.getenv('DHASHU_OWNER_FIRST_NAME', ''))
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], f"provider_check_{body['provider']}_{result['status']}", 'providers')
        return jsonify({**result, 'checked_at': int(time.time())})

    @app.post('/api/providers/test-push')
    def providers_test_push():
        refused = provider_gate('push')
        if refused: return refused
        import push_service
        owner = os.getenv('DHASHU_OWNER_MEMBER_ID', '').strip()
        if not owner:
            return jsonify(error="Set DHASHU_OWNER_MEMBER_ID to your own member id so the test goes to your phone only.", code='owner_member_missing'), 409
        result = push_service.send_test(get_db(), owner)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'provider_test_push_' + result['result'], 'providers')
        return jsonify(result)

    @app.post('/api/providers/sentry-test')
    def providers_sentry_test():
        refused = provider_gate('sentry')
        if refused: return refused
        import provider_status
        result = provider_status.sentry_test()
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'provider_sentry_test_' + ('sent' if result.get('sent') else 'not_sent'), 'providers')
        return jsonify(result)

    @app.post('/api/providers/test-avatar')
    def providers_test_avatar():
        refused = provider_gate('avatar')
        if refused: return refused
        import provider_status
        result = provider_status.avatar_test()
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'provider_avatar_test_' + result['result'], 'providers')
        return jsonify(result)

    # full-journey (admin fix 5): the owner revokes one session, or every session of a member.
    # A reason is required; each revoke is audited; a revoked session's refresh token stops working.
    def revoke_body(keys):
        body = request.get_json(silent=True)
        if not body_keys(body, keys) or len(body.get('reason') or '') > 1000:   # quick-fixes bug 3: optional, up to 1,000
            return None
        return body

    @app.post('/api/sessions/revoke')
    def session_revoke():
        if owner_only(): return owner_only()
        body = revoke_body({'session_id', 'reason'})
        if not body or not isinstance(body['session_id'], str) or not 8 <= len(body['session_id']) <= 128:
            return jsonify(error='Choose a session and give a reason.'), 400
        now = int(time.time())
        with auth_sessions.transaction(get_db()):
            changed = auth_sessions.sql(get_db(), 'UPDATE "AuthSession" SET revoked_at=? WHERE id=? AND revoked_at IS NULL', (now, body['session_id'])).rowcount
            security.audit(get_db(), g.admin['admin_id'], 'session_revoke' + ('' if changed else '_noop'), 'sessions')
        return jsonify(revoked=bool(changed))

    @app.post('/api/sessions/revoke-member')
    def session_revoke_member():
        if owner_only(): return owner_only()
        body = revoke_body({'user_id', 'reason'})
        if not body or not isinstance(body['user_id'], str) or not 1 <= len(body['user_id']) <= 128:
            return jsonify(error='Choose a member and give a reason.'), 400
        now = int(time.time())
        with auth_sessions.transaction(get_db()):
            changed = auth_sessions.sql(get_db(), 'UPDATE "AuthSession" SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL', (now, body['user_id'])).rowcount
            security.audit(get_db(), g.admin['admin_id'], 'session_revoke_all', 'sessions')
        return jsonify(revoked=changed or 0)

    # e2e-flow 16: "Report a problem" messages from the app. Owner only, every view audited;
    # members appear by an opaque id, never phone or email.
    @app.get('/api/reports/problems')
    def problem_reports():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        import member_support
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'problems')
        # admin-fixes (feature D): each report carries its triage state, assignee and internal reply note;
        # ?status=open|in_progress|resolved filters. Admin emails are offered as assignees.
        from admin_dashboard import features
        status = request.args.get('status', '')
        if status and status not in features.TRIAGE:
            return jsonify(error='Unknown status.'), 400
        triage = {r['report_id']: r for r in features.problems(get_db())}
        rows = []
        for row in member_support.report_listing(get_db()):
            t = triage.get(row['id'], {})
            row.update(triage=t.get('triage', 'open'), assignee=t.get('assignee'), reply_note=t.get('reply_note'),
                       triaged_at=t.get('triaged_at'), triaged_by=t.get('triaged_by'))
            if not status or row['triage'] == status:
                rows.append(row)
        admins = sorted(e for e in features._admins(get_db()).values())
        return jsonify(rows=rows, status=status, admins=admins, generated_at=int(time.time()))

    # prd-waitlist: owner only, every view and change audited. Codes are shown once.
    @app.get('/api/reports/waitlist')
    def waitlist_invites_report():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        import waitlist_invites
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'waitlist')
        # admin-fixes: missing settings and a wrong public origin are reported up front, in plain words.
        # waitlist-polish: remember when the deployed admin first had a real public address (item 8).
        waitlist_invites.origin_ok_since(get_db(), record=True)
        return jsonify(entries=waitlist_invites.waiting_entries(get_db()), invites=waitlist_invites.listing(get_db()),
                       can_send=waitlist_invites.sending_enabled(), invite_days=waitlist_invites.invite_days(),
                       missing_settings=waitlist_invites.missing_settings(), link_problem=waitlist_invites.link_problem(),
                       generated_at=int(time.time()))

    @app.post('/api/waitlist/invites')
    def waitlist_invite_create():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        import waitlist_invites
        from api_contract import ApiError
        body = request.get_json(silent=True)
        if (type(body) is not dict or 'entry_id' not in body or set(body) - {'entry_id', 'phone'}
                or not isinstance(body['entry_id'], str) or not 1 <= len(body['entry_id']) <= 64
                or ('phone' in body and not isinstance(body['phone'], str))):
            return jsonify(error='Choose a waitlist entry.'), 400
        try:
            result = waitlist_invites.create_and_send(get_db(), body['entry_id'], g.admin['admin_id'], body.get('phone') or None)
        except waitlist_invites.SettingMissing as exc:
            return jsonify(error=str(exc)), 503
        except KeyError as exc:      # admin-fixes: a missing setting, not "not found"
            return jsonify(error=missing_setting(exc)), 503
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except ApiError as exc:
            return jsonify(error=exc.message), exc.status
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'waitlist_invite_' + result['status'], 'waitlist')
            if result.get('replaced'):      # waitlist-polish: "New link (cancels the old one)"
                security.audit(get_db(), g.admin['admin_id'], 'waitlist_invite_replaced', 'waitlist')
        return jsonify(result)

    @app.post('/api/waitlist/invites/sent')
    def waitlist_invite_mark_sent():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        import waitlist_invites
        body = request.get_json(silent=True)
        if type(body) is not dict or set(body) != {'invite_id'} or not isinstance(body['invite_id'], str):
            return jsonify(error='Choose an invite.'), 400
        try:
            waitlist_invites.mark_sent(get_db(), body['invite_id'], g.admin['admin_id'])
        except KeyError as exc:      # admin-fixes: a missing setting, not "not found"
            return jsonify(error=missing_setting(exc)), 503
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'waitlist_invite_marked_sent', 'waitlist')
        return jsonify(ok=True)

    # waitlist-polish: "Cancel invite" on a card or an invite row. Owner only, audited; the code stops working.
    @app.post('/api/waitlist/invites/cancel')
    def waitlist_invite_cancel():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
        import waitlist_invites
        body = request.get_json(silent=True)
        if type(body) is not dict or set(body) != {'invite_id'} or not isinstance(body['invite_id'], str) or not 1 <= len(body['invite_id']) <= 64:
            return jsonify(error='Choose an invite.'), 400
        try:
            waitlist_invites.cancel(get_db(), body['invite_id'], g.admin['admin_id'])
        except KeyError as exc:
            return jsonify(error=missing_setting(exc)), 503
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'waitlist_invite_cancelled', 'waitlist')
        return jsonify(ok=True)

    # ── admin-fixes Part B ────────────────────────────────────────────────────────────────────
    def can_users():
        return 'users' in PERMISSIONS.get(g.admin['role'], set())

    def member_ref(value):
        return isinstance(value, str) and 1 <= len(value) <= 128 and re.fullmatch(r'[A-Za-z0-9_:.@-]+', value) is not None

    # A. Sign-up funnel (Overview). Counts only.
    @app.get('/api/funnel')
    def funnel_report():
        if 'overview' not in PERMISSIONS.get(g.admin['role'], set()):
            return jsonify(error='This section is not available for your role.'), 403
        from admin_dashboard import features
        city = request.args.get('city', '')
        days = {'7': 7, '30': 30, 'all': None, '': None}.get(request.args.get('days', 'all'), False)
        if days is False or len(city) > 100:
            return jsonify(error='Invalid filter.'), 400
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'funnel')
        with reports.connection() as conn:
            value = features.funnel(conn, city, days, request.args.get('tests') == '1')
        return jsonify({**value, 'generated_at': int(time.time())})

    # B. Member timeline.
    @app.get('/api/members/<user_id>/timeline')
    def member_timeline(user_id):
        if not can_users():
            return jsonify(error='This section is not available for your role.'), 403
        if not member_ref(user_id):
            return jsonify(error='Invalid account reference.'), 400
        try:
            page = page_number(request.args.get('page', '1'))
        except ValueError:
            return jsonify(error='Invalid page.'), 400
        from admin_dashboard import features
        if not db.fetch_one(get_db(), 'User', id=user_id):
            return jsonify(error='Account not found.'), 404
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'member_timeline_view', 'users')
        return jsonify({**features.timeline(get_db(), user_id, page), 'generated_at': int(time.time())})

    # C. Internal notes: owner and support add / edit (a new version); only the owner deletes (soft).
    @app.get('/api/members/<user_id>/notes')
    def member_notes(user_id):
        if not can_users():
            return jsonify(error='This section is not available for your role.'), 403
        if not member_ref(user_id):
            return jsonify(error='Invalid account reference.'), 400
        from admin_dashboard import features
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'member_notes_view', 'users')
        return jsonify(notes=features.notes(get_db(), user_id), can_delete=g.admin['role'] == 'owner', max_length=features.NOTE_MAX)

    @app.post('/api/members/notes')
    def member_note_add():
        if not can_users():
            return jsonify(error='This section is not available for your role.'), 403
        body = request.get_json(silent=True)
        replaces = body.get('replaces') if type(body) is dict else None
        if (type(body) is not dict or not {'user_id', 'body'} <= set(body) or set(body) - {'user_id', 'body', 'replaces'}
                or not member_ref(body['user_id']) or (replaces is not None and not (isinstance(replaces, str) and 1 <= len(replaces) <= 64))):
            return jsonify(error='Write a note for a member.'), 400
        from admin_dashboard import features
        try:
            features.add_note(get_db(), body['user_id'], body['body'], g.admin['admin_id'], g.admin['email'], replaces)
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'member_note_edit' if replaces else 'member_note_add', 'users')
        return jsonify(notes=features.notes(get_db(), body['user_id']))

    @app.post('/api/members/notes/delete')
    def member_note_delete():
        if owner_only(): return owner_only()
        body = request.get_json(silent=True)
        if type(body) is not dict or set(body) != {'note_id'} or not isinstance(body['note_id'], str) or not 1 <= len(body['note_id']) <= 64:
            return jsonify(error='Choose a note.'), 400
        from admin_dashboard import features
        row = db.fetch_one(get_db(), 'AdminNote', id=body['note_id'])
        try:
            features.delete_note(get_db(), body['note_id'], g.admin['admin_id'])
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'member_note_delete', 'users')
        return jsonify(notes=features.notes(get_db(), row['user_id']) if row else [])

    # Avatar: owner and support lift the 30-day wait once. The limit of new avatars does not change.
    @app.post('/api/members/avatar/release')
    def member_avatar_release():
        if not can_users():
            return jsonify(error='This section is not available for your role.'), 403
        body = request.get_json(silent=True)
        if not body_keys(body, {'user_id', 'reason'}) or not member_ref(body['user_id']):
            return jsonify(error='Choose the member. A reason is optional (up to 1,000 characters).'), 400
        import avatar_service
        from api_contract import ApiError
        try:
            status = avatar_service.release_wait(get_db(), body['user_id'], g.admin['admin_id'], body.get('reason'))
        except ApiError as exc:
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'member_avatar_release', 'users')
        return jsonify(ok=True, avatar=status)

    # Fix 3: clear a payment stuck at "Confirming your payment" so the member can pay again. Owner and support;
    # PayU is asked first (a payment that went through is credited, never charged twice); audited.
    @app.post('/api/members/payment/clear')
    def member_payment_clear():
        if not can_users():
            return jsonify(error='This section is not available for your role.'), 403
        body = request.get_json(silent=True)
        if not body_keys(body, {'user_id', 'reason'}) or not member_ref(body['user_id']):
            return jsonify(error='Choose the member. A reason is optional (up to 1,000 characters).'), 400
        if not auth_sessions.throttle(get_db(), ['admin-payment-clear:' + auth_sessions.digest(g.admin['admin_id'])], 10, 600):
            return jsonify(error='Please wait a few minutes before clearing again.'), 429
        import admin_payments
        from api_contract import ApiError
        try:
            result = admin_payments.clear_stuck(get_db(), body['user_id'], body.get('reason'), g.admin['admin_id'])
        except ApiError as exc:
            with auth_sessions.transaction(get_db()):
                security.audit(get_db(), g.admin['admin_id'], 'member_payment_clear_refused', 'users')
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'member_payment_clear', 'users')
        return jsonify(ok=True, **result, stuck_payments=admin_payments.stuck(get_db(), body['user_id']))

    # D. Problem report triage (owner; the Problem reports page is owner-only).
    @app.post('/api/problems/triage')
    def problem_triage():
        if owner_only(): return owner_only()
        body = request.get_json(silent=True)
        if (type(body) is not dict or not {'report_id', 'triage'} <= set(body) or set(body) - {'report_id', 'triage', 'assignee', 'reply_note'}
                or not isinstance(body['report_id'], str) or not 1 <= len(body['report_id']) <= 64
                or not isinstance(body.get('assignee') or '', str) or len(body.get('assignee') or '') > 254):
            return jsonify(error='Choose a report and a status.'), 400
        from admin_dashboard import features
        try:
            features.set_triage(get_db(), body['report_id'], body['triage'], body.get('assignee'), body.get('reply_note'), g.admin['admin_id'])
        except LookupError as exc:
            return jsonify(error=str(exc)), 404
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'problem_triage_' + body['triage'], 'problems')
        return jsonify(ok=True)

    # E. CSV export of the current filtered list. Owner only; 5 per 10 minutes; each export audited.
    @app.get('/api/export/<kind>')
    def export_list(kind):
        if owner_only(): return owner_only()
        if kind not in ('users', 'payments', 'waitlist', 'marketing'):
            return jsonify(error='Choose Users, Payments, Waitlist or Marketing.'), 400
        if not auth_sessions.throttle(get_db(), ['admin-export:' + auth_sessions.digest(g.admin['admin_id'])], 5, 600):
            return jsonify(error='Five exports per 10 minutes. Try again shortly.', code='rate_limited'), 429
        from admin_dashboard import features
        filters = []
        if kind == 'users':
            cohort_name = request.args.get('cohort', ''); sort = request.args.get('sort', '')
            try:
                text = reports.search_text(request.args.get('q', ''))
            except ValueError:
                return jsonify(error='Invalid search.'), 400
            if (sort and sort not in reports.USER_SORTS) or len(cohort_name) > 100:
                return jsonify(error='Invalid filter.'), 400
            names = reports.name_matches(get_db(), text) if text else []
            rows = []
            with reports.connection() as conn:
                if cohort_name:
                    try: reports.cohort(conn, cohort_name)
                    except ValueError: return jsonify(error='Invalid account filter.'), 400
                for page in range(1, 41):          # at most 2,000 rows (40 pages of 50)
                    value = reports.users(conn, text, page, cohort_name, sort, names)
                    rows.extend(value['rows'])
                    if not value['has_more']: break
            headers = ['user_id', 'journey_state', 'bgv_status', 'phone', 'city', 'signup_flow', 'auth_enabled', 'verified_phone', 'created_at', 'last_seen_at']
            filters = [f'cohort:{cohort_name}'] if cohort_name else []
            if text: filters.append('search:yes')      # the search text itself is never recorded
        elif kind == 'payments':
            import admin_payments
            from api_contract import ApiError
            chosen = {k: request.args[k] for k in PAYMENT_FILTERS if request.args.get(k)}
            try:
                rows = admin_payments.listing(get_db(), chosen)['payments']
            except ApiError as exc:
                return api_error(exc)
            headers = ['receipt_number', 'member', 'product', 'amount_rupees', 'currency', 'mode', 'provider', 'status', 'payment_reference', 'started_at', 'paid_at', 'refund_reason']
            for r in rows:
                r['amount_rupees'] = f"{int(r['amount'] or 0) / 100:.2f}"
            filters = [f'{k}:{v}' for k, v in chosen.items()]
        elif kind == 'marketing':
            # Marketing polish: the page's summary as CSV (counts only; no member, name or contact).
            days, city = marketing_filters()
            if days is False:
                return jsonify(error='Invalid filter.'), 400
            with reports.connection() as conn:
                m = reports.marketing(conn, 1, days, city)
                for p in range(2, 41):
                    if not m['has_more']: break
                    more = reports.marketing(conn, p, days, city); m['cities'] += more['cities']; m['has_more'] = more['has_more']
            w = marketing_waitlist(get_db(), days, city)
            rows = [{'section': 'Summary', 'label': k.replace('_', ' '), 'count': v} for k, v in m['summary'].items()]
            rows += [{'section': 'App sign-ups by city', 'label': c['city'], 'count': c['registrations']} for c in m['cities']]
            rows += [{'section': 'App sign-ups by day (IST)', 'label': d['day'], 'count': d['registrations']} for d in m['by_day']]
            if 'unavailable' not in w:
                rows += [{'section': 'Waitlist', 'label': k, 'count': w[k]} for k in ('registrations', 'people', 'duplicates', 'test_entries')]
                rows += [{'section': 'Waitlist by city', 'label': c['city'], 'count': c['registrations']} for c in w['by_city']]
            headers = ['section', 'label', 'count']
            filters = [f'days:{days or "all"}'] + ([f'city:{city}'] if city else [])
        else:
            import waitlist_invites
            rows = [{'contact': e['contact'], 'city': e['city'], 'status': e['status'], 'registrations': e['registrations'],
                     'test_entry': e['test_entry'], 'created_at': e['created_at']} for e in waitlist_invites.waiting_entries(get_db())]
            headers = ['contact', 'city', 'status', 'registrations', 'test_entry', 'created_at']
        body = features.to_csv(headers, rows)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], f"export_{kind} rows={len(rows)} filters={','.join(filters) or 'none'}"[:240], 'exports')
        response = app.response_class(body.encode('utf-8'), mimetype='text/csv')
        response.headers['Content-Disposition'] = f'attachment; filename="{features.export_name(kind)}"'
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.post('/api/members/lock')
    def member_lock_route():
        return member_lock_change('lock')

    @app.post('/api/members/unlock')
    def member_unlock_route():
        return member_lock_change('unlock')

    # ── provider-levels + Access audit (owner, 2 Dec 12:17) ─────────────────────────────────────
    # The audit in plain words: filters in the address, "Changes only" by default, repeated page views
    # grouped, one row's detail (target masked, reason preview), CSV export. Reading the list is not
    # itself recorded again (opening the page already is); the export is, like every export.
    def audit_filters():
        from datetime import datetime, timedelta, timezone
        from admin_dashboard import audit_view
        args = request.args
        kind = args.get('type', 'changes')
        person = args.get('person', '').strip()[:120]
        member = args.get('member', '').strip()[:128]
        if kind not in audit_view.TYPES or (member and not re.fullmatch(r'[A-Za-z0-9_\-]{1,128}', member)):
            raise ValueError('Invalid filter.')
        def day(name, end=False):
            value = args.get(name, '')
            if not value:
                return None
            moment = datetime.strptime(value, '%Y-%m-%d').replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))   # IST days
            return int(moment.timestamp()) + (86400 if end else 0)
        return {'kind': kind, 'include_views': args.get('views') == '1', 'person': person, 'member': member,
                'since': day('from'), 'until': day('to', True)}

    @app.get('/api/audit')
    def audit_list():
        from admin_dashboard import audit_view
        if 'audit' not in PERMISSIONS.get(g.admin['role'], set()):
            return jsonify(error='This section is not available for your role.'), 403
        try:
            filters = audit_filters()
            page = page_number(request.args.get('page', '1'))
        except ValueError:
            return jsonify(error='Invalid filter.'), 400
        value = audit_view.rows(get_db(), page=page, **filters)
        people = [r['email'] for r in get_db().execute('SELECT email FROM "AdminIdentity" ORDER BY email').fetchall()]
        return jsonify({**value, 'people': people, 'can_export': g.admin['role'] == 'owner', 'generated_at': int(time.time())})

    @app.get('/api/audit/<audit_id>')
    def audit_detail(audit_id):
        from admin_dashboard import audit_view
        if 'audit' not in PERMISSIONS.get(g.admin['role'], set()):
            return jsonify(error='This section is not available for your role.'), 403
        if not re.fullmatch(r'[a-f0-9]{32}', audit_id):
            return jsonify(error='Not found.'), 404
        value = audit_view.detail(get_db(), audit_id)
        if value is None:
            return jsonify(error='Not found.'), 404
        return jsonify(value)

    @app.get('/api/audit-export')
    def audit_export():
        from admin_dashboard import audit_view, features
        if owner_only(): return owner_only()
        try:
            filters = audit_filters()
        except ValueError:
            return jsonify(error='Invalid filter.'), 400
        if not auth_sessions.throttle(get_db(), ['admin-export:' + auth_sessions.digest(g.admin['admin_id'])], 5, 600):
            return jsonify(error='Five exports per 10 minutes. Try again shortly.', code='rate_limited'), 429
        data = audit_view.export_rows(get_db(), **filters)
        rows = [dict(zip(audit_view.EXPORT_HEADERS, r)) for r in data]
        body = features.to_csv(audit_view.EXPORT_HEADERS, rows)
        chosen = [f"type:{filters['kind']}"] + (['views:yes'] if filters['include_views'] else []) + (['person:yes'] if filters['person'] else []) + \
                 (['member:yes'] if filters['member'] else []) + (['dates:yes'] if filters['since'] or filters['until'] else [])
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], f"export_audit rows={len(rows)} filters={','.join(chosen)}"[:240], 'exports')
        response = app.response_class(body.encode('utf-8'), mimetype='text/csv')
        response.headers['Content-Disposition'] = f'attachment; filename="{features.export_name("audit")}"'
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.get('/api/providers/levels')
    def provider_levels():
        """provider-levels: the four levels and the last Check now result per provider (from the
        audit; no provider is called). Shared by Provider status, the Guru strip and Overview."""
        import provider_status
        if owner_only(): return owner_only()
        return jsonify(levels=provider_status.LEVELS, last=provider_status.last_known(get_db()), names=provider_status.NAMES,
                       generated_at=int(time.time()))

    @app.errorhandler(Exception)
    def error(_exception):
        if isinstance(_exception,HTTPException):return jsonify(error=_exception.name),_exception.code
        reference=uuid.uuid4().hex[:12]
        # No exception text, request values or provider/identity payloads in public responses/logs.
        app.logger.error('Admin request failed; reference=%s section=%s',reference,request.endpoint)
        return jsonify(error='Report unavailable. Check deployment/schema configuration.',reference=reference),500

    return app
