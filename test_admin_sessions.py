"""full-journey (admin fix 5): old sessions. The same install signing in again replaces its older
sessions; a member keeps at most 5 live app sessions (reinstalls retire the oldest); the owner can
revoke one session or all of a member's, with a reason, audited; support cannot; filters work."""
import os
import unittest
from unittest.mock import patch

import auth_sessions
import test_admin_dashboard


class SessionCapTests(test_admin_dashboard.AdminDashboardTests):
    def live(self, uid='u1'):
        return self.conn.execute('SELECT COUNT(*) FROM "AuthSession" WHERE user_id=? AND revoked_at IS NULL', (uid,)).fetchone()[0]

    def test_same_install_replaces_its_old_session_and_at_most_five_stay_live(self):
        with patch.object(auth_sessions, 'request_device_hash', return_value='dev-a'):
            auth_sessions.issue(self.conn, 'u1'); auth_sessions.issue(self.conn, 'u1')
        self.assertEqual(self.live(), 1)                                   # the same phone: one live session
        for i in range(7):                                                 # seven reinstalls (new install ids)
            with patch.object(auth_sessions, 'request_device_hash', return_value=f'dev-{i}'):
                auth_sessions.issue(self.conn, 'u1')
        self.assertEqual(self.live(), auth_sessions.MAX_APP_SESSIONS)

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def test_owner_revokes_with_a_reason_audited_and_support_cannot(self):
        for i in range(3):
            with patch.object(auth_sessions, 'request_device_hash', return_value=f'dev-{i}'):
                auth_sessions.issue(self.conn, 'u1')
        self.login(role='support')
        page = self.client.get('/api/reports/sessions?member=u1').get_json()
        self.assertTrue(page['rows'])
        self.assertNotIn('_session_id', page['rows'][0])                  # the full id is owner-only
        self.assertEqual(self.client.post('/api/sessions/revoke-member', json={'user_id': 'u1', 'reason': 'lost phone'}, headers=self.headers()).status_code, 403)
        self.conn.execute('UPDATE "AdminIdentity" SET role=?', ('owner',)); self.conn.commit()
        rows = self.client.get('/api/reports/sessions?member=u1&status=Access%20valid').get_json()['rows']
        self.assertEqual(len(rows), 3)
        # quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): a reason is optional with no minimum; only more than 1,000 characters is refused.
        self.assertEqual(self.client.post('/api/sessions/revoke', json={'session_id': rows[0]['_session_id'], 'reason': 'x' * 1001}, headers=self.headers()).status_code, 400)
        r = self.client.post('/api/sessions/revoke', json={'session_id': rows[0]['_session_id'], 'reason': 'old reinstall'}, headers=self.headers())
        self.assertEqual(r.get_json(), {'revoked': True})
        r = self.client.post('/api/sessions/revoke-member', json={'user_id': 'u1', 'reason': 'member asked'}, headers=self.headers())
        self.assertEqual(r.get_json(), {'revoked': 2})
        self.assertEqual(self.live(), 0)
        actions = {a for (a,) in self.conn.execute('SELECT action FROM "AdminAudit" WHERE section=?', ('sessions',)).fetchall()}
        self.assertTrue({'session_revoke', 'session_revoke_all'} <= actions)
        self.assertEqual(self.client.get('/api/reports/sessions?status=Nonsense').status_code, 400)


for name in [n for n in dir(test_admin_dashboard.AdminDashboardTests) if n.startswith('test_')]:
    setattr(SessionCapTests, name, None)


if __name__ == '__main__':
    unittest.main()
