"""Dedicated admin HTTP application. No member/admin route sharing or public signup."""
import client_ip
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
SECTIONS = {'overview','users','sessions','checks','marketing','audit','activities','markets','waitlist','problems','guru','signzy','payments','resets','providers'}
PERMISSIONS = {'owner':SECTIONS,'support':{'overview','users','sessions','checks'},'marketing':{'marketing'}}

def payment_mode_label():
    """full-journey (admin fix 8): the header chip says the real payment mode, the same words as
    the Payments page: Test payments / Live payments / Payments off / Bypass (dev)."""
    if billing_catalog.payment_bypass():
        return 'Bypass (dev)'
    mode = os.getenv('DHASHU_BILLING_MODE', 'disabled')
    return {'test': 'Test payments', 'sandbox': 'Test payments', 'live': 'Live payments', 'live_pilot': 'Live payments'}.get(mode, 'Payments off')


def missing_setting(exc):
    """admin-fixes: a KeyError from a missing environment setting becomes a plain sentence naming
    the setting (never the raw "'WAITLIST_HASH_KEY'" text). Other KeyErrors get a general sentence."""
    import re
    name = exc.args[0] if exc.args and isinstance(exc.args[0], str) else ''
    if re.fullmatch(r'[A-Z][A-Z0-9_]{2,63}', name):
        return f'Set {name} on dhashu-admin. This setting is missing, so this action cannot run yet.'
    return 'A required setting is missing on dhashu-admin, so this action cannot run yet.'


def marketing_waitlist(conn):
    """admin-fixes: website (waitlist) registrations for Marketing, counts only. Read through the
    admin's own database connection (the read-only report role cannot open the encrypted waitlist)."""
    if not os.environ.get('WAITLIST_ENCRYPTION_KEY'):
        return {'unavailable': 'Set WAITLIST_ENCRYPTION_KEY on dhashu-admin to count website registrations.'}
    import waitlist_service
    try:
        return waitlist_service.marketing_counts(conn)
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
        actor=security.resolve(get_db(),request.cookies.get(cookie))
        if not actor:return jsonify(error='Sign in with your admin account.',code='authentication_required'),401
        g.admin=actor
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
            return jsonify(error=f'Too many tries. Try again in {minutes} minute{"s" if minutes!=1 else ""}.',code='throttled',retry_after_minutes=minutes),429
        if issue:return jsonify(error='Sign-in details or authenticator code were not accepted.'),401
        response=jsonify(ok=True)
        response.set_cookie(cookie,values['token'],max_age=8*3600,secure=not local,httponly=True,samesite='Strict',path='/')
        response.set_cookie(csrf_cookie,values['csrf'],max_age=8*3600,secure=not local,httponly=False,samesite='Strict',path='/')
        return response

    @app.get('/api/session')
    def session():return jsonify(email=g.admin['email'],role=g.admin['role'],sections=sorted(PERMISSIONS.get(g.admin['role'],set())),csrf=request.cookies.get(csrf_cookie,''),expires_at=g.admin['expires_at'],demo=local and os.getenv('ADMIN_LOCAL_DEMO')=='1',payment_bypass=billing_catalog.payment_bypass(),payment_mode=payment_mode_label())

    @app.post('/api/logout')
    def logout():
        with auth_sessions.transaction(get_db()):
            auth_sessions.sql(get_db(),'UPDATE "AdminSession" SET revoked_at=? WHERE id=?',(int(time.time()),g.admin['id']))
            security.audit(get_db(),g.admin['admin_id'],'logout')
        response=jsonify(ok=True)
        for name in (cookie,csrf_cookie):response.delete_cookie(name,path='/',secure=not local,httponly=name==cookie,samesite='Strict')
        return response

    @app.get('/api/reports/markets')
    def discovery_markets():
        if g.admin['role']!='owner':return jsonify(error='Owner access required.'),403
        with auth_sessions.transaction(get_db()):security.audit(get_db(),g.admin['admin_id'],'report_view','markets')
        import discovery,launch_cities
        return jsonify(markets=[dict(name=c['name'],**discovery.market(get_db(),c['name'])) for c in launch_cities.CITIES],generated_at=int(time.time()))

    @app.post('/api/markets/readiness')
    def discovery_market_update():
        if g.admin['role']!='owner':return jsonify(error='Owner access required.'),403
        from api_contract import ApiError
        import discovery
        body=request.get_json(silent=True)
        if type(body) is not dict or set(body)!={'code','values'}:return jsonify(error='Provide city and readiness.'),400
        try:
            discovery.configure_market(get_db(),body['code'],body['values'])
            with auth_sessions.transaction(get_db()):security.audit(get_db(),g.admin['admin_id'],'market_readiness',str(body['code']))
        except ApiError as exc:return jsonify(error=exc.message),exc.status
        return jsonify(ok=True)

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
                value=reports.marketing(conn,page)   # perf-limit (Adithya): the city list is paged
                if page==1:value['waitlist']=marketing_waitlist(get_db())   # admin-fixes: website registrations
            else:value={'overview':reports.overview,'checks':reports.checks,'audit':reports.audit_log}[section](conn)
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
        if type(body) is not dict or set(body) != {'user_id', 'reason'} or not isinstance(body['user_id'], str) or not 1 <= len(body['user_id']) <= 128:
            return jsonify(error='Provide the member and a reason.'), 400
        try:
            (member_lock.lock if action == 'lock' else member_lock.unlock)(get_db(), body['user_id'], g.admin['admin_id'], body['reason'])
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
        return jsonify(rows=guru_extras.feedback_summary(get_db()), ai_configured=guru_provider.available(),
                       model=os.environ.get('DHASHU_GURU_MODEL') or None, guru_testers=testers, billing_mode=catalog_.mode(),
                       generated_at=int(time.time()))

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
                       generated_at=int(time.time()))

    # payments-verify A5: Admin › Payments. Owner only; every view and refund audited.
    # Opaque member ids; never card data, keys or provider text.
    def owner_only():
        return None if g.admin['role'] == 'owner' else (jsonify(error='Owner access required.'), 403)

    def api_error(exc):
        return jsonify(error=exc.message, code=exc.code), exc.status

    @app.get('/api/reports/payments')
    def payments_report():
        if owner_only(): return owner_only()
        import admin_payments
        from api_contract import ApiError
        filters = {k: request.args[k] for k in ('status', 'product', 'mode') if request.args.get(k)}
        try:
            result = admin_payments.listing(get_db(), filters)
        except ApiError as exc:
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'report_view', 'payments')
        return jsonify({**result, 'generated_at': int(time.time())})

    # admin-fixes: the member's receipt for one payment. Owner only, audited, masked payment id.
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
        if type(body) is not dict or set(body) != {'purchase_id', 'reason'}:
            return jsonify(error='Choose a payment and give a reason.'), 400
        if not auth_sessions.throttle(get_db(), ['admin-refund:' + auth_sessions.digest(g.admin['admin_id'])], 10, 600):
            return jsonify(error='Please wait a few minutes before refunding again.'), 429
        import admin_payments
        from api_contract import ApiError
        try:
            result = admin_payments.refund(get_db(), body['purchase_id'], body['reason'], g.admin['admin_id'])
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
        if type(body) is not dict or set(body) != {'user_id', 'step', 'reason', 'provider_checked'} or not isinstance(body['user_id'], str) or not 1 <= len(body['user_id']) <= 128:
            return jsonify(error='Choose the member and step, confirm the provider check and give a reason.'), 400
        import verification_reset
        from api_contract import ApiError
        try:
            result = verification_reset.reset(get_db(), g.admin['admin_id'], body['user_id'], body['step'], body['reason'], body['provider_checked'])
        except ApiError as exc:
            return api_error(exc)
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], 'verification_reset_' + body['step'], 'resets')
        return jsonify(result)

    @app.post('/api/guru/test-ai')
    def guru_test_ai():
        if g.admin['role'] != 'owner':
            return jsonify(error='Owner access required.'), 403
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

    @app.post('/api/providers/check')
    def providers_check():
        body = request.get_json(silent=True)
        import provider_status
        if type(body) is not dict or set(body) != {'provider'} or body['provider'] not in provider_status.CHECKS:
            return jsonify(error='Choose a provider to check.'), 400
        refused = provider_gate('check')
        if refused: return refused
        result = provider_status.run(body['provider'], get_db(), os.getenv('DHASHU_OWNER_FIRST_NAME', ''))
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
        if type(body) is not dict or set(body) != keys or not isinstance(body.get('reason'), str) or not 3 <= len(body['reason'].strip()) <= 300:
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
        if kind not in ('users', 'payments', 'waitlist'):
            return jsonify(error='Choose Users, Payments or Waitlist.'), 400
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
            chosen = {k: request.args[k] for k in ('status', 'product', 'mode') if request.args.get(k)}
            try:
                rows = admin_payments.listing(get_db(), chosen)['payments']
            except ApiError as exc:
                return api_error(exc)
            headers = ['receipt_number', 'member', 'product', 'amount_rupees', 'currency', 'mode', 'status', 'payment_reference', 'created_at', 'paid_at', 'refund_reason']
            for r in rows:
                r['amount_rupees'] = f"{int(r['amount'] or 0) / 100:.2f}"
            filters = [f'{k}:{v}' for k, v in chosen.items()]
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

    @app.errorhandler(Exception)
    def error(_exception):
        if isinstance(_exception,HTTPException):return jsonify(error=_exception.name),_exception.code
        reference=uuid.uuid4().hex[:12]
        # No exception text, request values or provider/identity payloads in public responses/logs.
        app.logger.error('Admin request failed; reference=%s section=%s',reference,request.endpoint)
        return jsonify(error='Report unavailable. Check deployment/schema configuration.',reference=reference),500

    return app
