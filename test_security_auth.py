"""security Part 3: sign-in and sign-up resist attack. SMS is mocked (no MSG91 call).
Lockout with a clear wait and no account enumeration, password rules and hash upgrade,
per-number verify cap, device-bound sessions, a new-device notice, credential-stuffing
alerts and the real Retry-After on 429s."""
import json
from unittest import mock

from werkzeug.security import generate_password_hash

import auth_sessions as sessions
import db
import test_member_password as base

_Base = type('_Base', (base.MemberPasswordTests,), {k: None for k in dir(base.MemberPasswordTests) if k.startswith('test_')})
PHONE = '+919876543210'
UNKNOWN = '+919800000777'
DEVICE_A = {'X-DhaShu-Device': 'a' * 24}
DEVICE_B = {'X-DhaShu-Device': 'b' * 24}


class SignInAttackTests(_Base):
    def login(self, identifier, password, ip='10.20.0.1', headers=None):
        return self.post('password/login', {'identifier': identifier, 'password': password}, environ_base={'REMOTE_ADDR': ip}, headers=headers or {})

    def test_lockout_after_five_failures_says_how_long_and_reveals_no_account(self):
        self.set_password()
        for target in (PHONE, UNKNOWN):
            answers = [self.login(target, 'Wrong-password-1', ip=f'10.30.{i}.1') for i in range(6)]
            self.assertEqual([a.status_code for a in answers[:5]], [400] * 5)
            locked = answers[5]
            self.assertEqual((locked.status_code, locked.json['error']['code']), (429, 'login_locked'))
            self.assertEqual(locked.headers['Retry-After'], '900')
            self.assertIn('15 minutes', locked.json['error']['message'])
        known, unknown = (self.login(t, 'Wrong-password-1', ip='10.31.0.1').json['error'] for t in (PHONE, UNKNOWN))
        self.assertEqual((known['code'], known['message']), (unknown['code'], unknown['message']))   # same answer either way
        self.assertEqual(self.login(PHONE, 'TwelveChars!', ip='10.32.0.1').status_code, 429)        # even the right password waits

    def test_weak_and_common_passwords_are_refused_with_the_rule(self):
        tokens = self.login_mobile()
        for weak in ('Password@2026', '123456789012', 'qwerty!!!!!!', '9876543210xx'):
            r = self.post('password/set', {'password': weak}, headers=self.bearer(tokens))
            self.assertEqual((r.status_code, r.json['error']['code']), (400, 'weak_password'), weak)
        rules = self.client.get('/api/v1/auth/password/rules').json['data']
        self.assertEqual((rules['min_length'], rules['max_length']), (12, 128))
        self.assertIn('password', rules['common_words'])

    def test_an_older_hash_is_upgraded_to_scrypt_on_the_next_good_sign_in(self):
        self.set_password()
        self.conn.execute('UPDATE Account SET password_hash=? WHERE user_id=?', (generate_password_hash('TwelveChars!', method='pbkdf2:sha256:1000'), 'owner'))
        self.conn.commit()
        self.assertEqual(self.login(PHONE, 'TwelveChars!').status_code, 200)
        self.assertTrue(db.fetch_one(self.conn, 'Account', user_id='owner')['password_hash'].startswith('scrypt:'))

    def test_a_password_change_revokes_every_session_and_is_noted(self):
        tokens, fresh = self.set_password()
        self.assertEqual(self.client.get('/api/v1/me', headers=self.bearer(tokens)).status_code, 401)
        notices = self.client.get('/api/v1/security/notices', headers=self.bearer(fresh)).json['data']['notices']
        self.assertIn('password_changed', [n['kind'] for n in notices])

    def test_wrong_code_guesses_are_capped_per_number_across_codes(self):
        guesses = 0
        for round_ in range(4):
            with mock.patch('auth_sessions.now', return_value=sessions.now() + 3601 * round_):
                challenge = self.challenge(destination=PHONE)
                for _ in range(5):
                    self.check.return_value = False
                    self.post('verify', {'challenge_id': challenge, 'code': '000000'}, environ_base={'REMOTE_ADDR': f'10.40.{guesses}.1'})
                    guesses += 1
        calls = self.check.call_count
        self.assertLessEqual(calls, 10)                                            # never more than 10 provider checks a day

    def test_sessions_are_bound_to_the_phone_and_a_new_phone_is_noticed(self):
        challenge = self.challenge()
        first = self.post('verify', {'challenge_id': challenge, 'code': '123456'}, headers=DEVICE_A).json['data']
        stolen = self.post('refresh', {'refresh_token': first['refresh_token']}, headers=DEVICE_B)
        self.assertEqual(stolen.status_code, 401)                                 # a copied token from another phone
        self.assertEqual(self.post('refresh', {'refresh_token': first['refresh_token']}, headers=DEVICE_A).status_code, 200)
        with mock.patch('auth_sessions.now', return_value=sessions.now() + 3601):  # past the per-number back-off
            second = self.post('verify', {'challenge_id': self.challenge(), 'code': '123456'}, headers=DEVICE_B).json['data']
            kinds = [n['kind'] for n in self.client.get('/api/v1/security/notices', headers=self.bearer(second)).json['data']['notices']]
        self.assertIn('new_device_sign_in', kinds)
        self.assertIn('refresh_wrong_device', kinds)
        self.assertEqual(self.client.get('/api/v1/security/notices').status_code, 401)

    def test_credential_stuffing_is_detected_and_alerted_with_hashes_only(self):
        self.set_password()
        with mock.patch('alerts.emit') as emit:
            for i in range(5):
                self.login(PHONE, f'Wrong-password-{i}', ip=f'10.50.{i}.1')
        emit.assert_any_call('credential_stuffing', pattern='many_networks_one_number', count=5)
        rows = db.fetch_all(self.conn, 'SecurityEvent', kind='login_failed')
        self.assertTrue(rows)
        self.assertNotIn('9876543210', json.dumps(rows))
        self.assertNotIn('10.50.', json.dumps(rows))
        with mock.patch('alerts.emit') as emit:
            for i in range(10):
                self.login(f'+91980000{i:04d}', 'Wrong-password-1', ip='10.60.0.1')
        emit.assert_any_call('credential_stuffing', pattern='one_network_many_numbers', count=10)

    def test_otp_send_rate_limit_answers_with_the_real_wait(self):
        self.challenge(destination=PHONE)
        r = self.post('request', {'channel': 'phone', 'destination': PHONE})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.headers['Retry-After'], '60')                         # not a fixed 600
