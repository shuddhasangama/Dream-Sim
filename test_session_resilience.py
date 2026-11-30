"""feat-session (server half): a refresh whose response was lost on a bad network can be
retried with the same refresh token within DHASHU_REFRESH_GRACE_SECONDS (opt-in; default 0 = strict), as long as the
token it was rotated into has never been used. Anything else is still a copied token and
revokes every session (sec-session)."""
import os
from unittest import mock

import auth_sessions as sessions
import test_auth

_Fixture = type('_Fixture', (test_auth.AuthenticationTests,),
                {name: None for name in dir(test_auth.AuthenticationTests) if name.startswith('test_')})


class RefreshGraceTests(_Fixture):
    def setUp(self):
        super().setUp()
        grace = mock.patch.dict(os.environ, {'DHASHU_REFRESH_GRACE_SECONDS': '60'})   # opt-in setting
        grace.start()
        self.addCleanup(grace.stop)

    def test_default_is_strict(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('DHASHU_REFRESH_GRACE_SECONDS', None)
            self.assertEqual(sessions.refresh_grace_seconds(), 0)
            tokens = self.login_mobile()
            self.assertEqual(self.refresh(tokens['refresh_token']).status_code, 200)
            self.assertEqual(self.refresh(tokens['refresh_token']).status_code, 401)   # immediate replay = theft

    def refresh(self, token):
        return self.post('refresh', {'refresh_token': token})

    def test_lost_response_retry_within_grace_rotates_again(self):
        tokens = self.login_mobile()
        lost = self.refresh(tokens['refresh_token'])                 # server rotated; client never saw it
        self.assertEqual(lost.status_code, 200)
        retry = self.refresh(tokens['refresh_token'])                # the client retries with what it holds
        self.assertEqual(retry.status_code, 200, retry.json)
        fresh = retry.json['data']
        self.assertEqual(self.client.get('/api/v1/me', headers=self.bearer(fresh)).status_code, 200)
        # The lost successor is retired, so it can never be used later.
        self.assertEqual(self.refresh(lost.json['data']['refresh_token']).status_code, 401)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM SecurityEvent WHERE kind='refresh_token_reuse'").fetchone()[0], 1)

    def test_time_passing_between_steps(self):
        start = sessions.now()
        tokens = self.login_mobile()
        with mock.patch.object(sessions, 'now', return_value=start + 5):
            lost = self.refresh(tokens['refresh_token']).json['data']
        with mock.patch.object(sessions, 'now', return_value=start + 20):
            first_retry = self.refresh(tokens['refresh_token'])          # first retry, response lost again
            self.assertEqual(first_retry.status_code, 200)
        with mock.patch.object(sessions, 'now', return_value=start + 40):
            second_retry = self.refresh(tokens['refresh_token'])         # still inside the window: works
            self.assertEqual(second_retry.status_code, 200, second_retry.json)
        with mock.patch.object(sessions, 'now', return_value=start + 45):
            self.assertEqual(self.refresh(lost['refresh_token']).status_code, 401)                  # retired: copy
        self.assertEqual(self.client.get('/api/v1/me', headers=self.bearer(second_retry.json['data'])).status_code, 401)

    def test_retry_after_the_successor_was_used_is_theft(self):
        tokens = self.login_mobile()
        new = self.refresh(tokens['refresh_token']).json['data']
        self.assertEqual(self.refresh(new['refresh_token']).status_code, 200)     # successor used
        self.assertEqual(self.refresh(tokens['refresh_token']).status_code, 401)   # old one again: copied
        self.assertEqual(self.client.get('/api/v1/me', headers=self.bearer(new)).status_code, 401)

    def test_retry_after_the_grace_window_is_theft(self):
        tokens = self.login_mobile()
        self.refresh(tokens['refresh_token'])
        later = sessions.now() + sessions.refresh_grace_seconds() + 1
        with mock.patch.object(sessions, 'now', return_value=later):
            self.assertEqual(self.refresh(tokens['refresh_token']).status_code, 401)
        self.assertTrue(self.conn.execute("SELECT 1 FROM SecurityEvent WHERE kind='refresh_token_reuse'").fetchone())

    def test_grace_setting(self):
        for raw, expected in (('60', 60), ('0', 0), ('9999', 300), ('-5', 0), ('soon', 0), ('', 0)):
            with mock.patch.dict(os.environ, {'DHASHU_REFRESH_GRACE_SECONDS': raw}):
                self.assertEqual(sessions.refresh_grace_seconds(), expected, raw)
        tokens = self.login_mobile()
        with mock.patch.dict(os.environ, {'DHASHU_REFRESH_GRACE_SECONDS': '0'}), \
                mock.patch.object(sessions, 'now', return_value=sessions.now() + 1):
            self.refresh(tokens['refresh_token'])
        with mock.patch.dict(os.environ, {'DHASHU_REFRESH_GRACE_SECONDS': '0'}), \
                mock.patch.object(sessions, 'now', return_value=sessions.now() + 2):
            self.assertEqual(self.refresh(tokens['refresh_token']).status_code, 401)   # strict when 0

    def test_locked_or_revoked_sessions_are_still_refused(self):
        tokens = self.login_mobile()
        self.conn.execute('UPDATE Account SET locked_at = 1 WHERE user_id = ?', ('owner',)); self.conn.commit()
        r = self.refresh(tokens['refresh_token'])
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json['error']['code'], 'authentication_required')
