"""Bounded, allowlisted reporting queries. No raw evidence, Guru text or secrets."""
from contextlib import contextmanager
import json
import os
import time
import db
import auth_sessions

@contextmanager
def connection():
    dsn = os.getenv('ADMIN_REPORT_DATABASE_URL')
    if dsn:
        import psycopg
        from psycopg.rows import dict_row
        conn = psycopg.connect(dsn, row_factory=dict_row)
    else:
        conn = db.get_connection(os.getenv('ADMIN_LOCAL_DB_PATH', db.DEFAULT_DB_PATH))
    try:
        if db._is_postgres_connection(conn):
            conn.execute('SET TRANSACTION READ ONLY')
            conn.execute("SET LOCAL statement_timeout = '5s'")
        else:
            conn.execute('PRAGMA query_only=ON')
        yield conn
    finally:
        conn.rollback(); conn.close()

def rows(c, sql, args=()):
    return [dict(r) for r in auth_sessions.sql(c,sql,args).fetchall()]

def scalar(c, sql, args=()):
    result = rows(c,sql,args)
    return next(iter(result[0].values())) if result else 0

def js(c, key):
    if key not in {'city','signup_version','signup_stats_saved','signup_submitted','vision_schema_version','chemistry_saved_at'}:
        raise ValueError('Unapproved projection')
    if db._is_postgres_connection(c):
        return f"(u.stats_json::jsonb ->> '{key}')"
    return f"CAST(json_extract(u.stats_json, '$.{key}') AS TEXT)"

def overview(c):
    now = int(time.time())
    base = ' FROM "Account" a JOIN "User" u ON u.id=a.user_id '
    enabled = base + ' WHERE a.auth_enabled=1 '
    metrics = [
        ('Enabled accounts',scalar(c,'SELECT COUNT(*) n'+enabled),'Includes existing beta accounts; excludes disabled accounts and profiles without an account.'),
        ('Phone verified',scalar(c,'SELECT COUNT(*) n'+enabled+' AND a.verified_phone=1'),'Phone ownership confirmed; not an identity or BGV pass.'),
        ('New signup flow',scalar(c,'SELECT COUNT(*) n'+enabled+" AND "+js(c,'signup_version')+"='3'"),'Accounts created through the current self-signup flow.'),
        ('Overall BGV verified',scalar(c,'SELECT COUNT(*) n'+enabled+" AND u.bgv_status='verified'"),'Current stored account-level status; sandbox and production checks shown separately in Checks.'),
        ('Dating stage',scalar(c,'SELECT COUNT(*) n'+enabled+" AND u.journey_state='dating'"),'Journey stage only. This is not a claim that every account is currently eligible for matching.'),
        ('Disabled accounts',scalar(c,'SELECT COUNT(*) n'+base+' WHERE a.auth_enabled=0'),'Retained account records; not active registrations.')]
    observed_since=scalar(c,'SELECT MIN(first_seen_at) FROM "UserActivity"')
    for days,label in [(1,'Active in last 24 hours'),(7,'Active in last 7 days'),(30,'Active in last 30 days')]:
        metrics.append((label,scalar(c,'SELECT COUNT(*) n FROM "UserActivity" v JOIN "Account" a ON a.user_id=v.user_id WHERE a.auth_enabled=1 AND v.last_seen_at>=?',(now-days*86400,)) if observed_since else None,
                        'Observed authenticated requests since activity tracking was enabled; not historical estimates.'))
    funnel=[]
    for key,label in [('vision_schema_version','Vision saved'),('signup_stats_saved','Stats saved'),('signup_submitted','Signup submitted')]:
        expression=js(c,key)
        condition = expression+"='2'" if key=='vision_schema_version' else expression+" IN ('true','1')"
        funnel.append({'milestone':label,'accounts':scalar(c,'SELECT COUNT(*) n'+enabled+' AND '+condition)})
    funnel.append({'milestone':'Chemistry saved','accounts':None})
    return {'metrics':[{'label':a,'value':b,'note':d,'filter':{'Enabled accounts':'enabled','Phone verified':'phone_verified','New signup flow':'new_signup','Overall BGV verified':'bgv_verified','Dating stage':'dating','Disabled accounts':'disabled','Active in last 24 hours':'active_1','Active in last 7 days':'active_7','Active in last 30 days':'active_30'}[a]} for a,b,d in metrics],
        'groups':rows(c,'SELECT u.journey_state AS stage,COUNT(*) AS accounts'+enabled+' GROUP BY u.journey_state ORDER BY COUNT(*) DESC'),
        'funnel':funnel,'notes':['Counts are distinct enabled accounts unless labelled otherwise. A valid session does not prove the person is online.',
        'Chemistry completion is not inferred from empty/default JSON; its milestone count needs a dedicated event.',
        'Actual matching eligibility is not calculated here because preparation/eligibility workflows can mutate member state.']}

def launch(c):
    """full-journey (admin fix 13): launch cards. Real counts, each with the page it links to."""
    import datetime
    now = int(time.time())
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    today = int(datetime.datetime.now(ist).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    cards = [
        ('Verification paid', _safe_count(c, "SELECT COUNT(DISTINCT user_id) n FROM \"BillingPurchase\" WHERE product='verification' AND payment_status='captured' AND refund_status='none'"), 'payments'),
        ('DigiLocker complete', _safe_count(c, "SELECT COUNT(DISTINCT user_id) n FROM \"DigiLockerSession\" WHERE state='complete'"), 'checks'),
        ('Face check passed', _safe_count(c, "SELECT COUNT(*) n FROM \"LivenessSession\" WHERE state='matched'"), 'checks'),
        ('Payments today · test', _safe_count(c, "SELECT COUNT(*) n FROM \"BillingPurchase\" WHERE payment_status='captured' AND refund_status='none' AND mode NOT IN ('live','live_pilot') AND updated_at>=?", (today,)), 'payments'),
        ('Payments today · live', _safe_count(c, "SELECT COUNT(*) n FROM \"BillingPurchase\" WHERE payment_status='captured' AND refund_status='none' AND mode IN ('live','live_pilot') AND updated_at>=?", (today,)), 'payments'),
        ('Guru subscribers', _safe_count(c, "SELECT COUNT(DISTINCT user_id) n FROM \"BillingPurchase\" WHERE product='guru' AND payment_status='captured' AND refund_status='none' AND status<>'cancelled' AND paid_until>?", (now,)), 'guru'),
        ('Open problem reports', _safe_count(c, "SELECT COUNT(*) n FROM \"ProblemReport\" WHERE COALESCE(status,'open')='open'"), 'problems'),
        ('Push-enabled members', _safe_count(c, 'SELECT COUNT(DISTINCT user_id) n FROM "PushDevice"'), 'users'),
        ('Signzy pauses active', _safe_count(c, 'SELECT COUNT(*) n FROM "SignzyGuard" WHERE active=1 AND (paused_until=0 OR paused_until>?)', (now,)), 'signzy'),
    ]
    return [{'label': a, 'value': b, 'section': s} for a, b, s in cards]


def _safe_count(c, sql, args=()):
    """One launch card's count; None (shown as "—") if it cannot be read, never a broken page."""
    try:
        return scalar(c, sql, args)
    except Exception:
        try:
            c.rollback()
        except Exception:
            pass
        return None


def member_detail(c, user_id):
    """full-journey (admin fix 12): one member, read-only and masked: account, sessions, verification
    steps, payments and problem reports. Never identity documents, phone digits beyond the last 4,
    message text or provider responses."""
    account = rows(c, 'SELECT a.user_id,a.phone,a.auth_enabled,a.verified_phone,a.created_at,u.journey_state,u.bgv_status,u.stats_json,v.last_seen_at FROM "Account" a JOIN "User" u ON u.id=a.user_id LEFT JOIN "UserActivity" v ON v.user_id=a.user_id WHERE a.user_id=?', (user_id,))
    if not account:
        return None
    row = account[0]
    import member_crypto, launch_cities
    try:
        stats = json.loads(row.pop('stats_json') or '{}')
    except (ValueError, TypeError):
        stats = {}
    phone = ''.join(x for x in str(member_crypto.open_quiet(row.pop('phone'), '') or '') if x.isdigit())
    now = int(time.time())
    sessions_rows = rows(c, 'SELECT id,kind,created_at,expires_at,revoked_at FROM "AuthSession" WHERE user_id=? ORDER BY created_at DESC LIMIT 20', (user_id,))
    steps = rows(c, 'SELECT operation,state,environment,updated_at FROM "BgvRequest" WHERE user_id=? ORDER BY updated_at DESC LIMIT 30', (user_id,))
    digilocker = rows(c, 'SELECT state,consent_version,updated_at FROM "DigiLockerSession" WHERE user_id=? ORDER BY created_at DESC LIMIT 5', (user_id,))
    payments = rows(c, 'SELECT product,amount,currency,mode,status,payment_status,refund_status,updated_at FROM "BillingPurchase" WHERE user_id=? ORDER BY created_at DESC LIMIT 20', (user_id,))
    problems = rows(c, 'SELECT category,status,app_version,created_at FROM "ProblemReport" WHERE user_id=? ORDER BY created_at DESC LIMIT 20', (user_id,))
    return {'account': {**row, 'phone': '•••• ' + phone[-4:] if phone else 'Not set', 'auth_enabled': bool(row['auth_enabled']),
                        'verified_phone': bool(row['verified_phone']), 'city': launch_cities.display(str(stats.get('city') or 'Not set'))[:80],
                        'signup_flow': 'Current signup' if stats.get('signup_version') == 3 else 'Existing / beta', 'guru': guru_line(user_id)},
            'sessions': [{'reference': s['id'][:12], 'type': s['kind'], 'signed_in_at': s['created_at'],
                          'status': 'Revoked' if s['revoked_at'] is not None else 'Expired' if s['expires_at'] <= now else 'Live'} for s in sessions_rows],
            'verification': [{'step': 'digilocker', 'state': d['state'], 'detail': d['consent_version'], 'updated_at': d['updated_at']} for d in digilocker] +
                            [{'step': s['operation'], 'state': s['state'], 'detail': s['environment'], 'updated_at': s['updated_at']} for s in steps],
            'payments': payments, 'problems': problems}


def guru_line(user_id):
    """guru-testers: how this member gets Guru, for the member page (test-mode testers only)."""
    import pay_service, billing_catalog
    return 'Tester access (test mode)' if billing_catalog.mode() == 'test' and user_id in pay_service.guru_testers() else None


def cohort(c, name):
    allowed={
        'enabled':('a.auth_enabled=1',()),
        'phone_verified':('a.auth_enabled=1 AND a.verified_phone=1',()),
        'new_signup':('a.auth_enabled=1 AND '+js(c,'signup_version')+"='3'",()),
        'bgv_verified':("a.auth_enabled=1 AND u.bgv_status='verified'",()),
        'dating':("a.auth_enabled=1 AND u.journey_state='dating'",()),
        'disabled':('a.auth_enabled=0',())}
    for days in (1,7,30):allowed['active_'+str(days)]=('a.auth_enabled=1 AND v.last_seen_at>=?',(int(time.time())-days*86400,))
    for key,label in [('vision_schema_version','vision'),('signup_stats_saved','stats'),('signup_submitted','submitted')]:
        allowed[label]=('a.auth_enabled=1 AND '+js(c,key)+("='2'" if label=='vision' else " IN ('true','1')"),())
    if name.startswith('city:') and len(name)<=100:return "a.auth_enabled=1 AND COALESCE(NULLIF("+js(c,'city')+",''),'Not set')=?",(name[5:],)
    if name.startswith('payment:') and name[8:] in ('sandbox','live','test'):
        return '''a.auth_enabled=1 AND EXISTS (SELECT 1 FROM "BillingPurchase" b WHERE b.user_id=a.user_id AND b.mode=? AND b.payment_status='captured' AND b.refund_status='none')''',(name[8:],)
    if name.startswith('stage:') and len(name)<=80:return 'a.auth_enabled=1 AND u.journey_state=?',(name[6:],)
    if name.startswith('stuck:'):   # admin-fixes (feature A): reached the step before, not this one
        from admin_dashboard import features
        return features.stuck_condition(c,name[6:])
    if name not in allowed:raise ValueError('Invalid account filter')
    return allowed[name]

USER_SORTS = {'created': 'a.created_at DESC', 'active': 'v.last_seen_at DESC', 'oldest': 'a.created_at ASC', 'account': 'a.user_id ASC'}


SEARCH_MAX = 128
PHONE_SLOTS = 3
NAME_SLOTS = 20
SEARCH_NOTE = ('Search by full name (as on Aadhaar), member id or part of it, phone (with or without +91) or email. '
               'Phone values remain masked in results. No identity documents or private profile disclosures are returned.')


def search_text(query):
    """admin-fixes: the admin's search text, validated. One space between words; at most
    SEARCH_MAX characters; no control characters. Raises ValueError (the route answers 400)."""
    if not isinstance(query, str) or any(ord(ch) < 32 or ord(ch) == 127 for ch in query):
        raise ValueError('Invalid search.')
    text = ' '.join(query.split())
    if len(text) > SEARCH_MAX:
        raise ValueError('Search text is too long.')
    return text


def phone_forms(text):
    """Digits a phone search may be stored as: as typed, and with or without India's 91."""
    import re
    if not re.fullmatch(r'\+?[\d\s().-]{8,24}', text):
        return []
    digits = ''.join(ch for ch in text if ch.isdigit())
    if not 8 <= len(digits) <= 15:
        return []
    forms = [digits]
    if len(digits) == 10:
        forms.append('91' + digits)
    elif len(digits) == 12 and digits.startswith('91'):
        forms.append(digits[2:])
    return forms


def name_matches(admin_conn, text):
    """Member ids whose verified full name matches, through Account.name_index (HMAC blind index).
    Runs on the admin's own connection; nothing is decrypted. [] when there is no key or no letters."""
    import member_crypto
    if not text or not any(ch.isalpha() for ch in text):
        return []
    index = member_crypto.name_index(text)
    if not index:
        return []
    found = rows(admin_conn, 'SELECT user_id FROM "Account" WHERE name_index=? ORDER BY user_id LIMIT 20', (index,))
    return [r['user_id'] for r in found]


def users(c, query='', page=1, filter_name='', sort='', name_ids=()):
    import member_crypto
    text = search_text(str(query or ''))
    args = []; where = ''
    if text:
        like = '%' + text.lower().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        forms = phone_forms(text)
        plain = (forms + ['-'] * PHONE_SLOTS)[:PHONE_SLOTS]
        indexes = ([member_crypto.blind_index('+' + f) or '-' for f in forms] + ['-'] * PHONE_SLOTS)[:PHONE_SLOTS]
        ids = (list(name_ids)[:NAME_SLOTS] + [''] * NAME_SLOTS)[:NAME_SLOTS]
        # One literal statement with fixed placeholder slots; unused slots hold values no row has.
        where = (" WHERE (LOWER(a.user_id) LIKE ? ESCAPE '\\' OR LOWER(COALESCE(a.email,'')) LIKE ? ESCAPE '\\'"
                 " OR REPLACE(REPLACE(REPLACE(COALESCE(a.phone,''),'+',''),' ',''),'-','') IN (?,?,?)"
                 " OR a.phone_index IN (?,?,?)"
                 " OR a.user_id IN (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?))")
        args = [like, like, *plain, *indexes, *ids]
    if filter_name:
        condition, values = cohort(c, filter_name)
        where += (' AND ' if where else ' WHERE ') + condition
        args.extend(values)
    result = rows(c, 'SELECT a.user_id,a.phone,a.auth_enabled,a.verified_phone,a.created_at,u.journey_state,u.bgv_status,u.stats_json,v.last_seen_at FROM "Account" a JOIN "User" u ON u.id=a.user_id LEFT JOIN "UserActivity" v ON v.user_id=a.user_id' + where + ' ORDER BY ' + USER_SORTS.get(sort, 'a.created_at DESC,a.user_id') + ' LIMIT 51 OFFSET ?', (*args, (page - 1) * 50))
    output = []
    import launch_cities
    for row in result[:50]:
        try: stats = json.loads(row.pop('stats_json') or '{}')
        except (ValueError, TypeError): stats = {}
        phone = ''.join(x for x in str(member_crypto.open_quiet(row.pop('phone'), '') or '') if x.isdigit())
        row['auth_enabled'] = bool(row['auth_enabled']); row['verified_phone'] = bool(row['verified_phone'])
        output.append({**row, 'phone': '•••• ' + phone[-4:] if phone else 'Not set', 'city': launch_cities.display(str(stats.get('city') or 'Not set'))[:80],
            'signup_flow': 'Current signup' if stats.get('signup_version') == 3 else 'Existing / beta'})
    return {'rows': output, 'page': page, 'has_more': len(result) > 50, 'searched': bool(text), 'notes': [SEARCH_NOTE]}

SESSION_STATUSES=('Access valid','Refresh available','Login required','Expired','Revoked','Account disabled','Tester session disabled')


def status_of_row(r, now):
    if r['revoked_at'] is not None:return 'Revoked'
    if not r['auth_enabled']:return 'Account disabled'
    if r['id'].startswith('tester_') and not auth_sessions.tester_allowed(r['user_id']):return 'Tester session disabled'
    if r['expires_at']<=now:return 'Expired'
    if r['access_expires_at']<=now:return 'Refresh available' if r['kind']=='mobile' and r['refreshable'] else 'Login required'
    return 'Access valid'


def sessions(c, page=1, member='', status=''):
    """full-journey (admin fix 5): filters by member and status; each row carries the session id
    the owner's Revoke action needs (the table shows only its first 12 characters)."""
    now=int(time.time())
    # One literal query; "every member" passes the '' sentinel (no member id is ever empty).
    result=rows(c,'''SELECT s.id,s.user_id,s.kind,s.created_at,s.access_expires_at,s.expires_at,s.revoked_at,
        a.auth_enabled,v.last_seen_at,
        CASE WHEN EXISTS (SELECT 1 FROM "AuthRefresh" r WHERE r.session_id=s.id AND r.consumed_at IS NULL AND r.expires_at>?) THEN 1 ELSE 0 END AS refreshable
        FROM "AuthSession" s JOIN "Account" a ON a.user_id=s.user_id LEFT JOIN "UserActivity" v ON v.user_id=s.user_id
        WHERE (?='' OR s.user_id=?) ORDER BY s.created_at DESC,s.id LIMIT 2000''',(now,member,member))
    output=[]
    for r in result:
        state=status_of_row(r,now)
        if status and status!=state:continue
        output.append({'reference':r['id'][:12],'user_id':r['user_id'],'type':r['kind'],'status':state,'signed_in_at':r['created_at'],
            'access_expires_at':r['access_expires_at'],'expires_at':r['expires_at'],'revoked_at':r['revoked_at'],'account_last_active_at':r['last_seen_at'],
            '_session_id':r['id']})
    window=output[(page-1)*50:page*50]
    return {'rows':window,'page':page,'has_more':len(output)>page*50,'total':len(output),'statuses':list(SESSION_STATUSES),
            'notes':['Each row is a successful sign-in, not a unique physical phone. Last activity is account-level, not attributed to an individual session.',
            "Access valid means credentials can authenticate. It does not mean the person is online. The owner can revoke one session or all of a member's sessions; each revoke is audited with its reason.",
            "Signing in again on the same phone replaces that phone's older sessions, and a member keeps at most 5 live app sessions."]}

# bgv-results "Verification page": plain names for the per-check-type table and for error endpoints.
OPERATION_LABELS={'individual_search':'Court record search','individual_result':'Court record result','fir_search':'FIR search','fir_result':'FIR result',
    'current_employer':'Employment','digilocker_details':'DigiLocker details','DigiLocker':'DigiLocker session','Hosted liveness':'Live face check',
    'Face comparison':'Face comparison','Avatar generation':'Avatar'}
ERRORS_DAYS=7


def endpoint_label(path):
    """A request path as words ('/api/v1/verification/summary' -> 'Verification summary'); ids dropped."""
    import re
    parts=[p for p in str(path or '').split('?')[0].split('/') if p and p not in ('api','v1') and not re.search(r'\d|[0-9a-f]{12,}',p)]
    text=' '.join(parts[-2:]).replace('-',' ').replace('_',' ').strip()
    return text[:1].upper()+text[1:] if text else 'App'


def checks(c,errors_all=False,now=None):
    results=rows(c,'SELECT operation,environment,state,COUNT(*) AS checks FROM "BgvRequest" GROUP BY operation,environment,state ORDER BY operation,environment,state')
    for table,label in [('DigiLockerSession','DigiLocker'),('LivenessSession','Hosted liveness'),('FaceMatchJob','Face comparison'),('AvatarJob','Avatar generation')]:
        # These face/avatar implementations are explicitly sandbox or non-BGV; never label them production proof.
        if table=='DigiLockerSession':
            data=rows(c,'SELECT environment,state,COUNT(*) AS checks FROM "DigiLockerSession" GROUP BY environment,state')
        else:data=rows(c,'SELECT state,COUNT(*) AS checks FROM "'+table+'" GROUP BY state')
        for row in data:results.append({'operation':label,'environment':row.get('environment','not an identity check' if table=='AvatarJob' else 'preproduction'),'state':row['state'],'checks':row['checks']})
    pauses=rows(c,'SELECT environment,operation,error_code,paused_until,updated_at FROM "SignzyGuard" WHERE active=1 AND (paused_until=0 OR paused_until>?) ORDER BY updated_at DESC LIMIT 50',(int(time.time()),))
    errors=rows(c,'SELECT reference,occurred_at,user_id,endpoint,error_type FROM "ErrorReport" ORDER BY occurred_at DESC LIMIT 200')
    # Recent application errors: the last 7 days by default ("Show older" asks for all), plain endpoint names.
    from datetime import datetime,timezone
    cutoff=(now or time.time())-ERRORS_DAYS*86400
    def when(value):
        try:
            moment=datetime.fromisoformat(str(value).replace('Z','+00:00'))
            return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()
        except ValueError:
            return None
    older=0
    if not errors_all:
        kept=[e for e in errors if (when(e['occurred_at']) or 0)>=cutoff];older=len(errors)-len(kept);errors=kept
    errors=[{'reference':e['reference'],'occurred_at':e['occurred_at'],'user_id':e['user_id'],'where':endpoint_label(e['endpoint']),'error_type':e['error_type']} for e in errors[:50]]
    for row in results:row['label']=OPERATION_LABELS.get(row['operation'],str(row['operation']).replace('_',' ').capitalize())
    import verification_stuck   # speed-verify Part B: where each member is in verification
    stuck=verification_stuck.summary(c)
    return {'rows':results,'pauses':pauses,'errors':errors,'errors_window':'all' if errors_all else f'last {ERRORS_DAYS} days','older_errors':older,'stuck':stuck['members'],'stuck_by_step':stuck['by_step'],'notes':['Check counts are request/session records, not distinct verified people. Sandbox results remain labelled sandbox.',
        'Technical errors are not identity failures. No raw provider response, document, stack trace or private error message is exposed.',
        'The existing CLI recovery procedure is still required to clear a provider pause. No paid check can be retriggered here.',
        'Where members are: one row per member still in onboarding, blocked first, then the longest waiting. Internal ids only.']}

MARKETING_DAYS=(7,30,90)


def marketing(c, page=1, days=None, city='', now=None):
    """App sign-ups (enabled accounts) by city and by IST day, with the page's date range (7/30/90 days
    or all time) and city filter. Distinct accounts; the city list is paged 50 at a time (perf-limit)."""
    from datetime import datetime,timedelta,timezone
    from waitlist_service import ist_day
    city_sql="COALESCE(NULLIF("+js(c,'city')+",''),'Not set')"
    accounts=rows(c,'SELECT a.user_id,a.created_at,'+city_sql+' AS city FROM "Account" a JOIN "User" u ON u.id=a.user_id WHERE a.auth_enabled=1')
    today=ist_day(int(now or time.time()))
    since=today-timedelta(days=days-1) if days else None
    first=today-timedelta(days=(days or 90)-1)
    counts={};by_day={};kept=set();all_cities=set()
    for a in accounts:
        all_cities.add(a['city'])
        day=ist_day(a['created_at'])
        if since and (day is None or day<since):continue
        if city and a['city']!=city:continue
        kept.add(a['user_id']);counts[a['city']]=counts.get(a['city'],0)+1
        if day and day>=first:by_day[day]=by_day.get(day,0)+1
    ordered=sorted(counts.items(),key=lambda kv:(-kv[1],kv[0]))
    city_rows=[{'city':k,'registrations':v} for k,v in ordered[(page-1)*50:(page-1)*50+51]]
    series=[{'day':(first+timedelta(days=i)).isoformat(),'registrations':by_day.get(first+timedelta(days=i),0)} for i in range((today-first).days+1)]
    paid=rows(c,'SELECT b.user_id,b.mode FROM "BillingPurchase" b JOIN "Account" a ON a.user_id=b.user_id WHERE a.auth_enabled=1 AND b.payment_status=? AND b.refund_status=?',('captured','none'))
    by_mode={}
    for p in paid:
        if p['user_id'] in kept:by_mode.setdefault(p['mode'],set()).add(p['user_id'])
    payments=[{'mode':m,'users':len(v)} for m,v in sorted(by_mode.items())]
    verified=rows(c,"SELECT DISTINCT b.user_id FROM \"BillingPurchase\" b WHERE b.product='verification' AND b.payment_status=? AND b.refund_status=?",('captured','none'))
    summary={'app_signups':len(kept),'paid_verifications':sum(1 for v in verified if v['user_id'] in kept),
             'paid_test':sum(len(v) for m,v in by_mode.items() if m!='live'),'paid_live':len(by_mode.get('live',set()))}
    return {'cities':city_rows[:50],'page':page,'has_more':len(city_rows)>50,'payments':payments,'by_day':list(reversed(series)),'summary':summary,
            'days':days or 'all','city':city,'city_options':sorted(all_cities),'timezone':'IST',
            'rule':'App sign-ups count distinct enabled accounts; the waitlist counts people (the same name and email once). Days are India time (IST).','notes':['City and payment figures cover enabled accounts; they do not establish campaign attribution.',
        'Captured sandbox payments are test transactions, not revenue. Live payments are shown separately.',
        'Downloads, first opens, campaign spend, acquisition cost and campaign attribution are not connected in this release.',
        'Brand Meadows billable registrations are not calculated until the contractual definition, billing period and exclusions are confirmed.'],
        'unavailable':['App downloads','Campaign attribution','Acquisition cost','Brand Meadows invoice count']}

def audit_log(c):
    return {'rows':rows(c,'SELECT i.email,a.action,a.section,a.created_at FROM "AdminAudit" a LEFT JOIN "AdminIdentity" i ON i.id=a.admin_id ORDER BY a.created_at DESC LIMIT 100'),
            'notes':['Audit entries store the administrator, action, section and time. Search terms, passwords, codes and member details are not logged.']}


def user_summary(c, user_id):
    account=rows(c,'SELECT a.user_id,a.auth_enabled,a.locked_at,a.lock_reason,u.journey_state,u.bgv_status FROM "Account" a JOIN "User" u ON u.id=a.user_id WHERE a.user_id=?',(user_id,))
    if not account:return None
    for item in account:item['locked']=item.get('locked_at') is not None;item['auth_enabled']=bool(item['auth_enabled'])   # admin-fixes: Yes/No, never 1/0
    lock_history=rows(c,'SELECT action,reason,admin_id,created_at FROM "MemberLockEvent" WHERE user_id=? ORDER BY created_at DESC LIMIT 20',(user_id,))
    checks=rows(c,'SELECT operation,environment,state,created_at,updated_at FROM "BgvRequest" WHERE user_id=? ORDER BY created_at DESC LIMIT 50',(user_id,))
    for table,label in [('DigiLockerSession','DigiLocker'),('LivenessSession','Hosted liveness'),('FaceMatchJob','Face comparison'),('AvatarJob','Avatar generation')]:
        field='user_id' if table=='DigiLockerSession' else 'id'
        columns='environment,state,created_at,updated_at' if table=='DigiLockerSession' else 'state,created_at,updated_at'
        result=rows(c,'SELECT '+columns+' FROM "'+table+'" WHERE '+field+'=? ORDER BY created_at DESC LIMIT 5',(user_id,))
        for r in result:checks.append({'operation':label,'environment':r.get('environment','not an identity check' if table=='AvatarJob' else 'preproduction'),'state':r['state'],'created_at':r['created_at'],'updated_at':r['updated_at']})
    return {'account':account,'lock_history':lock_history,'checks':checks,'errors':rows(c,'SELECT reference,occurred_at,endpoint,error_type FROM "ErrorReport" WHERE user_id=? ORDER BY occurred_at DESC LIMIT 20',(user_id,)),
        'notes':['Private user summary. No identity images, health details, Guru conversations or raw provider records are returned.','Read-only: use established operator procedures for recovery; this page cannot approve checks or repeat paid calls.']}


def check_records(c,operation,environment,state,page=1):
    tables={'DigiLocker':('DigiLockerSession','user_id'),'Hosted liveness':('LivenessSession','id'),'Face comparison':('FaceMatchJob','id'),'Avatar generation':('AvatarJob','id')}
    if operation in tables:
        table,uid=tables[operation]
        expected='not an identity check' if operation=='Avatar generation' else 'preproduction'
        if operation!='DigiLocker' and environment!=expected:raise ValueError('Invalid environment')
        condition='state=?';args=[state]
        if operation=='DigiLocker':condition+=' AND environment=?';args.append(environment)
        statement='SELECT '+uid+' AS user_id,state,created_at,updated_at FROM "'+table+'" WHERE '+condition
    else:
        statement='SELECT user_id,operation,environment,state,created_at,updated_at FROM "BgvRequest" WHERE operation=? AND environment=? AND state=?'
        args=[operation,environment,state]
    result=rows(c,statement+' ORDER BY created_at DESC LIMIT 51 OFFSET ?',(*args,(page-1)*50))
    return {'rows':result[:50],'page':page,'has_more':len(result)>50,'notes':['These are individual request/session records, not distinct people. Raw provider evidence is excluded.']}
