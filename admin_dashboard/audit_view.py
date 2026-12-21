"""provider-levels + Access audit (owner, 2 Dec 12:17): the access audit in plain words.

AdminAudit rows stay as they are (id, admin_id, action, section, created_at); nothing is added to
them. This module turns each row into a sentence ("Report view" + providers -> "Opened Provider
status"), sorts it into a type (change / view / check / export / signin), groups repeated page views,
and, for one row on request, derives the target and a reason preview from the record the action
wrote (lock event, reset, refund, triage, note) by the same admin within a few seconds. Member ids are
masked; note bodies, problem messages, search text and secrets are never returned.
"""
import re
import time
from datetime import datetime, timedelta, timezone

import billing_catalog

IST = timezone(timedelta(hours=5, minutes=30))
SECTION_NAMES = {
    'overview': 'Overview', 'users': 'Users', 'sessions': 'Sessions', 'checks': 'Verification & errors', 'marketing': 'Marketing',
    'audit': 'Access audit', 'activities': 'Activity review', 'markets': 'City readiness', 'waitlist': 'Waitlist invites',
    'problems': 'Problem reports', 'guru': 'Guru', 'signzy': 'Signzy pauses', 'payments': 'Payments', 'resets': 'Verification resets',
    'providers': 'Provider status', 'restaurants': 'Date bookings', 'rules': 'Verification rules', 'deletions': 'Deleted accounts', 'funnel': 'Sign-up funnel', 'exports': 'Exports',
}
# Earlier audit rows can name a retired gateway: they keep reading, labelled legacy (billing_catalog.LEGACY_PROVIDERS).
PROVIDER_NAMES = {'signzy': 'Signzy', 'payu': 'PayU', 'msg91': 'MSG91', 'openai_text': 'OpenAI Guru (text)',
                  'openai_images': 'OpenAI Avatar (images)', 'firebase': 'Firebase', 'sentry': 'Sentry',
                  **{k: v for k, v in billing_catalog.LEGACY_PROVIDERS.items() if k == billing_catalog.LEGACY_GATEWAY}}
STATUS_WORDS = {'ok': 'OK', 'problem': 'Problem', 'not_configured': 'Not configured', 'waiting_client': 'Waiting for client',
                'restricted': 'Restricted, expected', 'sent': 'sent', 'failed': 'failed', 'not_sent': 'not sent', 'skipped': 'skipped'}
STEP_WORDS = {'digilocker': 'DigiLocker', 'liveness': 'Live face check'}
TYPES = ('changes', 'views', 'checks', 'exports', 'signins', 'all')
TYPE_LABELS = {'changes': 'Changes only', 'views': 'Views', 'checks': 'Checks', 'exports': 'Exports', 'signins': 'Sign-ins', 'all': 'All'}
EXACT = {
    'login_succeeded': ('Signed in', 'signin'), 'login_failed': ('Sign-in failed', 'signin'), 'logout': ('Signed out', 'signin'),
    'credentials_reset': ('Reset admin sign-in details (command line)', 'change'),
    'identity_disabled': ('Disabled an admin account (command line)', 'change'),
    'identity_created': ('Created an admin account (command line)', 'change'),
    'payment_receipt_print': ('Printed or saved a payment receipt as PDF', 'export'),
    'member_detail_view': ('Opened a member page', 'view'), 'user_summary_view': ('Opened a member summary', 'view'),
    'member_timeline_view': ("Opened a member's timeline", 'view'), 'member_notes_view': ("Opened a member's notes", 'view'),
    'bgv_member_view': ("Opened a member's background checks", 'view'), 'bgv_board_view': ('Opened the verification board', 'view'),
    'payment_receipt_view': ('Opened a payment receipt', 'view'), 'deleted_contact_lookup': ("Looked up a deleted account's contact", 'view'),
    'neighbourhood_update': ('Updated neighbourhood catalogue', 'change'),
    'market_readiness': ('Changed city readiness', 'change'), 'activity_alias_review': ('Reviewed an activity suggestion', 'change'),
    'member_lock': ('Locked a member', 'change'), 'member_unlock': ('Unlocked a member', 'change'),
    'member_avatar_release': ("Released a member's 30-day avatar wait", 'change'),
    'member_payment_clear': ("Cleared a member's stuck payment", 'change'),
    'member_payment_clear_refused': ("Tried to clear a member's stuck payment (refused)", 'change'),
    'payment_settings_view': ('Opened the payment settings', 'view'), 'payment_detail_view': ("Opened a payment's timeline", 'view'),
    'payment_links_view': ('Opened the payment links', 'view'), 'payment_webhooks_view': ('Opened the webhook log', 'view'),
    'gateway_connection_test': ('Tested a payment gateway connection', 'check'),
    'payment_check': ('Checked a payment with PayU', 'check'), 'payment_check_refused': ('A payment check with PayU was refused', 'check'),
    'payment_provider_changed': ('Changed the active payment gateway', 'change'), 'payment_provider_changed_refused': ('A payment gateway change was refused', 'change'),
    'bgv_switch_changed': ('Changed the verification (BGV) master switch', 'change'), 'bgv_switch_changed_refused': ('A verification switch change was refused', 'change'),
    'screen_protection_view': ('Opened the screenshot blocking setting', 'view'), 'screen_protection_changed': ('Changed screenshot and screen-recording blocking in the app', 'change'),
    'screen_protection_changed_refused': ('A screenshot blocking change was refused', 'change'),
    'gateway_keys_saved': ('Saved payment gateway keys', 'change'), 'gateway_keys_saved_refused': ('Saving payment gateway keys was refused', 'change'),
    'gateway_keys_removed': ('Removed saved payment gateway keys', 'change'), 'gateway_keys_removed_refused': ('Removing payment gateway keys was refused', 'change'),
    'payment_link_created': ('Created a payment link', 'change'), 'payment_link_created_refused': ('A payment link was refused', 'change'),
    'payment_link_withdrawn': ('Withdrew a payment link', 'change'), 'payment_link_withdrawn_refused': ('Withdrawing a payment link was refused', 'change'),
    'payment_refund': ('Refunded a payment', 'change'), 'payment_refund_refused': ('A refund was refused', 'change'),
    'signzy_resume': ('Resumed a Signzy pause', 'change'), 'signzy_resume_refused': ('A Signzy resume was refused (no active pause)', 'change'),
    'bgv_result_recheck': ('Re-checked a background-check result', 'change'),
    'verification_rules_saved': ('Changed the Verification rules', 'change'), 'verification_rules_restored': ('Restored an earlier version of the Verification rules', 'change'),
    'verification_rules_refused': ('A Verification rules change was refused', 'change'), 'final_approval_given': ('Gave a member final approval', 'change'),
    'final_approval_given_refused': ('A final approval was refused', 'change'),
    'session_revoke': ('Signed a member out of one session', 'change'), 'session_revoke_noop': ('Tried to end a session that had already ended', 'change'),
    'session_revoke_all': ('Signed a member out everywhere', 'change'),
    'waitlist_invite_replaced': ('Replaced a waitlist invite link', 'change'), 'waitlist_invite_marked_sent': ('Marked a waitlist invite as sent', 'change'),
    'waitlist_invite_cancelled': ('Cancelled a waitlist invite', 'change'),
    'member_note_add': ('Added a note to a member', 'change'), 'member_note_edit': ("Edited a member's note", 'change'),
    'member_note_delete': ("Deleted a member's note", 'change'),
    'restaurant_rules': ('Changed the date booking rules', 'change'), 'restaurant_slot': ('Saved a restaurant slot', 'change'),
    'restaurant_confirm': ('Confirmed a restaurant reservation', 'change'),
}


def _words(value):
    return value.replace('_', ' ')


def _report_view(section):
    return 'Opened ' + SECTION_NAMES.get(section, _words(section or 'a page').capitalize())


PATTERNS = [   # (regex, sentence builder(match, section), type)
    (r'transaction_refresh_(?P<p>' + '|'.join(sorted(PROVIDER_NAMES, key=len, reverse=True)) + r')',
     lambda m, s: f"Requested a status update for an existing {PROVIDER_NAMES[m['p']]} transaction", 'check'),
    (r'report_view', lambda m, s: _report_view(s), 'view'),
    (r'report_search', lambda m, s: 'Searched ' + SECTION_NAMES.get(s, 'a list'), 'view'),
    (r'provider_check_(?P<p>' + '|'.join(sorted(PROVIDER_NAMES, key=len, reverse=True)) + r')_(?P<st>\w+)',
     lambda m, s: f"Checked {PROVIDER_NAMES[m['p']]}: {STATUS_WORDS.get(m['st'], _words(m['st']))}", 'check'),
    (r'provider_test_push_(?P<r>\w+)', lambda m, s: 'Sent a test push to the owner: ' + STATUS_WORDS.get(m['r'], _words(m['r'])), 'check'),
    (r'provider_sentry_test_(?P<r>sent|not_sent)', lambda m, s: 'Sent a Sentry test' if m['r'] == 'sent' else 'Sentry test not sent', 'check'),
    (r'provider_avatar_test_(?P<r>\w+)', lambda m, s: 'Tested avatar generation: ' + STATUS_WORDS.get(m['r'], _words(m['r'])), 'check'),
    (r'guru_ai_test_(?P<r>\w+)', lambda m, s: 'Tested Guru AI: ' + STATUS_WORDS.get(m['r'], _words(m['r'])), 'check'),
    (r'verification_reset_(?P<step>\w+)', lambda m, s: 'Reset a verification step: ' + STEP_WORDS.get(m['step'], _words(m['step'])), 'change'),
    (r'bgv_result_recheck_refused', lambda m, s: 'A background-check re-check was refused', 'change'),
    (r'bgv_review_(?P<d>satisfied|not_satisfied|waived|invalid)(?P<refused>_refused)?',
     lambda m, s: ('A background-check review was refused' if m['refused'] else
                   {'satisfied': 'Reviewed a background check: Satisfied', 'not_satisfied': 'Reviewed a background check: Not satisfied',
                    'waived': 'Waived a background check', 'invalid': 'Sent an invalid background-check review'}[m['d']]), 'change'),
    (r'waitlist_invite_(?P<st>\w+)', lambda m, s: 'Created a waitlist invite (' + _words(m['st']) + ')', 'change'),
    (r'problem_triage_(?P<t>\w+)', lambda m, s: 'Set a problem report to ' + _words(m['t']), 'change'),
    (r'export_(?P<k>[a-z_]+)(?: rows=(?P<n>\d+))?.*', lambda m, s: f"Exported {_words(m['k'])} as CSV" + (f" ({m['n']} rows)" if m['n'] else ''), 'export'),
]
_COMPILED = [(re.compile(rx + r'\Z'), build, kind) for rx, build, kind in PATTERNS]


def describe(action, section=None):
    """(sentence, type, known). type is change / view / check / export / signin."""
    action = str(action or '')
    if action in EXACT:
        sentence, kind = EXACT[action]
        if action == 'market_readiness' and section:
            sentence += ': ' + str(section)
        return sentence, kind, True
    for rx, build, kind in _COMPILED:
        m = rx.match(action)
        if m:
            return build(m, section), kind, True
    return _words(action).capitalize() or 'Unknown action', 'change', False


def section_name(action, section):
    if action in ('market_readiness', 'activity_alias_review'):     # their section column holds a city / activity
        return {'market_readiness': 'City readiness', 'activity_alias_review': 'Activity review'}[action]
    return SECTION_NAMES.get(section or '', _words(section or '—').capitalize() if section else '—')


def ist(epoch):
    moment = datetime.fromtimestamp(int(epoch), IST)
    return f"{moment.day} {moment:%b %Y}, {moment.hour % 12 or 12}:{moment:%M} {'am' if moment.hour < 12 else 'pm'} IST"


def mask_member(uid):
    uid = str(uid or '')
    return (uid[:6] + '…' + uid[-2:]) if len(uid) > 10 else uid or '—'


TYPE_OF = {'changes': ('change',), 'views': ('view',), 'checks': ('check',), 'exports': ('export',), 'signins': ('signin',),
           'all': ('change', 'view', 'check', 'export', 'signin')}
CHANGES_DEFAULT = ('change', 'export', 'signin')        # "Changes only": writes, exports, sign-ins, resets, refunds, grants
PAGE = 50
GROUP_SECONDS = 600


def _day_start(now):
    return now - (now + 19800) % 86400                  # midnight IST


def rows(conn, *, kind='changes', include_views=False, person='', member='', since=None, until=None, page=1, now=None):
    """Filtered, labelled, grouped audit rows (newest first) + summary chips."""
    now = int(now or time.time())
    if kind not in TYPES:
        raise ValueError('Unknown type.')
    wanted = set(CHANGES_DEFAULT if kind == 'changes' else TYPE_OF[kind])
    if include_views:
        wanted.add('view')
    sql = 'SELECT a.id,a.admin_id,i.email,a.action,a.section,a.created_at FROM "AdminAudit" a LEFT JOIN "AdminIdentity" i ON i.id=a.admin_id'
    where, args = [], []
    if person:
        where.append('LOWER(i.email)=?'); args.append(person.strip().lower())
    if since is not None:
        where.append('a.created_at>=?'); args.append(int(since))
    if until is not None:
        where.append('a.created_at<?'); args.append(int(until))
    if where:
        sql += ' WHERE ' + ' AND '.join(where)
    sql += ' ORDER BY a.created_at DESC, a.id DESC LIMIT 5000'
    raw = [dict(r) for r in conn.execute(_ph(conn, sql), tuple(args)).fetchall()]
    out = []
    for r in raw:
        sentence, rtype, _ = describe(r['action'], r['section'])
        if rtype not in wanted:
            continue
        if member and not _touches_member(conn, r, member):
            continue
        last = out[-1] if out else None
        if (rtype == 'view' and last and last['type'] == 'view' and last['admin_id'] == r['admin_id'] and last['action'] == r['action']
                and last['section_raw'] == r['section'] and last['_oldest'] - int(r['created_at']) <= GROUP_SECONDS):
            last['count'] += 1; last['_oldest'] = int(r['created_at'])
            last['text'] = last['_sentence'] + f" · {last['count']} times"
            continue
        out.append({'id': r['id'], 'admin_id': r['admin_id'], 'who': r['email'] or 'Unknown admin', 'action': r['action'], 'section_raw': r['section'],
                    'section': section_name(r['action'], r['section']), 'type': rtype, 'text': sentence, '_sentence': sentence, 'count': 1,
                    'at': int(r['created_at']), 'when': ist(r['created_at']), '_oldest': int(r['created_at'])})
    total = len(out)
    start = (max(1, page) - 1) * PAGE
    shown = [{k: v for k, v in r.items() if not k.startswith('_') and k not in ('admin_id', 'section_raw')} for r in out[start:start + PAGE]]
    return {'rows': shown, 'page': page, 'pages': max(1, -(-total // PAGE)), 'has_more': start + PAGE < total, 'total': total,
            'summary': summary(conn, now), 'type': kind, 'types': [{'key': k, 'label': TYPE_LABELS[k]} for k in TYPES],
            'include_views': include_views, 'retention': RETENTION}


RETENTION = ('Audit rows are kept with no time limit: no deletion job runs (docs/admin-dashboard-deployment.md). '
             'A retention period is still to be agreed. Search text, passwords, codes and member details are never stored in them.')


def summary(conn, now=None):
    now = int(now or time.time())
    today, week = _day_start(now), now - 7 * 86400
    data = [dict(r) for r in conn.execute(_ph(conn, 'SELECT action,section,created_at FROM "AdminAudit" WHERE created_at>=?'), (week,)).fetchall()]
    kinds = [(describe(r['action'], r['section'])[1], int(r['created_at'])) for r in data]
    return {'changes_today': sum(1 for k, at in kinds if k == 'change' and at >= today),
            'signins_today': sum(1 for (k, at), r in zip(kinds, data) if k == 'signin' and at >= today and r['action'] == 'login_succeeded'),
            'exports_week': sum(1 for k, at in kinds if k == 'export')}


def _ph(conn, sql):
    import db
    return sql.replace('?', db._placeholder(conn))


def _near(conn, sql, args):
    try:
        row = conn.execute(_ph(conn, sql), args).fetchone()
        return dict(row) if row else None
    except Exception:   # noqa: BLE001 - a missing table (older database) is "not recorded"
        return None


WINDOW = 15


def source(conn, row):
    """The record this action wrote, matched by admin and time (± WINDOW s). Never note bodies,
    problem messages or provider text: target (masked), reason preview, before -> after."""
    action, admin, at = row['action'], row['admin_id'], int(row['created_at'])
    lo, hi = at - WINDOW, at + WINDOW
    if action in ('member_lock', 'member_unlock'):
        r = _near(conn, 'SELECT user_id,reason FROM "MemberLockEvent" WHERE admin_id=? AND action=? AND created_at BETWEEN ? AND ? ORDER BY created_at DESC',
                  (admin, action.split('_', 1)[1], lo, hi))
        return r and {'target': mask_member(r['user_id']), 'reason': r['reason']}
    if action == 'member_avatar_release':
        r = _near(conn, 'SELECT user_id,reason FROM "AvatarLockRelease" WHERE admin_id=? AND created_at BETWEEN ? AND ? ORDER BY created_at DESC', (admin, lo, hi))
        return r and {'target': mask_member(r['user_id']), 'reason': r['reason'], 'before': 'waiting', 'after': 'released'}
    if action.startswith('verification_reset_'):
        r = _near(conn, 'SELECT user_id,reason,previous_state FROM "VerificationReset" WHERE actor=? AND created_at BETWEEN ? AND ? ORDER BY created_at DESC',
                  (admin, lo, hi))
        return r and {'target': mask_member(r['user_id']), 'reason': r['reason'], 'before': _words(r['previous_state']), 'after': 'reset'}
    if action == 'payment_refund':
        r = _near(conn, 'SELECT user_id,refund_reason FROM "BillingPurchase" WHERE refund_actor=? AND updated_at BETWEEN ? AND ? ORDER BY updated_at DESC',
                  (admin, lo, hi))
        return r and {'target': mask_member(r['user_id']), 'reason': r['refund_reason']}
    if action.startswith('problem_triage_'):
        r = _near(conn, 'SELECT user_id,triage FROM "ProblemReport" WHERE triaged_by=? AND triaged_at BETWEEN ? AND ? ORDER BY triaged_at DESC',
                  (admin, lo, hi))
        return r and {'target': mask_member(r['user_id']), 'after': _words(r['triage'] or 'open')}
    if action.startswith('member_note_'):
        r = _near(conn, 'SELECT user_id FROM "AdminNote" WHERE author_id=? AND (created_at BETWEEN ? AND ? OR deleted_at BETWEEN ? AND ?) ORDER BY created_at DESC',
                  (admin, lo, hi, lo, hi))
        return r and {'target': mask_member(r['user_id']), 'reason': None}
    if action == 'market_readiness':
        return {'target': 'City ' + str(row['section'] or '—')}
    return None


def _touches_member(conn, row, member):
    found = source(conn, row) or {}
    return found.get('target') == mask_member(member)


def detail(conn, audit_id):
    row = _near(conn, 'SELECT a.id,a.admin_id,i.email,a.action,a.section,a.created_at FROM "AdminAudit" a LEFT JOIN "AdminIdentity" i ON i.id=a.admin_id WHERE a.id=?',
                (audit_id,))
    if not row:
        return None
    sentence, rtype, known = describe(row['action'], row['section'])
    found = source(conn, row) or {}
    reason = found.get('reason')
    return {'id': row['id'], 'who': row['email'] or 'Unknown admin', 'when': ist(row['created_at']), 'at': int(row['created_at']),
            'text': sentence, 'type': rtype, 'section': section_name(row['action'], row['section']),
            'target': found.get('target') or '—', 'reason': (reason[:120] + ('…' if len(reason) > 120 else '')) if reason else '—',
            'before': found.get('before') or '—', 'after': found.get('after') or '—',
            'recorded': 'Who, when, what and where are recorded for every action. Target and reason come from the record the action wrote.'}


EXPORT_HEADERS = ['When (IST)', 'Admin', 'Action', 'Page', 'Type', 'Times']


def export_rows(conn, **filters):
    data = rows(conn, page=1, **filters)
    every = []
    pages = data['pages']
    for page in range(1, min(pages, 40) + 1):
        every.extend(rows(conn, page=page, **filters)['rows'] if page > 1 else data['rows'])
    return [[r['when'], r['who'], r['text'], r['section'], r['type'], r['count']] for r in every]
