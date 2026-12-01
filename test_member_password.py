from test_auth import AuthenticationTests, ORIGIN
from concurrent.futures import ThreadPoolExecutor
import auth_sessions as sessions
import member_password
import db
from unittest import mock

class MemberPasswordTests(AuthenticationTests):
    # adithya-merge: Adithya's back-off tests, kept in intent and moved onto the ONE password-failure
    # rule the member sees (security 3.2: 5 wrong passwords for a number in 15 minutes pause that
    # number for 15 minutes, code login_locked). His separate exponential back-off is not merged,
    # so a member never meets two different rules; see dev-reports/adithya-merge/report.md.
    def test_one_password_failure_rule(self):
        self.assertEqual((member_password.LOCK_FAILURES,member_password.LOCK_SECONDS),(5,900))
        for name in ('password_backoff_delay','password_backoff_remaining','record_password_failure'):
            self.assertFalse(hasattr(sessions,name),name)

    def test_concurrent_failed_checks_increment_one_number_atomically(self):
        key='synthetic-concurrent-failure-key'
        def fail_once(_):
            conn=db.get_connection(self.db_path)
            try:
                sessions.throttle(conn,[key],10**6,member_password.LOCK_SECONDS)   # the counter _note_failure uses
            finally:
                conn.close()
        with ThreadPoolExecutor(max_workers=4) as workers:
            list(workers.map(fail_once,range(4)))
        row=sessions.sql(self.conn,'SELECT attempts FROM "AuthThrottle" WHERE id=?',(key,)).fetchone()
        self.assertEqual(row['attempts'],4)

    def set_password(self,password='TwelveChars!'):
        tokens=self.login_mobile()
        response=self.post('password/set',{'password':password},headers=self.bearer(tokens))
        self.assertEqual(response.status_code,200,response.json)
        return tokens,response.json['data']

    def test_twelve_character_minimum_and_phone_login(self):
        tokens=self.login_mobile()
        self.assertEqual(self.post('password/set',{'password':'elevenchars'},headers=self.bearer(tokens)).status_code,400)
        r=self.post('password/set',{'password':'TwelveChars!'},headers=self.bearer(tokens))
        self.assertEqual(r.status_code,200,r.json)
        self.start.reset_mock();self.check.reset_mock()
        r=self.post('password/login',{'identifier':'+919876543210','password':'TwelveChars!'})
        self.assertEqual(r.status_code,200,r.json)
        self.start.assert_not_called();self.check.assert_not_called()
        self.assertEqual(self.client.get('/api/v1/me',headers=self.bearer(tokens)).status_code,401)
        self.assertNotIn('TwelveChars!',db.fetch_one(self.conn,'Account',user_id='owner')['password_hash'])
        self.assertEqual(self.post('password/set',{'password':'AnotherPass!'},headers=self.bearer(r.json['data'])).status_code,403)

    def test_email_authentication_and_enrollment_removed(self):
        _,tokens=self.set_password()
        self.conn.execute('UPDATE Account SET verified_email=1 WHERE user_id=?',('owner',));self.conn.commit()
        self.start.reset_mock()
        self.assertEqual(self.post('password/login',{'identifier':'owner@example.test','password':'TwelveChars!'}).status_code,400)
        self.assertEqual(self.post('request',{'channel':'email','destination':'owner@example.test'}).status_code,400)
        self.assertEqual(self.post('email/request',{'email':'new@example.test','password':'TwelveChars!'},headers=self.bearer(tokens)).status_code,404)
        self.start.assert_not_called()

    def test_reset_phone_only_revokes_old_sessions_even_with_stored_email(self):
        _,old=self.set_password()
        self.conn.execute('UPDATE Account SET verified_email=1 WHERE user_id=?',('owner',));self.conn.commit()
        self.conn.execute('DELETE FROM AuthThrottle');self.conn.commit()
        proof=self.login_mobile()
        self.assertEqual(self.post('password/set',{'password':'NewPassword!'},headers=self.bearer(proof)).status_code,200)
        self.assertEqual(self.client.get('/api/v1/me',headers=self.bearer(old)).status_code,401)
        self.assertEqual(self.post('password/login',{'identifier':'+919876543210','password':'TwelveChars!'}).status_code,400)
        with mock.patch.object(sessions,'now',return_value=sessions.now()+1):
            self.assertEqual(self.post('password/login',{'identifier':'+919876543210','password':'NewPassword!'}).status_code,200)

    def test_testers_expiry_and_disabled_accounts(self):
        t=sessions.issue(self.conn,'owner')
        self.assertEqual(self.post('password/set',{'password':'TwelveChars!'},headers=self.bearer(t)).status_code,403)
        proof=self.login_mobile()
        self.conn.execute('UPDATE PasswordGrant SET expires_at=0');self.conn.commit()
        self.assertEqual(self.post('password/set',{'password':'TwelveChars!'},headers=self.bearer(proof)).status_code,403)
        self.conn.execute('UPDATE Account SET auth_enabled=0 WHERE user_id=?',('owner',));self.conn.commit()
        self.assertEqual(self.post('password/login',{'identifier':'+919876543210','password':'TwelveChars!'}).status_code,400)

    def test_password_login_throttled(self):
        for _ in range(11):r=self.post('password/login',{'identifier':'+15550000000','password':'bad'})
        self.assertEqual(r.status_code,429)
        self.assertEqual(self.login_mobile()['user_id'],'owner')   # a code sign-in still works

    def wrong(self,**kw):
        return self.post('password/login',{'identifier':'+919876543210','password':'wrong-password'},**kw)

    def test_lock_after_five_failures_then_reopens_after_window(self):
        self.set_password()
        t=sessions.now()
        with mock.patch.object(sessions,'now',return_value=t):
            for _ in range(5):self.assertEqual(self.wrong().status_code,400)
            locked=self.post('password/login',{'identifier':'+919876543210','password':'TwelveChars!'})
        self.assertEqual(locked.status_code,429)
        self.assertEqual(locked.json['error']['code'],'login_locked')
        self.assertEqual(locked.headers['Retry-After'],'900')
        with mock.patch.object(sessions,'now',return_value=t+901):
            self.assertEqual(self.post('password/login',{'identifier':'+919876543210','password':'TwelveChars!'}).status_code,200)

    def test_success_clears_failures_and_every_address_counts_for_the_number(self):
        self.set_password()
        for _ in range(3):self.assertEqual(self.wrong().status_code,400)   # (stays under the per-number request budget of 10)
        self.assertEqual(self.post('password/login',{'identifier':'+919876543210','password':'TwelveChars!'}).status_code,200)
        for _ in range(4):self.assertEqual(self.wrong().status_code,400)      # the count started again
        self.assertEqual(self.wrong(environ_base={'REMOTE_ADDR':'127.0.0.2'}).status_code,400)   # another network counts too
        self.assertEqual(self.wrong().json['error']['code'],'login_locked')

    def test_invalid_password_inputs_do_not_bypass_the_lock(self):
        self.set_password()
        for bad in (None,[],{},'x'*129,'wrong-password'):
            with self.subTest(password=type(bad).__name__):
                self.assertEqual(self.post('password/login',{'identifier':'+919876543210','password':bad}).status_code,400)
        r=self.post('password/login',{'identifier':'+919876543210','password':'TwelveChars!'})
        self.assertEqual((r.status_code,r.json['error']['code']),(429,'login_locked'))

    def test_missing_wrong_type_and_malicious_identifier(self):
        self.assertEqual(self.post('password/login',{}).status_code,400)
        for index,identifier in enumerate((None,[],{},"' OR 1=1 --")):
            with self.subTest(identifier=type(identifier).__name__):
                response=self.post('password/login',{'identifier':identifier,'password':'TwelveChars!'},
                                   environ_base={'REMOTE_ADDR':'127.0.0.'+str(index+2)})
                self.assertEqual(response.status_code,400)
                self.assertEqual(response.json['error']['code'],'invalid_credentials')
        oversized=self.post('password/login',{'identifier':'x'*5000,'password':'TwelveChars!'})
        self.assertEqual(oversized.status_code,413)

    def test_web_password_signin_obeys_the_lock(self):
        self.set_password()
        body={'action':'password','destination':'+919876543210','password':'wrong-password'}
        t=sessions.now()
        with mock.patch.object(sessions,'now',return_value=t):
            for _ in range(5):self.assertEqual(self.client.post('/signin',data=body,headers={'Origin':ORIGIN}).status_code,200)
            blocked=self.client.post('/signin',data=dict(body,password='TwelveChars!'),headers={'Origin':ORIGIN})
        self.assertEqual(blocked.status_code,200)                 # the sign-in page again, not the dashboard
        with mock.patch.object(sessions,'now',return_value=t+901):
            success=self.client.post('/signin',data=dict(body,password='TwelveChars!'),headers={'Origin':ORIGIN})
        self.assertEqual(success.status_code,302)
        self.assertEqual(success.headers['Location'],'/dashboard')

    def test_account_disabled_between_password_check_and_lock_counts_failure(self):
        self.set_password()
        original=member_password.check_password_hash
        def disable_after_check(hashed,value):
            valid=original(hashed,value)
            self.conn.execute('UPDATE "Account" SET auth_enabled=0 WHERE user_id=?',('owner',))
            self.conn.commit()
            return valid
        with mock.patch.object(member_password,'check_password_hash',side_effect=disable_after_check):
            response=self.post('password/login',{'identifier':'+919876543210','password':'TwelveChars!'})
        self.assertEqual(response.status_code,400)
        self.assertEqual(response.json['error']['code'],'invalid_credentials')
        # adithya-merge: counted on the one rule's per-number counter (his version counted all
        # AuthThrottle rows; master also keeps per-IP/per-number request budgets in that table).
        with self.client.application.app_context():
            self.assertEqual(member_password._failures(self.conn,'+919876543210'),1)
