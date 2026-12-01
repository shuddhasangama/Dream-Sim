"""adithya-merge: attacker-style self-review (OWASP API Top 10 + mobile Top 10) of the merged surface.

Existing suites already prove, route by route: every member API answers 401 without sign-in, other
members' objects are never served or changed (IDOR), admin roles, response trimming, webhook replay
and signature checks, upload type checks, unknown fields refused by the request schemas. This file
adds the attacks the merge touched or that had no direct test:
- phone-number enumeration through the OTP request and the password sign-in;
- hostile paging values on the new paged lists (injection, overflow, Unicode digits, repeats);
- mass assignment on the Stats write (a member cannot set their own verification or stage);
- brute force: the one password lock also holds against many networks.
Providers are mocked (test_auth fixture); nothing is sent."""
import os
from unittest import mock

import auth_sessions as sessions
import db
import test_auth   # module import: a class imported by name would be collected and re-run here

# The sign-in fixture only (the parent's own tests run in test_auth.py).
_Fixture = type('_Fixture', (test_auth.AuthenticationTests,), {k: None for k in dir(test_auth.AuthenticationTests) if k.startswith('test_')})


class AttackerReviewTests(_Fixture):
    def strip(self, response):
        body = dict(response.json or {})
        error = dict(body.get('error') or {})
        error.pop('reference', None)            # a per-request support reference, never identifying
        body['error'] = error or None
        return response.status_code, body

    def test_otp_request_does_not_reveal_whether_a_number_has_an_account(self):
        known = self.post('request', {'channel': 'phone', 'destination': '+919876543210'})
        unknown = self.post('request', {'channel': 'phone', 'destination': '+919876500077'},
                            environ_base={'REMOTE_ADDR': '127.0.0.9'})
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(set((known.json.get('data') or {}).keys()), set((unknown.json.get('data') or {}).keys()))
        self.assertEqual((known.json.get('data') or {}).get('message'), (unknown.json.get('data') or {}).get('message'))

    def test_password_sign_in_answers_the_same_for_unknown_and_known_numbers(self):
        known = self.post('password/login', {'identifier': '+919876543210', 'password': 'Wrong-password-1'})
        unknown = self.post('password/login', {'identifier': '+919876500078', 'password': 'Wrong-password-1'},
                            environ_base={'REMOTE_ADDR': '127.0.0.10'})
        self.assertEqual(self.strip(known), self.strip(unknown))

    def test_password_lock_holds_against_many_networks(self):
        tokens = self.login_mobile()
        self.assertEqual(self.post('password/set', {'password': 'TwelveChars!'}, headers=self.bearer(tokens)).status_code, 200)
        for i in range(5):   # five networks, one wrong password each
            self.post('password/login', {'identifier': '+919876543210', 'password': 'nope'}, environ_base={'REMOTE_ADDR': f'10.0.0.{i + 1}'})
        r = self.post('password/login', {'identifier': '+919876543210', 'password': 'TwelveChars!'}, environ_base={'REMOTE_ADDR': '10.0.0.99'})
        self.assertEqual((r.status_code, r.json['error']['code']), (429, 'login_locked'))

    def test_hostile_paging_values_are_refused_before_any_query(self):
        tokens = self.login_mobile()
        with mock.patch.dict(os.environ, {'DHASHU_DAILY_DISCOVERY': '1'}):
            for value in ('0', '-1', '10001', '1;DROP TABLE "User"', "1' OR '1'='1", '1e3', '１', ' 1', '0x10', '', '9' * 50):
                with self.subTest(value=value):
                    r = self.client.get('/api/v1/discovery', query_string={'passed_page': value}, headers=self.bearer(tokens))
                    self.assertEqual(r.status_code, 400, r.json)
                    self.assertEqual(r.json['error']['code'], 'validation_error')
            ok = self.client.get('/api/v1/discovery', query_string={'passed_page': '2', 'proposals_page': '1'}, headers=self.bearer(tokens))
            self.assertEqual(ok.status_code, 200, ok.json)
            self.assertEqual(ok.json['data']['passed_page'], 2)
        self.assertIsNotNone(db.fetch_one(self.conn, 'User', id='owner'))   # nothing was dropped

    def test_stats_write_cannot_set_verification_stage_or_another_member(self):
        tokens = self.login_mobile()
        before = dict(db.fetch_one(self.conn, 'User', id='owner'))
        other_before = db.fetch_one(self.conn, 'User', id='other')['stats_json']
        for extra in ({'bgv_status': 'verified'}, {'journey_state': 'married'}, {'user_id': 'other'}, {'id': 'other'}):
            with self.subTest(extra=extra):
                r = self.client.patch('/api/v1/profile/stats', json={'stats': {}, **extra}, headers=self.bearer(tokens))
                self.assertGreaterEqual(r.status_code, 400)
                self.assertLess(r.status_code, 500)
        after = db.fetch_one(self.conn, 'User', id='owner')
        self.assertEqual((after['bgv_status'], after['journey_state']), (before['bgv_status'], before['journey_state']))
        self.assertEqual(db.fetch_one(self.conn, 'User', id='other')['stats_json'], other_before)

    def test_a_used_refresh_token_cannot_be_replayed(self):
        tokens = self.login_mobile()
        first = self.post('refresh', {'refresh_token': tokens['refresh_token']})
        self.assertEqual(first.status_code, 200)
        replay = self.post('refresh', {'refresh_token': tokens['refresh_token']})
        self.assertEqual(replay.status_code, 401)
        newer = first.json['data']
        self.assertEqual(self.client.get('/api/v1/me', headers=self.bearer(newer)).status_code, 401)   # reuse revokes the family
        self.assertIsNone(sessions.sql(self.conn, 'SELECT 1 FROM "AuthSession" WHERE user_id=? AND revoked_at IS NULL', ('owner',)).fetchone())
