"""quick-fixes bug 3 (owner, 2 Dec): every admin reason is optional, has no minimum, is at most 1,000
characters, and an empty reason stores a sensible default; the audit still records the action. Mock
Signzy only (the Re-check route runs against the synthetic production member)."""
import os
import unittest
from unittest.mock import patch

import admin_reason
import db
import test_admin_dashboard
from api_contract import ApiError
from test_bgv_repair import ENV, Base, Member


class CleanTests(unittest.TestCase):
    def test_empty_or_missing_gives_the_default_for_the_action(self):
        for value in (None, '', '   '):
            self.assertEqual(admin_reason.clean(value, 'refund'), 'Refund requested')
        self.assertEqual(admin_reason.clean(None, 'recheck'), 'Re-check: collect the existing result')
        self.assertEqual(admin_reason.clean('', 'satisfied'), 'Satisfied after review')

    def test_no_minimum_and_1000_characters_accepted(self):
        self.assertEqual(admin_reason.clean('ok', 'lock'), 'ok')
        self.assertEqual(admin_reason.clean('  x  ', 'lock'), 'x')
        self.assertEqual(len(admin_reason.clean('y' * 1000, 'lock')), 1000)

    def test_1001_characters_or_non_text_refused_with_a_clear_message(self):
        with self.assertRaises(ApiError) as ctx:
            admin_reason.clean('y' * 1001, 'lock')
        self.assertEqual(ctx.exception.message, 'Keep the reason to 1,000 characters or fewer.')
        with self.assertRaises(ApiError):
            admin_reason.clean(42, 'lock')

    def test_every_client_default_exists_on_the_server(self):
        script = open(os.path.join(os.path.dirname(__file__), 'admin_dashboard', 'static', 'dashboard.js'), encoding='utf-8').read()
        start = script.index('const REASON_DEFAULTS={'); body = script[start:script.index('};', start)]
        import re
        client = dict(re.findall(r"(\w+):'([^']*)'", body))
        for key, text in client.items():
            self.assertEqual(admin_reason.DEFAULTS.get(key), text, key)


class RouteTests(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.m = Member(self.conn); self.m.as_on_production()
        self.login()

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def test_recheck_with_no_reason_stores_the_default_and_is_audited(self):
        r = self.client.post('/api/verification/recheck', json={'user_id': self.m.uid, 'request_id': self.m.row('fir_result')['id']}, headers=self.headers())
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIn('bgv_result_recheck', [row['action'] for row in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()])

    def test_review_with_an_empty_or_1000_character_reason_works_and_1001_is_refused(self):
        body = {'user_id': self.m.uid, 'check': 'employment', 'decision': 'satisfied'}
        r = self.client.post('/api/verification/review', json={**body, 'reason': 'y' * 1001}, headers=self.headers())
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error'], 'Keep the reason to 1,000 characters or fewer.')
        self.assertFalse(self.conn.execute('SELECT 1 FROM "BgvReview"').fetchall())        # nothing saved
        r = self.client.post('/api/verification/review', json={**body, 'reason': ''}, headers=self.headers())
        self.assertEqual(r.status_code, 200, r.get_json())
        import bgv_app
        note = bgv_app.Protection().open(self.conn.execute('SELECT protected_note FROM "BgvReview"').fetchone()['protected_note'])
        self.assertEqual(note['reason'], 'Satisfied after review')                        # the default, stored sealed
        r = self.client.post('/api/verification/review', json={**body, 'decision': 'waived', 'reason': 'z' * 1000}, headers=self.headers())
        self.assertEqual(r.status_code, 200, r.get_json())


class LockRouteTests(unittest.TestCase):
    def setUp(self):
        self.f = test_admin_dashboard.AdminDashboardTests('test_rfc_totp')
        self.f.setUp(); self.addCleanup(self.f.tearDown)
        self.assertEqual(self.f.login().status_code, 200)

    def lock(self, body):
        return self.f.client.post('/api/members/lock', json=body, headers={'Origin': 'http://localhost', 'X-CSRF-Token': self.f.csrf()})

    def test_lock_without_a_reason_stores_the_default(self):
        self.assertEqual(self.lock({'user_id': 'u1'}).status_code, 200)
        row = db.fetch_one(self.f.conn, 'Account', user_id='u1')
        self.assertEqual(row['lock_reason'], 'Locked by the owner')
