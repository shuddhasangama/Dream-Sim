"""dec3 (owner, 3 Dec): admin sign-in answers. A wrong email, password or authenticator code is ONE message that
never says which part was wrong (so a right password is never confirmed); a lockout gives the wait. No answer
carries anything about the account. Nothing outside the machine is called."""
import time
from unittest.mock import patch

import test_admin_dashboard
from admin_dashboard import security

_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})
ORIGIN = {'Origin': 'http://localhost'}
EMAIL = 'office@shuddhasangama.org'
CREDENTIALS = 'Email, password or code is incorrect.'


class LoginMessageTests(_Admin):
    def post(self, **body):
        with patch('time.time', return_value=self.now):
            return self.client.post('/api/login', json=body, headers=ORIGIN)

    def wrong_code(self):
        right = security.code(self.secret, self.now // 30)
        return '000000' if right != '000000' else '111111'

    def test_wrong_password_unknown_email_and_disabled_admin_read_the_same(self):
        answers = [self.post(email=EMAIL, password='wrong', code=self.wrong_code()),
                   self.post(email='nobody@example.com', password=self.password, code=self.wrong_code()),
                   self.post(email='nobody@example.com', password='wrong', code='')]
        self.conn.execute('UPDATE "AdminIdentity" SET enabled=0 WHERE email=?', (EMAIL,)); self.conn.commit()
        answers.append(self.post(email=EMAIL, password=self.password, code=self.wrong_code()))
        for r in answers:
            self.assertEqual(r.status_code, 401)
            self.assertEqual(r.get_json(), {'error': CREDENTIALS, 'code': 'invalid_credentials'})   # nothing else in it

    def test_a_wrong_code_after_the_right_password_reads_the_same_as_a_wrong_password(self):
        code = self.post(email=EMAIL, password=self.password, code=self.wrong_code())
        password = self.post(email=EMAIL, password='wrong', code=self.wrong_code())
        self.assertEqual((code.status_code, code.get_json()), (401, {'error': CREDENTIALS, 'code': 'invalid_credentials'}))
        self.assertEqual(code.get_json(), password.get_json())                            # nothing tells them apart
        self.assertNotIn('Set-Cookie', code.headers)                                       # not signed in

    def test_a_reused_code_reads_the_same(self):
        self.assertEqual(self.login().status_code, 200)
        r = self.post(email=EMAIL, password=self.password, code=security.code(self.secret, self.now // 30))
        self.assertEqual(r.get_json(), {'error': CREDENTIALS, 'code': 'invalid_credentials'})

    def test_the_right_details_still_sign_in(self):
        self.assertEqual(self.login().status_code, 200)

    def test_lockout_gives_the_wait_and_no_account_detail(self):
        for _ in range(12):
            r = self.post(email=EMAIL, password='wrong', code='000000')
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.get_json(), {'error': 'Too many attempts. Try again in 15 minutes.', 'code': 'throttled', 'retry_after_minutes': 15})
        r = self.post(email=EMAIL, password=self.password, code=self.wrong_code())       # locked: only the wait
        self.assertEqual(r.get_json()['code'], 'throttled')
