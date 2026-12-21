"""admin-fixes Part B (owner approved 2 Dec): sign-up funnel (A), member timeline (B), internal notes (C),
problem-report triage (D), CSV export (E), health strip (F) and the header search's shared route (G).
Permissions (owner / support / marketing / signed out), audit rows, masking, CSV formula injection, notes
never in any member API, funnel counts with test accounts left out. No provider is ever called."""
import json
import os
import time
import uuid
from unittest.mock import patch

import db
import test_admin_dashboard
from admin_dashboard import features

_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})
NOW = int(time.time())


def member(conn, uid, stats=None, bgv='declared', created=None, reviewer=0, phone=None, email=None):
    db.insert_row(conn, 'User', {'id': uid, 'journey_state': 'onboarding', 'bgv_status': bgv, 'stats_json': json.dumps({'signup_version': 3, 'city': 'Bangalore', **(stats or {})})})
    db.insert_row(conn, 'Account', {'id': 'acc-' + uid, 'user_id': uid, 'phone': phone, 'email': email, 'auth_enabled': 1, 'verified_phone': 1,
                                    'reviewer': reviewer, 'created_at': str(created or NOW)})


def paid(conn, uid, pid=None, amount=199900):
    pid = pid or uuid.uuid4().hex
    db.insert_row(conn, 'BillingPurchase', {'id': pid, 'user_id': uid, 'product': 'verification', 'scope_id': uid, 'reference_id': uid, 'mode': 'test',
                                            'provider': 'payu', 'amount': amount, 'currency': 'INR', 'price_json': '{}', 'status': 'paid', 'payment_status': 'captured',
                                            'refund_status': 'none', 'provider_id': 'ds' + pid[:8], 'payment_id': '4' + str(int(pid[:10], 16))[:11], 'created_at': NOW - 50, 'updated_at': NOW - 40, 'expires_at': NOW + 900})
    return pid


class _Base(_Admin):
    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def post(self, path, body):
        return self.client.post(path, json=body, headers=self.headers())

    def actions(self):
        return [r['action'] for r in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()]


class FunnelTests(_Base):
    def setUp(self):
        super().setUp()
        full = {'vision_schema_version': 2, 'signup_stats_saved': True, 'chemistry_saved_at': NOW - 100}
        member(self.conn, 'su_vision', {'vision_schema_version': 2})
        member(self.conn, 'su_stats', {'vision_schema_version': 2, 'signup_stats_saved': True})
        member(self.conn, 'su_old', {'vision_schema_version': 2, 'signup_stats_saved': True}, created=features.CHEMISTRY_SINCE - 86400)   # chemistry unknown
        member(self.conn, 'su_paid', full); paid(self.conn, 'su_paid')
        member(self.conn, 'su_done', full, bgv='verified'); paid(self.conn, 'su_done')
        self.conn.execute('INSERT INTO "DigiLockerSession" (id,user_id,environment,state,consent_version,created_at,updated_at,expires_at,attempts) VALUES (?,?,?,?,?,?,?,?,?)',
                          ('dl1', 'su_done', 'preproduction', 'complete', 'v3', '2026-12-01', '2026-12-01', '2026-12-01', 1))
        self.conn.execute('''INSERT INTO "LivenessSession" (id,flow_id,state,digilocker_session_id,next_fetch_at,consent_version,consent_at,created_at,updated_at,capture_until,expires_at)
                             VALUES (?,?,?,?,?,?,?,?,?,?,?)''', ('su_done', 'flow-1', 'matched', 'dl1', '2026-12-01', 'v1', '2026-12-01', '2026-12-01', '2026-12-01', '2026-12-01', '2026-12-01'))
        member(self.conn, 'test_synthetic', full, bgv='verified')
        member(self.conn, 'su_reviewer', full, reviewer=1)
        member(self.conn, 'su_new_city', {'city': 'Mysore'}, created=NOW - 40 * 86400)
        self.conn.commit()
        self.login()

    def counts(self, **q):
        r = self.client.get('/api/funnel', query_string=q)
        self.assertEqual(r.status_code, 200, r.get_json())
        data = r.get_json()
        return {s['key']: s['count'] for s in data['steps']}, data

    def test_counts_drop_off_and_test_accounts_left_out(self):
        counts, data = self.counts()
        # u1, u2 (base fixture: vision + stats), 7 su_ members; test_synthetic and the reviewer are left out.
        self.assertEqual(counts['signed_up'], 8)
        self.assertEqual(counts['vision'], 7)
        self.assertEqual(counts['stats'], 6)
        self.assertEqual(counts['chemistry'], 2)
        self.assertEqual(data['chemistry_unknown'], 1)                               # su_old: before tracking, never guessed
        self.assertEqual((counts['paid'], counts['digilocker'], counts['verified']), (2, 1, 1))
        stats_step = next(s for s in data['steps'] if s['key'] == 'stats')
        self.assertEqual((stats_step['drop'], stats_step['drop_pct']), (1, 14.3))
        self.assertEqual(data['test_accounts_left_out'], 2)
        with_tests, _ = self.counts(tests='1')
        self.assertEqual(with_tests['signed_up'], 10)
        self.assertEqual(self.counts(city='Mysore')[0]['signed_up'], 1)
        self.assertEqual(self.counts(days='30')[0]['signed_up'], 7)                  # su_new_city joined 40 days ago
        self.assertEqual(self.client.get('/api/funnel?days=9').status_code, 400)
        self.assertIn('report_view', self.actions())

    def test_a_step_opens_the_members_stuck_there(self):
        r = self.client.get('/api/reports/users', query_string={'filter': 'stuck:chemistry'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual({row['user_id'] for row in r.get_json()['rows']}, {'u1', 'u2', 'su_stats', 'su_old'})
        self.assertEqual(self.client.get('/api/reports/users', query_string={'filter': 'stuck:nonsense'}).status_code, 400)
        self.assertEqual(self.client.get('/api/reports/users', query_string={'filter': 'stuck:signed_up'}).status_code, 400)

    def test_permissions(self):
        self.login(role='marketing')
        self.assertEqual(self.client.get('/api/funnel').status_code, 403)
        self.client.post('/api/logout', json={}, headers=self.headers())
        self.assertEqual(self.client.get('/api/funnel').status_code, 401)


class TimelineAndNotesTests(_Base):
    def setUp(self):
        super().setUp()
        member(self.conn, 'su_t', {'chemistry_saved_at': NOW - 500}, created=NOW - 1000, phone='+919812345678', email='private.person@example.com')
        self.pid = paid(self.conn, 'su_t')
        self.conn.execute('INSERT INTO "ProblemReport" (id,user_id,category,message,status,created_at) VALUES (?,?,?,?,?,?)', ('pr1', 'su_t', 'bug', 'PRIVATE MESSAGE TEXT', 'new', NOW - 30))
        self.conn.commit()

    def test_timeline_is_ordered_paged_and_private(self):
        self.login()
        r = self.client.get('/api/members/su_t/timeline')
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        labels = [e['label'] for e in data['events']]
        self.assertIn('Account created', labels)
        self.assertIn('Chemistry saved (sign-up step)', labels)
        self.assertTrue(any(l.startswith('Paid · Verification · Rs 1,999') for l in labels))
        self.assertIn('Problem report · bug', labels)
        times = [e['at'] for e in data['events']]
        self.assertEqual(times, sorted(times, reverse=True))                       # newest first
        paid_event = next(e for e in data['events'] if e['label'].startswith('Paid'))
        self.assertEqual(paid_event['receipt_id'], self.pid)
        text = r.get_data(as_text=True)
        for private in ('PRIVATE MESSAGE TEXT', '9812345678', 'private.person', 'pay_'):
            self.assertNotIn(private, text)
        self.assertIn('member_timeline_view', self.actions())
        self.assertEqual(self.client.get('/api/members/nobody/timeline').status_code, 404)
        self.assertEqual(self.client.get('/api/members/su_t/timeline?page=0').status_code, 400)
        page = features.timeline(self.conn, 'su_t', 1, per_page=2)
        self.assertEqual((len(page['events']), page['has_more']), (2, True))

    def test_notes_are_append_only_escaped_audited_and_soft_deleted_by_the_owner_only(self):
        self.login()
        body = '<script>alert(1)</script> Called the member; DigiLocker retry tomorrow.'
        r = self.post('/api/members/notes', {'user_id': 'su_t', 'body': body})
        self.assertEqual(r.status_code, 200, r.get_json())
        note = r.get_json()['notes'][0]
        self.assertEqual((note['body'], note['author_email']), (body, 'office@shuddhasangama.org'))   # stored as text; the page escapes it
        edited = self.post('/api/members/notes', {'user_id': 'su_t', 'body': 'Edited text', 'replaces': note['id']}).get_json()['notes']
        self.assertEqual([n['body'] for n in edited], ['Edited text'])
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM "AdminNote"').fetchone()[0], 2)    # the old version is kept
        self.assertEqual(self.post('/api/members/notes', {'user_id': 'su_t', 'body': 'x', 'replaces': note['id']}).status_code, 404)   # already replaced
        self.assertEqual(self.post('/api/members/notes', {'user_id': 'su_t', 'body': 'x' * 1001}).status_code, 400)
        self.assertEqual(self.post('/api/members/notes', {'user_id': 'su_t', 'body': '   '}).status_code, 400)
        self.assertEqual(self.post('/api/members/notes', {'user_id': 'nobody', 'body': 'hello'}).status_code, 404)
        # support may add but not delete
        self.login(role='support')
        self.assertEqual(self.post('/api/members/notes', {'user_id': 'su_t', 'body': 'Support note'}).status_code, 200)
        current = self.client.get('/api/members/su_t/notes').get_json()
        self.assertFalse(current['can_delete'])
        support_note = next(n['id'] for n in current['notes'] if n['body'] == 'Support note')
        self.assertEqual(self.post('/api/members/notes/delete', {'note_id': support_note}).status_code, 403)
        self.login(role='owner')
        gone = self.post('/api/members/notes/delete', {'note_id': support_note})
        self.assertEqual(gone.status_code, 200)
        self.assertEqual([n['body'] for n in gone.get_json()['notes']], ['Edited text'])
        self.assertIsNotNone(self.conn.execute('SELECT deleted_at FROM "AdminNote" WHERE body=?', ('Support note',)).fetchone()[0])   # kept for the audit
        for action in ('member_note_add', 'member_note_edit', 'member_note_delete', 'member_notes_view'):
            self.assertIn(action, self.actions())
        self.login(role='marketing')
        self.assertEqual(self.post('/api/members/notes', {'user_id': 'su_t', 'body': 'no'}).status_code, 403)
        self.assertEqual(self.client.get('/api/members/su_t/notes').status_code, 403)

class ProblemTriageTests(_Base):
    def setUp(self):
        super().setUp()
        for rid, status in (('r1', 'new'), ('r2', 'closed'), ('r3', 'seen')):
            self.conn.execute('INSERT INTO "ProblemReport" (id,user_id,category,message,status,created_at) VALUES (?,?,?,?,?,?)', (rid, 'u1', 'bug', 'text', status, NOW))
        self.conn.commit()
        self.login()

    def test_status_assignee_and_reply_note_with_filter_and_overview_count(self):
        rows = {r['id']: r['triage'] for r in self.client.get('/api/reports/problems').get_json()['rows']}
        self.assertEqual(rows, {'r1': 'open', 'r2': 'resolved', 'r3': 'open'})
        self.assertEqual(self.client.get('/api/reports/overview').get_json()['open_problems'], 2)
        r = self.post('/api/problems/triage', {'report_id': 'r1', 'triage': 'in_progress', 'assignee': 'OFFICE@shuddhasangama.org', 'reply_note': 'Looking into it'})
        self.assertEqual(r.status_code, 200, r.get_json())
        row = next(x for x in self.client.get('/api/reports/problems?status=in_progress').get_json()['rows'])
        self.assertEqual((row['id'], row['assignee'], row['reply_note'], row['triaged_by']), ('r1', 'office@shuddhasangama.org', 'Looking into it', 'office@shuddhasangama.org'))
        self.post('/api/problems/triage', {'report_id': 'r3', 'triage': 'resolved'})
        self.assertEqual(self.client.get('/api/reports/overview').get_json()['open_problems'], 1)   # open + in progress only
        self.assertEqual(self.post('/api/problems/triage', {'report_id': 'r1', 'triage': 'done'}).status_code, 400)
        self.assertEqual(self.post('/api/problems/triage', {'report_id': 'r1', 'triage': 'open', 'assignee': 'stranger@example.com'}).status_code, 400)
        self.assertEqual(self.post('/api/problems/triage', {'report_id': 'nope', 'triage': 'open'}).status_code, 404)
        self.assertEqual(self.client.get('/api/reports/problems?status=bogus').status_code, 400)
        self.assertIn('problem_triage_in_progress', self.actions())
        self.login(role='support')
        self.assertEqual(self.post('/api/problems/triage', {'report_id': 'r1', 'triage': 'open'}).status_code, 403)


class ExportTests(_Base):
    def setUp(self):
        super().setUp()
        member(self.conn, 'su_x', {'city': '=HYPERLINK("http://evil")'}, phone='+919812345621', email='asha@gmail.com')
        paid(self.conn, 'su_x', pid='e' * 32)
        self.conn.commit()

    def test_owner_exports_masked_safe_csv_limited_and_audited(self):
        self.login()
        r = self.client.get('/api/export/users')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['Content-Type'], 'text/csv; charset=utf-8')
        self.assertRegex(r.headers['Content-Disposition'], r'attachment; filename="dhashu-users-\d{4}-\d{2}-\d{2}\.csv"')
        raw = r.get_data()
        self.assertTrue(raw.startswith('﻿'.encode('utf-8')))                  # BOM for Excel
        text = raw.decode('utf-8')
        self.assertIn("'=HYPERLINK", text)                                        # formula neutralised
        self.assertNotIn(',=HYPERLINK', text)
        for private in ('9812345621', 'asha@gmail.com'):
            self.assertNotIn(private, text)
        self.assertIn('•••• 5621', text)
        pay = self.client.get('/api/export/payments?status=paid').get_data(as_text=True)
        self.assertIn('DS-' + 'E' * 10, pay)
        self.assertNotIn('pay_eeeeeeeeee', pay)                                   # masked payment id only
        self.assertIn('1999.00', pay)
        self.assertEqual(self.client.get('/api/export/payments?status=nonsense').status_code, 400)
        self.assertEqual(self.client.get('/api/export/secrets').status_code, 400)
        audit = [a for a in self.actions() if a.startswith('export_')]
        self.assertTrue(any(a.startswith('export_users rows=') for a in audit))
        self.assertIn('export_payments rows=1 filters=status:paid', audit)
        codes = [self.client.get('/api/export/users').status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 429, 429])                             # 5 per 10 minutes (2 used + 1 refused above)

    def test_cell_rule_and_masks(self):
        for bad in ('=1+1', '+SUM(A1)', '-2', '@cmd', '\tx', '\rx'):
            self.assertEqual(features.cell(bad), "'" + bad)
        self.assertEqual(features.cell('Bangalore'), 'Bangalore')
        self.assertEqual(features.mask_phone('+91 98765 43221'), '98••••21')
        self.assertEqual(features.mask_email('asha@gmail.com'), 'as•••@gmail.com')

    def test_export_is_owner_only(self):
        for role in ('support', 'marketing'):
            self.login(role=role)
            self.assertEqual(self.client.get('/api/export/users').status_code, 403)
        self.assertFalse([a for a in self.actions() if a.startswith('export_')])


class HealthAndSearchTests(_Base):
    def test_health_chips_have_words_and_call_no_provider(self):
        self.login()
        with patch('urllib.request.urlopen', side_effect=AssertionError('no provider call on page load')), \
                patch.dict(os.environ, {'RAILWAY_GIT_COMMIT_SHA': 'abcdef1234567', 'SENTRY_DSN': '', 'DHASHU_BILLING_MODE': 'test'}):
            chips = {c['key']: c for c in self.client.get('/api/reports/overview').get_json()['health']}
        self.assertEqual(chips['server']['tone'], 'green')
        self.assertEqual(chips['deploy']['text'], 'commit abcdef1')
        self.assertEqual(chips['webhook']['text'], 'None received yet')
        self.assertEqual(chips['billing']['text'], 'Test payments (no real money)')
        self.assertEqual(chips['signzy']['text'], 'No active pause')
        self.assertEqual(chips['sentry']['text'], 'DSN not set')
        for chip in chips.values():
            self.assertIn(chip['tone'], ('green', 'amber', 'red'))
            self.assertTrue(chip['text'])
        with patch.dict(os.environ, {'RAILWAY_GIT_COMMIT_SHA': '', 'RAILWAY_DEPLOYMENT_ID': ''}):
            self.assertNotIn('deploy', {c['key'] for c in self.client.get('/api/reports/overview').get_json()['health']})

    def test_header_search_route_is_rate_limited(self):
        self.login()
        codes = [self.post('/api/search/users', {'q': 'u1'}).status_code for _ in range(61)]
        self.assertEqual(codes[:60], [200] * 60)
        self.assertEqual(codes[60], 429)



import test_payments_flow  # noqa: E402
_Member = type('_Member', (test_payments_flow.PaymentsFlowTests,),
               {k: None for k in dir(test_payments_flow.PaymentsFlowTests) if k.startswith('test_')})


class NotesNeverInMemberApiTests(_Member):
    def test_every_member_get_route_answers_without_the_note(self):
        secret = 'SECRET-ADMIN-NOTE-123'
        features.add_note(self.conn, 'owner', secret, 'admin-1', 'office@shuddhasangama.org'); self.conn.commit()
        rules = sorted({r.rule for r in self.client.application.url_map.iter_rules()
                        if r.rule.startswith('/api/v1/') and 'GET' in r.methods and not r.arguments})
        self.assertGreater(len(rules), 20)
        with patch('urllib.request.urlopen', side_effect=AssertionError('no provider call')):
            for rule in rules:
                response = self.request(rule[len('/api/v1'):], uid='owner')
                self.assertNotIn(secret, response.get_data(as_text=True), rule)
        # and no member-side module reads the table at all
        for name in os.listdir('.'):
            if name.endswith('.py') and not name.startswith(('test_', 'conftest')) and name != 'db.py':
                self.assertNotIn('"AdminNote"', open(name, encoding='utf-8', errors='ignore').read(), name)


if __name__ == '__main__':
    import unittest
    unittest.main()
