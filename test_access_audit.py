"""Access audit page (owner, 2 Dec 12:17): plain sentences for every action the admin records, "Changes
only" by default, repeated page views grouped, filters, a row's detail (masked member, reason preview),
CSV export (owner, formula-safe, audited). A label test scans every security.audit(...) call in the admin
code: a new action without a plain sentence fails here."""
import ast
import csv
import io
import json
import os
import pathlib
import time
import unittest
import uuid

import test_admin_dashboard
from admin_dashboard import audit_view

ROOT = pathlib.Path(__file__).resolve().parent
# Concrete examples of every dynamic action shape the code builds (prefix + value).
SAMPLES = ['transaction_refresh_signzy', 'transaction_refresh_payu',
           'report_view', 'report_search', 'provider_check_msg91_restricted', 'provider_check_payu_waiting_client', 'provider_check_openai_text_ok',
           'provider_check_openai_images_not_configured', 'provider_test_push_sent', 'provider_sentry_test_sent', 'provider_sentry_test_not_sent',
           'provider_avatar_test_ok', 'guru_ai_test_ok', 'guru_ai_test_failed', 'verification_reset_digilocker', 'verification_reset_liveness',
           'bgv_review_satisfied', 'bgv_review_not_satisfied', 'bgv_review_waived', 'bgv_review_invalid', 'bgv_review_waived_refused',
           'bgv_result_recheck', 'bgv_result_recheck_refused', 'waitlist_invite_created', 'waitlist_invite_existing', 'problem_triage_resolved',
           'problem_triage_in_progress', 'export_users rows=3 filters=none', 'export_guru_members rows=4 filters=none', 'export_audit rows=1 filters=type:changes', 'member_lock', 'member_unlock',
           'session_revoke', 'session_revoke_noop', 'payment_refund', 'payment_refund_refused', 'payment_check', 'payment_check_refused',
           'restaurant_rules', 'restaurant_slot', 'restaurant_confirm']


def audit_actions():
    """(literals, prefixes) of the action argument of every audit(...) call in admin_dashboard/*.py."""
    literals, prefixes = set(), set()
    for path in (ROOT / 'admin_dashboard').glob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else node.func.id if isinstance(node.func, ast.Name) else ''
            if name != 'audit' or len(node.args) < 3:
                continue
            arg = node.args[2]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                literals.add(arg.value)
            elif isinstance(arg, ast.JoinedStr):
                prefix = ''.join(v.value for v in arg.values[:next((i for i, v in enumerate(arg.values) if not isinstance(v, ast.Constant)), len(arg.values))])
                prefixes.add(prefix)
            elif isinstance(arg, ast.BinOp) and isinstance(arg.left, ast.Constant):
                prefixes.add(arg.left.value)
            elif isinstance(arg, ast.IfExp):
                for side in (arg.body, arg.orelse):
                    if isinstance(side, ast.Constant):
                        literals.add(side.value)
            # a bare name (bgv_action's `kind`) is resolved by the literals passed to it, collected above
    # bgv_action('<kind>', ...) passes the action as its first argument
    for path in (ROOT / 'admin_dashboard').glob('*.py'):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'bgv_action' and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant):
                    literals.update({first.value, first.value + '_refused'})
                elif isinstance(first, ast.BinOp) and isinstance(first.left, ast.Constant):
                    prefixes.add(first.left.value)
    return literals, prefixes


class EveryActionHasASentence(unittest.TestCase):
    def test_every_audited_action_has_a_plain_sentence(self):
        literals, prefixes = audit_actions()
        self.assertTrue(literals and prefixes)                   # the scan found the calls
        for action in sorted(literals):
            sentence, kind, known = audit_view.describe(action, 'providers')
            self.assertTrue(known, f'No plain label for audit action {action!r}: add it to admin_dashboard/audit_view.py')
            self.assertNotIn('_', sentence, action)
        for prefix in sorted(prefixes):
            covered = [s for s in SAMPLES if s.startswith(prefix) and audit_view.describe(s, 'x')[2]]
            self.assertTrue(covered, f'No labelled example for audit actions starting {prefix!r}: add a label and a SAMPLES entry')
        for sample in SAMPLES:
            sentence, kind, known = audit_view.describe(sample, 'providers')
            self.assertTrue(known, sample)
            self.assertNotRegex(sentence, r'\b[a-z]+_[a-z_]+\b', sample)      # no raw codes left in the sentence

    def test_section_names_are_the_menu_names(self):
        for key, name in (('providers', 'Provider status'), ('markets', 'City readiness'), ('waitlist', 'Waitlist invites'), ('audit', 'Access audit'),
                          ('checks', 'Verification & errors'), ('signzy', 'Signzy pauses')):
            self.assertEqual(audit_view.section_name('report_view', key), name)
            self.assertEqual(audit_view.describe('report_view', key)[0], 'Opened ' + name)
        self.assertEqual(audit_view.describe('provider_check_sentry_ok')[0], 'Checked Sentry: OK')
        self.assertEqual(audit_view.describe('provider_check_msg91_restricted')[0], 'Checked MSG91: Restricted, expected')
        self.assertEqual(audit_view.describe('export_users rows=12 filters=none')[0:2], ('Exported users as CSV (12 rows)', 'export'))
        self.assertEqual(audit_view.describe('login_succeeded')[1], 'signin')


class AuditPageTests(test_admin_dashboard.AdminDashboardTests):
    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def seed(self, action, section=None, at=None, admin=None):
        aid = uuid.uuid4().hex
        self.conn.execute('INSERT INTO "AdminAudit" (id,admin_id,action,section,created_at) VALUES (?,?,?,?,?)', (aid, admin or self.admin, action, section, int(at or time.time())))
        self.conn.commit()
        return aid

    def setUp(self):
        super().setUp()
        self.login()
        self.admin = self.conn.execute('SELECT id FROM "AdminIdentity"').fetchone()['id']
        self.conn.execute('DELETE FROM "AdminAudit"'); self.conn.commit()
        now = int(time.time())
        for k in range(3):
            self.seed('report_view', 'providers', now - 300 + k * 60)                 # three views within 10 minutes
        self.seed('report_view', 'payments', now - 400)
        self.seed('login_succeeded', None, now - 30)
        self.seed('provider_check_msg91_restricted', 'providers', now - 150)
        self.lock = self.seed('member_lock', 'users', now - 100)
        self.conn.execute('INSERT INTO "MemberLockEvent" (id,user_id,action,reason,admin_id,created_at) VALUES (?,?,?,?,?,?)',
                          (uuid.uuid4().hex, 'su_907ff5744d19', 'lock', 'Reported for harassment by two members; locked pending review.', self.admin, now - 100))
        self.seed('export_users rows=3 filters=none', 'exports', now - 50)
        self.conn.commit()

    def list(self, **q):
        r = self.client.get('/api/audit', query_string=q)
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def test_default_is_changes_only_with_sign_ins_and_exports(self):
        data = self.list()
        texts = [r['text'] for r in data['rows']]
        self.assertIn('Locked a member', texts)
        self.assertIn('Exported users as CSV (3 rows)', texts)
        self.assertIn('Signed in', texts)                                          # login() wrote login_succeeded
        self.assertFalse([t for t in texts if t.startswith('Opened') or t.startswith('Checked')])
        self.assertEqual(data['type'], 'changes')
        self.assertTrue(data['retention'].startswith('Audit rows are kept'))

    def test_views_grouped_and_type_filters(self):
        data = self.list(views='1')
        opened = [r for r in data['rows'] if r['type'] == 'view']
        self.assertIn('Opened Provider status · 3 times', [r['text'] for r in opened])
        self.assertIn('Opened Payments', [r['text'] for r in opened])
        checks = self.list(type='checks')['rows']
        self.assertEqual([r['text'] for r in checks], ['Checked MSG91: Restricted, expected'])
        self.assertEqual({r['type'] for r in self.list(type='exports')['rows']}, {'export'})
        self.assertEqual(self.client.get('/api/audit?type=weird').status_code, 400)

    def test_person_member_and_date_filters(self):
        self.assertEqual(self.list(person='nobody@example.test')['rows'], [])
        self.assertTrue(self.list(person='office@shuddhasangama.org')['rows'])
        member = self.list(member='su_907ff5744d19')['rows']
        self.assertEqual([r['text'] for r in member], ['Locked a member'])
        self.assertEqual(self.client.get('/api/audit?member=bad id!').status_code, 400)
        self.assertEqual(self.list(**{'from': '2000-01-01', 'to': '2000-01-02'})['rows'], [])

    def test_detail_shows_masked_member_and_reason_preview_only(self):
        r = self.client.get('/api/audit/' + self.lock)
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual((d['text'], d['target'], d['who']), ('Locked a member', 'su_907…19', 'office@shuddhasangama.org'))
        self.assertTrue(d['reason'].startswith('Reported for harassment'))
        self.assertRegex(d['when'], r' IST$')
        self.assertNotIn('su_907ff5744d19', json.dumps(d))
        self.assertEqual(self.client.get('/api/audit/' + 'f' * 32).status_code, 404)
        self.assertEqual(self.client.get('/api/audit/not-an-id').status_code, 404)

    def test_summary_chips_and_pages(self):
        data = self.list()
        self.assertGreaterEqual(data['summary']['signins_today'], 1)
        self.assertGreaterEqual(data['summary']['exports_week'], 1)
        self.assertEqual(data['pages'], 1)                                         # one page: the page hides the pager
        now = int(time.time())
        for k in range(60):
            self.seed('payment_refund_refused', 'payments', now - 1000 - k)
        more = self.list()
        self.assertEqual((more['pages'], more['has_more']), (2, True))

    def test_export_is_owner_only_formula_safe_and_audited(self):
        self.conn.execute('UPDATE "AdminIdentity" SET email=? WHERE id=?', ('=HYPERLINK("x")@example.test', self.admin)); self.conn.commit()
        r = self.client.get('/api/audit-export?type=all&views=1')
        self.assertEqual(r.status_code, 200)
        rows = list(csv.reader(io.StringIO(r.get_data(as_text=True).lstrip('﻿'))))
        self.assertEqual(rows[0], audit_view.EXPORT_HEADERS)
        self.assertTrue(all(not row[1].startswith('=') for row in rows[1:]))
        self.assertTrue(any(row[1].startswith("'=") for row in rows[1:]))
        self.assertNotIn('su_907ff5744d19', r.get_data(as_text=True))
        actions = [a[0] for a in self.conn.execute('SELECT action FROM "AdminAudit" WHERE section=?', ('exports',)).fetchall()]
        self.assertTrue(any(a.startswith('export_audit rows=') for a in actions))
        self.conn.execute('UPDATE "AdminIdentity" SET role=?', ('support',)); self.conn.commit()
        self.assertEqual(self.client.get('/api/audit-export').status_code, 403)
        self.assertEqual(self.client.get('/api/audit').status_code, 403)          # the audit page is owner-only

    def test_list_and_detail_work_with_postgres_style_dict_rows(self):
        """Production rows are psycopg dict_row (keyed by column name only); SQLite's Row also allows r[0].
        Serve the requests from a connection whose rows are plain dicts, so positional access fails here
        as it does on PostgreSQL (KeyError: 0 -> "Report unavailable")."""
        import db
        from unittest.mock import patch
        real = db.get_connection

        def dict_rows(*args, **kwargs):
            conn = real(*args, **kwargs)
            conn.row_factory = lambda cursor, row: {column[0]: value for column, value in zip(cursor.description, row)}
            return conn

        with patch.object(db, 'get_connection', dict_rows):
            r = self.client.get('/api/audit', query_string={'views': '1'})
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            data = r.get_json()
            self.assertEqual(data['people'], ['office@shuddhasangama.org'])
            self.assertIn('Locked a member', [row['text'] for row in data['rows']])
            self.assertEqual(self.client.get('/api/audit/' + self.lock).status_code, 200)
            self.assertEqual(self.client.get('/api/audit-export?type=all&views=1').status_code, 200)


for _name in [n for n in dir(test_admin_dashboard.AdminDashboardTests) if n.startswith('test_')]:
    setattr(AuditPageTests, _name, None)


if __name__ == '__main__':
    unittest.main()
