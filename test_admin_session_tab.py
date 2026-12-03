"""dec3 (admin): the admin session is tab-scoped and ends on the server.

- Sign-in cookies are browser-session cookies (no Max-Age / Expires): closing the browser ends them.
- The server ends a session after 30 minutes without a request (idle) and 8 hours after sign-in (absolute).
- A request with an ended session is answered 401 code "session_expired" (the page shows "Session ended,
  please sign in again") and clears the cookies; no cookie at all stays 401 "authentication_required".
- The page signs out a tab that did not sign in itself (sessionStorage marker), never on beforeunload/pagehide.
"""
import base64
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

import db
from admin_dashboard import security
from admin_dashboard.app import create_app
from admin_dashboard.manage import initialize

ORIGIN = {'Origin': 'http://localhost'}


class AdminSessionTabTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.path = str(Path(self.temp.name) / 'dashboard.db')
        self.env = patch.dict(os.environ, {'DATABASE_URL': '', 'ADMIN_ALLOW_HTTP': '1', 'ADMIN_PUBLIC_ORIGIN': 'http://localhost', 'ADMIN_LOCAL_DB_PATH': self.path,
                                           'ADMIN_TOTP_ENCRYPTION_KEY': Fernet.generate_key().decode(), 'DHASHU_TESTER_NO_OTP': 'false'})
        self.env.start(); self.conn = db.get_connection(self.path); db.init_db(self.conn); initialize(self.conn)
        self.now = int(time.time()) // 30 * 30; self.secret = base64.b32encode(b'12345678901234567890').decode(); self.password = 'Private-dashboard-password-2026'
        with patch('time.time', return_value=self.now - 60):
            security.create_identity(self.conn, 'office@shuddhasangama.org', self.password, self.secret, security.code(self.secret, (self.now - 60) // 30))
        self.app = create_app(); self.app.config['TESTING'] = True; self.client = self.app.test_client()

    def tearDown(self):
        self.conn.close(); self.env.stop(); self.temp.cleanup()

    def login(self):
        with patch('time.time', return_value=self.now):
            return self.client.post('/api/login', json={'email': 'office@shuddhasangama.org', 'password': self.password, 'code': security.code(self.secret, self.now // 30)}, headers=ORIGIN)

    def test_sign_in_cookies_are_session_cookies(self):
        r = self.login()
        self.assertEqual(r.status_code, 200)
        cookies = r.headers.getlist('Set-Cookie')
        self.assertEqual(len(cookies), 2, cookies)
        for value in cookies:
            lower = value.lower()
            self.assertNotIn('max-age', lower, value)                      # ends with the browser
            self.assertNotIn('expires', lower, value)
            self.assertIn('samesite=strict', lower, value)
        self.assertIn('HttpOnly', cookies[0])                                # the session token is never readable by script
        self.assertEqual(self.client.get('/api/session').status_code, 200)

    def test_idle_timeout_is_thirty_minutes_and_enforced_with_a_clear_code(self):
        self.assertEqual((security.IDLE_SECONDS, security.ABSOLUTE_SECONDS), (1800, 8 * 3600))
        self.login()
        session = self.client.get('/api/session').get_json()
        self.assertEqual(session['idle_seconds'], 1800)
        # 29 minutes idle: still signed in, and the request counts as activity.
        self.conn.execute('UPDATE "AdminSession" SET last_seen_at=?', (int(time.time()) - 1740,)); self.conn.commit()
        self.assertEqual(self.client.get('/api/session').status_code, 200)
        seen = self.conn.execute('SELECT last_seen_at FROM "AdminSession"').fetchone()[0]
        self.assertGreaterEqual(seen, int(time.time()) - 5)
        # Just over 30 minutes idle: ended.
        self.conn.execute('UPDATE "AdminSession" SET last_seen_at=?', (int(time.time()) - 1801,)); self.conn.commit()
        r = self.client.get('/api/reports/overview')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json(), {'error': 'Session ended, please sign in again.', 'code': 'session_expired'})
        cleared = r.headers.getlist('Set-Cookie')
        self.assertEqual(len(cleared), 2, cleared)                           # both cookies are cleared in the same answer
        for value in cleared:
            self.assertRegex(value, r'=;|=""')
        # The cookie is gone now: the next request is simply not signed in.
        r = self.client.get('/api/session')
        self.assertEqual((r.status_code, r.get_json()['code']), (401, 'authentication_required'))

    def test_absolute_limit_ends_an_active_session(self):
        self.login()
        self.conn.execute('UPDATE "AdminSession" SET last_seen_at=?, expires_at=?', (int(time.time()), int(time.time()) - 1)); self.conn.commit()
        r = self.client.get('/api/session')
        self.assertEqual((r.status_code, r.get_json()['code']), (401, 'session_expired'))
        expires = self.conn.execute('SELECT created_at, expires_at FROM "AdminSession"').fetchone()
        self.assertTrue(expires[1] < int(time.time()))

    def test_new_session_lasts_eight_hours_at_most(self):
        self.login()
        created, expires = self.conn.execute('SELECT created_at, expires_at FROM "AdminSession"').fetchone()
        self.assertEqual(expires - created, 8 * 3600)

    def test_signed_out_or_revoked_session_says_ended_and_unknown_token_does_not(self):
        self.login()
        csrf = self.client.get('/api/session').get_json()['csrf']
        token = self.client.get_cookie('dhashu_admin_local').value
        self.assertEqual(self.client.post('/api/logout', json={}, headers={**ORIGIN, 'X-CSRF-Token': csrf}).status_code, 200)
        self.assertEqual(self.client.get('/api/session').get_json()['code'], 'authentication_required')   # cookies cleared on logout
        self.client.set_cookie('dhashu_admin_local', token)                     # an old tab still holding the cookie
        self.assertEqual(self.client.get('/api/session').get_json()['code'], 'session_expired')
        self.client.set_cookie('dhashu_admin_local', 'x' * 43)                  # never issued here
        r = self.client.get('/api/session')
        self.assertEqual((r.status_code, r.get_json()['code']), (401, 'authentication_required'))

    def test_logout_still_needs_csrf_and_origin(self):
        self.login()
        csrf = self.client.get('/api/session').get_json()['csrf']
        self.assertEqual(self.client.post('/api/logout', json={}, headers=ORIGIN).status_code, 403)
        self.assertEqual(self.client.post('/api/logout', json={}, headers={'Origin': 'http://evil.example', 'X-CSRF-Token': csrf}).status_code, 403)
        self.assertEqual(self.client.post('/api/logout', json={}, headers={**ORIGIN, 'X-CSRF-Token': csrf}).status_code, 200)

    def test_page_scopes_the_session_to_the_tab_without_unload_logout(self):
        script = Path(__file__).with_name('admin_dashboard').joinpath('static', 'dashboard.js').read_text(encoding='utf-8')
        for needle in ('sessionStorage', "'session_expired'", 'Session ended, please sign in again'):
            self.assertTrue(needle in script, needle)
        for banned in ('beforeunload', 'pagehide', 'unload'):
            self.assertFalse(banned in script, banned)
        self.assertFalse('localStorage.setItem(TAB_KEY' in script)            # the marker is per tab, never shared

if __name__ == '__main__':
    unittest.main()
