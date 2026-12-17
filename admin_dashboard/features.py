"""admin-fixes Part B (owner approved 2 Dec): sign-up funnel (A), member timeline (B), internal notes (C),
problem-report triage (D), CSV export (E) and the Overview health strip (F). The header search (G) uses
reports.users. Everything here is read-only except notes and triage, which the routes audit.

Privacy: no names, full phones, emails, documents, provider bodies or tokens leave this module. Contacts
in exports are masked; a member's notes are never read by any member API (they live only here)."""
import csv
import io
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone

import auth_sessions
import db

# ── shared helpers ──────────────────────────────────────────────────────────────────────────

def _rows(conn, sql, args=()):
    return [dict(r) for r in auth_sessions.sql(conn, sql, args).fetchall()]


def epoch(value):
    """Any stored time (epoch number, epoch text or ISO text) as whole seconds, or None."""
    if value is None or value == '':
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if re.fullmatch(r'\d{9,12}(\.\d+)?', text):
        return int(float(text))
    try:
        moment = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    return int((moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp())


def _json(c, key):
    # The same safe projection reports.js() uses (allow-listed keys only).
    from admin_dashboard import reports
    return reports.js(c, key)


TEST_PREFIXES = ('test_', 'u_', 'tester_', 'demo_', 'seed_', 'synthetic')


def is_test_account(user_id, reviewer=0):
    """Reviewer accounts, seeded/synthetic ids and the fixed test pairs. Members who signed up
    themselves (su_…) count as real, including the owner's own test member."""
    uid = str(user_id or '')
    pairs = {x.strip() for x in re.split(r'[\s,;:]+', os.environ.get('DHASHU_FIXED_TEST_PAIRS', '')) if x.strip()}
    return bool(reviewer) or uid.startswith(TEST_PREFIXES) or uid in pairs


# ── A. sign-up funnel ───────────────────────────────────────────────────────────────────────

# "Chemistry saved" is recorded from 2 Dec 2026 (00:00 IST). Earlier members show as unknown.
CHEMISTRY_SINCE = 1796149800
STEPS = [('signed_up', 'Signed up'), ('vision', 'Vision'), ('stats', 'Stats'), ('chemistry', 'Chemistry'),
         ('paid', 'Paid'), ('digilocker', 'DigiLocker'), ('face', 'Face check'), ('verified', 'Verified')]
STEP_KEYS = [k for k, _ in STEPS]


def step_sql(c):
    """One boolean SQL expression per step, over Account a JOIN User u (allow-listed JSON keys only)."""
    return {
        'signed_up': '1=1',
        'vision': _json(c, 'vision_schema_version') + "='2'",
        'stats': _json(c, 'signup_stats_saved') + " IN ('true','1')",
        'chemistry': "COALESCE(" + _json(c, 'chemistry_saved_at') + ",'') <> ''",
        'paid': '''EXISTS (SELECT 1 FROM "BillingPurchase" b WHERE b.user_id=a.user_id AND b.product='verification' AND b.payment_status='captured' AND b.refund_status='none')''',
        'digilocker': '''EXISTS (SELECT 1 FROM "DigiLockerSession" d WHERE d.user_id=a.user_id AND d.state='complete')''',
        'face': '''(EXISTS (SELECT 1 FROM "LivenessSession" l WHERE l.id=a.user_id AND l.state='matched') OR EXISTS (SELECT 1 FROM "FaceMatchJob" f WHERE f.id=a.user_id AND f.state='matched'))''',
        'verified': "u.bgv_status='verified'",
    }


def reached_sql(c, step):
    """bgv-results "Funnel fix": a member has reached a step when they reached it OR any later step
    (the furthest step reached counts down the chain). Fixed text from step_sql() only."""
    exprs = step_sql(c)
    # CASE: a missing JSON key is NULL, and NOT (NULL OR ...) would silently drop the member from the list.
    return '(' + ' OR '.join('(CASE WHEN ' + exprs[k] + ' THEN 1 ELSE 0 END)=1' for k in STEP_KEYS[STEP_KEYS.index(step):]) + ')'


# 4 Dec: while an active Signzy pause holds a step, the members at it are waiting for Signzy, not stuck. Only an
# outcome Signzy may already have run (DigiLocker outcome_unknown, a face result 'unknown') stays stuck. Fixed SQL.
PAUSE_HELD = {
    'digilocker': ('digilocker', '''EXISTS (SELECT 1 FROM "DigiLockerSession" d WHERE d.user_id=a.user_id AND d.state='outcome_unknown')'''),
    'face': ('liveness', '''EXISTS (SELECT 1 FROM "LivenessSession" l WHERE l.id=a.user_id AND l.state='unknown')'''),
}


def stuck_condition(c, step):
    """Users list filter 'stuck:<step>': the furthest step reached is the step before this one
    (cumulative, the same rule as the funnel counts). Chemistry 'unknown' members are listed at Chemistry.
    4 Dec: members held only by an active Signzy pause on this step are left out (see PAUSE_HELD)."""
    if step not in STEP_KEYS or step == 'signed_up':
        raise ValueError('Invalid account filter')
    previous = STEP_KEYS[STEP_KEYS.index(step) - 1]
    sql = reached_sql(c, previous) + ' AND NOT ' + reached_sql(c, step)
    if step in PAUSE_HELD:
        import signzy_guard
        guarded, still_stuck = PAUSE_HELD[step]
        if signzy_guard.pause_for(c, signzy_guard.STEP_OPERATIONS[guarded], signzy_guard.configured_environment()):
            sql += ' AND ' + still_stuck
    return sql, ()


FUNNEL_RULE = ('Cumulative: a member counts at every step up to the furthest step they reached, so each step is at most '
               'the one before. Distinct members; test accounts are left out unless included.')


def funnel(c, city='', days=None, include_tests=False, now=None):
    """Cumulative counts (bgv-results "Funnel fix"): each member is counted at every step up to the
    furthest step they reached. Steps used to be counted independently, so a member who did DigiLocker
    before the payment step existed made DigiLocker larger than Paid and the drop-off negative.
    One SQL statement computes every step per member (indexed lookups); Python only adds them up."""
    now = int(now or time.time())
    exprs = step_sql(c)
    city_sql = "COALESCE(NULLIF(" + _json(c, 'city') + ",''),'Not set')"
    columns = ','.join(f'CASE WHEN {exprs[k]} THEN 1 ELSE 0 END AS s_{k}' for k in STEP_KEYS)
    # Built only from STEP_KEYS and step_sql() (fixed text and allow-listed JSON keys); no request value reaches it.
    rows = _rows(c, f'SELECT a.user_id,a.created_at,a.reviewer,{city_sql} AS city,{columns} FROM "Account" a JOIN "User" u ON u.id=a.user_id')
    since = now - days * 86400 if days else None
    cities, counts, unknown, tests_left_out = set(), {k: 0 for k in STEP_KEYS}, 0, 0
    for r in rows:
        cities.add(r['city'])
        if not include_tests and is_test_account(r['user_id'], r.get('reviewer')):
            tests_left_out += 1
            continue
        if city and r['city'] != city:
            continue
        created = epoch(r['created_at'])
        if since and (created is None or created < since):
            continue
        furthest = max(i for i, k in enumerate(STEP_KEYS) if i == 0 or int(r['s_' + k]))
        for i, k in enumerate(STEP_KEYS):
            if i <= furthest:
                counts[k] += 1
        # Stopped at Stats before Chemistry was recorded: unknown, shown apart, never a drop.
        if STEP_KEYS[furthest] == 'stats' and created is not None and created < CHEMISTRY_SINCE:
            unknown += 1
    steps, previous, first = [], None, counts[STEP_KEYS[0]]
    for key, label in STEPS:
        n = counts[key]
        held = unknown if key == 'chemistry' else 0
        drop = None if previous is None else previous - n - held
        assert drop is None or drop >= 0, 'a cumulative funnel never grows'
        step = {'key': key, 'label': label, 'count': n, 'drop': drop,
                'drop_pct': None if previous in (None, 0) else round(100 * drop / previous, 1),
                'conversion_pct': round(100 * n / first, 1) if first else None,
                'clickable': key != 'signed_up', 'biggest_drop': False}
        if key == 'chemistry':
            step['unknown'] = unknown
        steps.append(step)
        previous = n
    top = max((s for s in steps if s['drop']), key=lambda s: (s['drop'], s['drop_pct'] or 0), default=None)
    if top:
        top['biggest_drop'] = True
    return {'steps': steps, 'chemistry_unknown': unknown, 'cities': sorted(cities), 'city': city, 'days': days,
            'include_tests': include_tests, 'test_accounts_left_out': 0 if include_tests else tests_left_out, 'rule': FUNNEL_RULE,
            'chemistry_note': 'Chemistry is recorded from 2 Dec 2026. Members who stopped at Stats before then show as unknown, never counted as a drop; a member who reached a later step counts as having passed it.'}


# ── B. member timeline ──────────────────────────────────────────────────────────────────────

PLAIN = {'complete': 'complete', 'outcome_unknown': 'outcome unknown', 'needs_review': 'needs review', 'not_confirmed': 'cancelled at DigiLocker',
         'awaiting_consent': 'link sent', 'unavailable': 'refused by the provider', 'matched': 'passed', 'not_matched': 'did not pass',
         'creating': 'starting', 'retrieving': 'retrieving', 'reset': 'reset by an admin', 'expired': 'expired', 'queued': 'queued', 'unknown': 'outcome unknown',
         'abandoned': 'not finished by the member', 'failed': 'could not finish (member can try again)'}
PRODUCTS = {'verification': 'Verification', 'guru': 'Guru', 'date_mechanics': 'Date mechanics', 'relationship_entry': 'Relationship entry',
            'engagement_marriage': 'Engagement and marriage', 'late_cancellation': 'Late cancellation'}


def _plain(state):
    return PLAIN.get(state, str(state or '').replace('_', ' '))


def _money(minor):
    return 'Rs ' + format(int(minor or 0) // 100, ',')


def _admins(conn):
    try:
        return {r['id']: r['email'] for r in _rows(conn, 'SELECT id, email FROM "AdminIdentity"')}
    except Exception:   # noqa: BLE001 - a database without the admin tables: show "admin"
        return {}


def _safe(conn, sql, args):
    try:
        return _rows(conn, sql, args)
    except Exception:   # noqa: BLE001 - a table this database does not have yet: no events from it
        if hasattr(conn, 'rollback') and db._is_postgres_connection(conn):
            conn.rollback()
        return []


def timeline(conn, user_id, page=1, per_page=50):
    """One date-ordered list (newest first, 50 a page) of what happened to a member: time, plain
    label, icon, who. Never provider data, documents, message text, full phone or email."""
    admins = _admins(conn)
    who_admin = lambda admin_id: admins.get(admin_id, 'admin')   # noqa: E731
    ev = []
    add = lambda at, icon, label, who='member', extra=None: ev.append({'at': epoch(at), 'icon': icon, 'label': label, 'who': who, **(extra or {})})   # noqa: E731
    for r in _safe(conn, 'SELECT created_at FROM "Account" WHERE user_id=?', (user_id,)):
        add(r['created_at'], 'users', 'Account created')
    user = db.fetch_one(conn, 'User', id=user_id) if conn else None
    stats = db.load_json_field(user.get('stats_json'), {}) if user else {}
    if stats.get('chemistry_saved_at'):
        add(stats['chemistry_saved_at'], 'star', 'Chemistry saved (sign-up step)')
    for r in _safe(conn, 'SELECT id,product,amount,status,payment_status,refund_status,created_at,updated_at,refund_reason FROM "BillingPurchase" WHERE user_id=? ORDER BY created_at DESC LIMIT 100', (user_id,)):
        name = PRODUCTS.get(r['product'], r['product'])
        if r['status'] in ('quoted', 'create_failed'):
            continue
        add(r['created_at'], 'payment', f'Payment started · {name} · {_money(r["amount"])}')
        if r['payment_status'] == 'captured':
            add(r['updated_at'], 'payment', f'Paid · {name} · {_money(r["amount"])}', extra={'receipt_id': r['id'], 'receipt_number': 'DS-' + r['id'][:10].upper()})
        if r['refund_status'] == 'processed':
            add(r['updated_at'], 'back', f'Refunded · {name} · {_money(r["amount"])}', who='admin')
    for r in _safe(conn, 'SELECT state,created_at,updated_at FROM "DigiLockerSession" WHERE user_id=? ORDER BY created_at DESC LIMIT 50', (user_id,)):
        add(r['created_at'], 'verified', 'DigiLocker link requested')
        if r['state'] not in ('creating',):
            add(r['updated_at'], 'verified', 'DigiLocker: ' + _plain(r['state']), who='system')
    for r in _safe(conn, 'SELECT state,updated_at FROM "LivenessSession" WHERE id=?', (user_id,)):
        add(r['updated_at'], 'eye', f'Live face check: {_plain(r["state"])}', who='system')
    for r in _safe(conn, 'SELECT state,updated_at FROM "FaceMatchJob" WHERE id=?', (user_id,)):
        add(r['updated_at'], 'eye', f'Face comparison: {_plain(r["state"])}', who='system')
    for r in _safe(conn, 'SELECT operation,state,updated_at FROM "BgvRequest" WHERE user_id=? ORDER BY updated_at DESC LIMIT 100', (user_id,)):
        add(r['updated_at'], 'verified', f'Background check · {str(r["operation"]).replace("_", " ")}: {_plain(r["state"])}', who='system')
    for r in _safe(conn, 'SELECT kind,created_at,revoked_at FROM "AuthSession" WHERE user_id=? ORDER BY created_at DESC LIMIT 100', (user_id,)):
        add(r['created_at'], 'lock', 'Signed in (' + ('app' if r['kind'] == 'mobile' else 'web') + ')')
        if r['revoked_at']:
            add(r['revoked_at'], 'lock', 'Session revoked', who='system')
    for r in _safe(conn, 'SELECT action,admin_id,created_at FROM "MemberLockEvent" WHERE user_id=? ORDER BY created_at DESC LIMIT 50', (user_id,)):
        add(r['created_at'], 'lock', 'Member locked' if r['action'] == 'lock' else 'Member unlocked', who=who_admin(r['admin_id']))
    for r in _safe(conn, 'SELECT admin_id,created_at FROM "AvatarLockRelease" WHERE user_id=? ORDER BY created_at DESC LIMIT 50', (user_id,)):
        add(r['created_at'], 'back', 'Avatar 30-day wait released', who=who_admin(r['admin_id']))
    for r in _safe(conn, 'SELECT category,created_at FROM "ProblemReport" WHERE user_id=? ORDER BY created_at DESC LIMIT 50', (user_id,)):
        add(r['created_at'], 'warning', 'Problem report · ' + str(r['category']))
    for r in _safe(conn, 'SELECT step,previous_state,actor,created_at FROM "VerificationReset" WHERE user_id=? ORDER BY created_at DESC LIMIT 50', (user_id,)):
        add(r['created_at'], 'back', f'Verification reset · {r["step"]} (was {_plain(r["previous_state"])})', who=who_admin(r['actor']))
    for r in _safe(conn, 'SELECT author_email,created_at,replaces_id FROM "AdminNote" WHERE user_id=? AND deleted_at IS NULL ORDER BY created_at DESC LIMIT 100', (user_id,)):
        add(r['created_at'], 'audit', 'Admin note edited' if r['replaces_id'] else 'Admin note added', who=r['author_email'])
    ev = [e for e in ev if e['at'] is not None]
    ev.sort(key=lambda e: e['at'], reverse=True)
    start = (page - 1) * per_page
    return {'events': ev[start:start + per_page], 'page': page, 'has_more': len(ev) > start + per_page, 'total': len(ev)}


# ── C. internal notes ───────────────────────────────────────────────────────────────────────

NOTE_MAX = 1000


def _note_text(body):
    if not isinstance(body, str):
        raise ValueError('Write a note.')
    text = body.replace('\r\n', '\n').strip()
    if not 1 <= len(text) <= NOTE_MAX:
        raise ValueError(f'Notes are 1 to {NOTE_MAX} characters.')
    if any(ord(ch) < 32 and ch not in '\n\t' for ch in text):
        raise ValueError('Notes are plain text.')
    return text


def notes(conn, user_id):
    """Current notes (newest first): not superseded by an edit, not deleted."""
    return _rows(conn, '''SELECT id,body,author_email,created_at,replaces_id FROM "AdminNote"
        WHERE user_id=? AND superseded_at IS NULL AND deleted_at IS NULL ORDER BY created_at DESC, id LIMIT 200''', (user_id,))


def add_note(conn, user_id, body, admin_id, admin_email, replaces=None):
    text = _note_text(body)
    if not isinstance(user_id, str) or not 1 <= len(user_id) <= 128 or not db.fetch_one(conn, 'User', id=user_id):
        raise LookupError('Member not found.')
    now = int(time.time())
    with auth_sessions.transaction(conn):
        if replaces:
            old = auth_sessions.sql(conn, '''UPDATE "AdminNote" SET superseded_at=? WHERE id=? AND user_id=? AND superseded_at IS NULL AND deleted_at IS NULL''',
                                    (now, replaces, user_id))
            if old.rowcount != 1:
                raise LookupError('That note changed or was removed. Refresh the notes.')
        note_id = uuid.uuid4().hex
        auth_sessions.sql(conn, '''INSERT INTO "AdminNote" (id,user_id,body,author_id,author_email,created_at,replaces_id) VALUES (?,?,?,?,?,?,?)''',
                          (note_id, user_id, text, admin_id, admin_email, now, replaces))
    return note_id


def delete_note(conn, note_id, admin_id):
    with auth_sessions.transaction(conn):
        changed = auth_sessions.sql(conn, '''UPDATE "AdminNote" SET deleted_at=?, deleted_by=? WHERE id=? AND deleted_at IS NULL AND superseded_at IS NULL''',
                                    (int(time.time()), admin_id, note_id))
    if changed.rowcount != 1:
        raise LookupError('That note is not there any more. Refresh the notes.')


# ── D. problem reports triage ───────────────────────────────────────────────────────────────

TRIAGE = ('open', 'in_progress', 'resolved')


def triage_of(row):
    return row.get('triage') or ('resolved' if row.get('status') == 'closed' else 'open')


def problems(conn, status='', limit=200):
    """Reports with their triage state (no message text in the list; the member page shows none either)."""
    if status and status not in TRIAGE:
        raise ValueError('Unknown status.')
    rows = _rows(conn, '''SELECT id,user_id,category,app_version,status,created_at,triage,assignee,reply_note,triaged_at,triaged_by
        FROM "ProblemReport" ORDER BY created_at DESC LIMIT 1000''')
    admins = _admins(conn)
    out = []
    for r in rows:
        state = triage_of(r)
        if status and state != status:
            continue
        out.append({'report_id': r['id'], 'member': r['user_id'], 'category': r['category'], 'app_version': r['app_version'],
                    'created_at': r['created_at'], 'triage': state, 'assignee': r['assignee'], 'reply_note': r['reply_note'],
                    'triaged_at': r['triaged_at'], 'triaged_by': admins.get(r['triaged_by']) if r['triaged_by'] else None})
        if len(out) >= limit:
            break
    return out


def open_problem_count(conn):
    try:
        rows = _rows(conn, 'SELECT status,triage FROM "ProblemReport"')
    except Exception:   # noqa: BLE001
        return None
    return sum(1 for r in rows if triage_of(r) in ('open', 'in_progress'))


def set_triage(conn, report_id, state, assignee, reply_note, admin_id):
    if state not in TRIAGE:
        raise ValueError('Choose Open, In progress or Resolved.')
    admins = {e.lower() for e in _admins(conn).values()}
    assignee = (assignee or '').strip().lower() or None
    if assignee and assignee not in admins:
        raise ValueError('Assign to an admin email, or leave it empty.')
    if reply_note is not None and (not isinstance(reply_note, str) or len(reply_note.strip()) > NOTE_MAX):
        raise ValueError(f'The reply note is at most {NOTE_MAX} characters.')
    with auth_sessions.transaction(conn):
        changed = auth_sessions.sql(conn, '''UPDATE "ProblemReport" SET triage=?, assignee=?, reply_note=?, triaged_at=?, triaged_by=? WHERE id=?''',
                                    (state, assignee, (reply_note or '').strip() or None, int(time.time()), admin_id, report_id))
    if changed.rowcount != 1:
        raise LookupError('Problem report not found.')


# ── E. CSV export ───────────────────────────────────────────────────────────────────────────

FORMULA_START = ('=', '+', '-', '@', '\t', '\r')


def cell(value):
    """A CSV cell a spreadsheet will never run: text starting with = + - @ tab or CR gets an apostrophe."""
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    text = str(value)
    return "'" + text if text.startswith(FORMULA_START) else text


def mask_email(value):
    local, _, domain = str(value or '').partition('@')
    return (local[:2] + '•••@' + domain) if domain else ''


def mask_phone(digits):
    d = ''.join(ch for ch in str(digits or '') if ch.isdigit())
    return (d[-10:-8] + '••••' + d[-2:]) if len(d) >= 4 else ''


def to_csv(headers, rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\r\n')
    writer.writerow(headers)
    for row in rows:
        writer.writerow([cell(row.get(h)) for h in headers])
    return '﻿' + out.getvalue()      # UTF-8 with BOM so Excel opens it correctly


def export_name(kind, now=None):
    day = datetime.fromtimestamp(now or time.time(), timezone.utc).strftime('%Y-%m-%d')
    return f'dhashu-{kind}-{day}.csv'


# ── F. health strip ─────────────────────────────────────────────────────────────────────────

TONE_LEVEL = {'green': 'ok', 'blue': 'waiting_client', 'amber': 'restricted', 'red': 'problem'}


def _chip(key, label, tone, text):
    # provider-levels: every chip carries the same four levels as Provider status (words + icon).
    import provider_status
    level = TONE_LEVEL.get(tone, 'problem')
    return {'key': key, 'label': label, 'tone': tone, 'text': text, 'level': level, 'level_label': provider_status.LEVELS[level]['label']}


def _ago(seconds):
    seconds = max(0, int(seconds))
    return f'{max(1, seconds // 60)} min ago' if seconds < 7200 else f'{seconds // 3600} h ago' if seconds < 172800 else f'{seconds // 86400} days ago'


def provider_chips(conn, now=None):
    """provider-levels: the last Check now result per provider (from the audit; no provider is called)
    and the web service's own OTP SMS signal, in the four Provider status levels."""
    import delivery_signal
    import provider_status
    now = int(now or time.time())
    chips = []
    signal = delivery_signal.last(conn, 'msg91', now)
    if signal['failing']:
        chips.append(_chip('otp_sms', 'OTP SMS', 'red', 'Sends failing (last failure ' + _ago(now - signal['last_failure']) + ')'))
    elif signal['recent_success']:
        chips.append(_chip('otp_sms', 'OTP SMS', 'green', 'Last sent ' + _ago(now - signal['last_success'])))
    else:
        chips.append(_chip('otp_sms', 'OTP SMS', 'amber', 'None sent in the last 24 h'))
    for provider, last in provider_status.last_known(conn).items():
        chips.append(_chip('provider_' + provider, provider_status.NAMES.get(provider, provider), last['tone'],
                           last['level_label'] + ' · checked ' + _ago(now - last['checked_at'])))
    return chips


def health(conn, now=None):
    """Small read-only status chips for the top of Overview. No provider is called here
    (Provider status keeps the live checks). Tone is green/amber/red and always has words."""
    import billing_catalog
    now = int(now or time.time())
    chips = []
    try:
        auth_sessions.sql(conn, 'SELECT 1').fetchone()
        chips.append(_chip('server', 'Server', 'green', 'Ready (database answers)'))
    except Exception:   # noqa: BLE001
        chips.append(_chip('server', 'Server', 'red', 'Database not answering'))
    deploy = os.environ.get('RAILWAY_GIT_COMMIT_SHA') or os.environ.get('RAILWAY_DEPLOYMENT_ID')
    if deploy:
        chips.append(_chip('deploy', 'Last deploy', 'green', ('commit ' if os.environ.get('RAILWAY_GIT_COMMIT_SHA') else 'deployment ') + deploy[:7]))
    last = None
    try:
        last = max((r['received_at'] for r in _rows(conn, 'SELECT received_at FROM "BillingEvent"') if r.get('received_at')), default=None)
    except Exception:   # noqa: BLE001
        pass
    if last:
        age = max(0, now - int(last))
        words = f'{age // 60} min ago' if age < 7200 else f'{age // 3600} h ago' if age < 172800 else f'{age // 86400} days ago'
        chips.append(_chip('webhook', 'Razorpay webhook', 'green' if age < 7 * 86400 else 'amber', 'Last received ' + words))
    else:
        chips.append(_chip('webhook', 'Razorpay webhook', 'amber', 'None received yet'))
    mode = billing_catalog.mode()
    chips.append(_chip('billing', 'Billing', 'green' if mode == 'live' else 'amber',
                       {'test': 'Test payments (no real money)', 'sandbox': 'Sandbox (Rs 1 test)', 'live': 'Live payments', 'live_pilot': 'Live pilot', 'disabled': 'Payments off'}.get(mode, mode)))
    if billing_catalog.payment_bypass():
        chips[-1] = _chip('billing', 'Billing', 'red', 'Bypass on (development only)')
    try:
        import signzy_guard
        active = [r for r in signzy_guard.status(conn) if r['active']]
        chips.append(_chip('signzy', 'Signzy', 'red' if active else 'green', f'{len(active)} active pause' + ('s' if len(active) != 1 else '') if active else 'No active pause'))
    except Exception:   # noqa: BLE001
        chips.append(_chip('signzy', 'Signzy', 'amber', 'Pause state unavailable'))
    try:
        import push_service
        state = push_service.status()                      # secret-free; reads settings only, sends nothing
        chips.append(_chip('push', 'Push', 'green' if state['enabled'] else 'amber', 'On' if state['enabled'] else state.get('message') or 'Off'))
    except Exception:   # noqa: BLE001
        chips.append(_chip('push', 'Push', 'amber', 'Push state unavailable'))
    chips.append(_chip('sentry', 'Sentry', 'green' if os.environ.get('SENTRY_DSN') else 'amber', 'DSN set' if os.environ.get('SENTRY_DSN') else 'DSN not set'))
    try:   # guru-admin: the same Paid / Free setting the Guru page and the app read
        import guru_admin, launch_controls
        if launch_controls.GUIDED_GURU:
            chips.append(_chip('guru', 'Guru', 'green', 'Free guide'))
        else:
            free = guru_admin.access_mode(conn) == 'free_for_all'
            chips.append(_chip('guru', 'Guru', 'amber' if free else 'green', 'Free for everyone' if free else 'Paid (₹199/month)'))
    except Exception:   # noqa: BLE001
        pass
    try:
        chips.extend(provider_chips(conn, now))
    except Exception:   # noqa: BLE001 - the strip never breaks Overview
        pass
    if mode == 'test':
        import pay_service
        testers = len(pay_service.guru_testers({'DHASHU_GURU_TESTERS': os.environ.get('DHASHU_GURU_TESTERS', '')}))
        if testers:
            chips.append(_chip('guru_testers', 'Guru testers', 'amber', f'{testers} (test mode)'))
    return chips
