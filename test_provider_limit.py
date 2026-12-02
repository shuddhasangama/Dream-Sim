"""provider-limit (owner, 2 Dec): Admin > Provider status allows DHASHU_PROVIDER_CHECK_LIMIT checks per
10 minutes per admin account (default 20, 1-60; a bad value falls back to 20 with a log line, never
unlimited). The 21st is refused with the real time left; the window resets after 10 minutes; each check
is audited; the paid avatar test keeps its own limit of 5. Every provider is replaced by a fake here."""
import logging
import os
from unittest.mock import patch

import auth_sessions
import provider_status
import test_admin_dashboard
from admin_dashboard import app as admin_app

_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})
FAKE = {'status': 'ok', 'items': [{'label': 'Fake', 'ok': True, 'detail': 'Synthetic', 'fix': ''}], 'latency_ms': 1}


class ProviderLimitTests(_Admin):
    def setUp(self):
        super().setUp()
        p = patch.object(provider_status, 'run', return_value=dict(FAKE)); p.start(); self.addCleanup(p.stop)
        a = patch.object(provider_status, 'avatar_test', return_value={'result': 'ok', 'detail': 'Synthetic'}); a.start(); self.addCleanup(a.stop)
        self.login()

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def check(self):
        return self.client.post('/api/providers/check', json={'provider': 'signzy'}, headers=self.headers())

    def test_twenty_pass_the_next_is_refused_with_the_time_left_and_the_window_resets(self):
        start = auth_sessions.now()
        with patch.object(auth_sessions, 'now', return_value=start):
            self.assertEqual([self.check().status_code for _ in range(20)], [200] * 20)
        with patch.object(auth_sessions, 'now', return_value=start + 240):          # 4 minutes later: 6 left
            refused = self.check()
        self.assertEqual(refused.status_code, 429)
        self.assertEqual(refused.get_json()['error'], 'Limit reached: 20 checks per 10 minutes. Try again in 6 minutes.')
        self.assertEqual(refused.get_json()['retry_after_minutes'], 6)
        with patch.object(auth_sessions, 'now', return_value=start + 601):          # a new window
            self.assertEqual(self.check().status_code, 200)
        audited = [r[0] for r in self.conn.execute('SELECT action FROM "AdminAudit" WHERE section=?', ('providers',)).fetchall()]
        self.assertEqual(sum(a.startswith('provider_check_signzy_') for a in audited), 21)   # one row per check that ran

    def test_the_limit_is_per_admin_account(self):
        for _ in range(20):
            self.check()
        self.assertEqual(self.check().status_code, 429)
        other = 'admin-provider-check:' + auth_sessions.digest('someone-else')
        self.assertTrue(auth_sessions.throttle(self.conn, [other], admin_app.provider_check_limit(), 600))

    def test_setting_bounds_and_safe_fallback(self):
        for raw, want in (('', 20), ('1', 1), ('60', 60), ('35', 35)):
            with patch.dict(os.environ, {'DHASHU_PROVIDER_CHECK_LIMIT': raw}):
                self.assertEqual(admin_app.provider_check_limit(), want, raw)
        for raw in ('0', '61', '-5', 'unlimited', '2.5', '999999'):
            with patch.dict(os.environ, {'DHASHU_PROVIDER_CHECK_LIMIT': raw}), self.assertLogs('dhashu.admin', logging.WARNING) as log:
                self.assertEqual(admin_app.provider_check_limit(), 20, raw)
            self.assertIn('DHASHU_PROVIDER_CHECK_LIMIT', log.output[0])
        with patch.dict(os.environ, {'DHASHU_PROVIDER_CHECK_LIMIT': '3'}):
            self.assertEqual([self.check().status_code for _ in range(4)], [200, 200, 200, 429])

    def test_page_shows_the_real_numbers(self):
        data = self.client.get('/api/reports/providers').get_json()
        self.assertEqual((data['check_limit'], data['check_window_minutes'], data['avatar_test_limit']), (20, 10, 5))
        with patch.dict(os.environ, {'DHASHU_PROVIDER_CHECK_LIMIT': '12'}):
            self.assertEqual(self.client.get('/api/reports/providers').get_json()['check_limit'], 12)
        script = open('admin_dashboard/static/dashboard.js', encoding='utf-8').read()
        self.assertNotIn('Up to 5 checks', script)
        self.assertIn('Up to ${data.check_limit||20} checks per ${data.check_window_minutes||10} minutes', script)

    def test_the_paid_avatar_test_keeps_its_own_limit_of_five(self):
        codes = [self.client.post('/api/providers/test-avatar', json={}, headers=self.headers()).status_code for _ in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])
        self.assertIn('test images (they cost money)', self.client.post('/api/providers/test-avatar', json={}, headers=self.headers()).get_json()['error'])
        self.assertEqual(self.check().status_code, 200)                             # other checks still have budget


if __name__ == '__main__':
    import unittest
    unittest.main()
