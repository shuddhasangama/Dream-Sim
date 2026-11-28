from test_auth import AuthenticationTests, ORIGIN
from concurrent.futures import ThreadPoolExecutor
import auth_sessions as sessions
import member_password
import db
from unittest import mock

class MemberPasswordTests(AuthenticationTests):
    def test_backoff_helpers_and_cap(self):
        self.assertEqual([sessions.password_backoff_delay(n) for n in (1,2,3,7,100)], [1,2,4,60,60])
        key='synthetic-unit-backoff-key'
        with mock.patch.object(sessions,'now',return_value=1000):
            self.assertEqual(sessions.password_backoff_remaining(self.conn,key),0)
            sessions.record_password_failure(self.conn,key)
            self.assertEqual(sessions.password_backoff_remaining(self.conn,key),1)
        with mock.patch.object(sessions,'now',return_value=1001):
            self.assertEqual(sessions.password_backoff_remaining(self.conn,key),0)
            sessions.record_password_failure(self.conn,key)
            self.assertEqual(sessions.password_backoff_remaining(self.conn,key),2)
        with mock.patch.object(sessions,'now',return_value=1901):
            self.assertEqual(sessions.password_backoff_remaining(self.conn,key),0)
            sessions.sql(self.conn,'INSERT INTO "AuthThrottle" (id,attempts,expires_at) VALUES (?,?,?)',('stale-synthetic',1,-90000))
            self.conn.commit()
            sessions.record_password_failure(self.conn,key)
            self.assertEqual(sessions.password_backoff_remaining(self.conn,key),1)
            self.assertIsNone(sessions.sql(self.conn,'SELECT id FROM "AuthThrottle" WHERE id=?',('stale-synthetic',)).fetchone())

    def test_concurrent_failed_checks_increment_one_pair_atomically(self):
        key='synthetic-concurrent-backoff-key'
        def fail_once(_):
            conn=db.get_connection(self.db_path)
            try:
                sessions.record_password_failure(conn,key)
            finally:
                conn.close()
        with mock.patch.object(sessions,'now',return_value=1000):
            with ThreadPoolExecutor(max_workers=4) as workers:
                list(workers.map(fail_once,range(4)))
            row=sessions.sql(self.conn,'SELECT attempts FROM "AuthThrottle" WHERE id=?',(key,)).fetchone()
            self.assertEqual(row['attempts'],4)
            self.assertEqual(sessions.password_backoff_remaining(self.conn,key),8)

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
        with mock.patch.object(sessions, 'now', return_value=1000):
            first=self.post('password/login',{'identifier':'+15550000000','password':'bad'})
            blocked=self.post('password/login',{'identifier':'+15550000000','password':'bad'})
        self.assertEqual(first.status_code,400)
        self.assertEqual(blocked.status_code,429)
        self.assertEqual(blocked.json['error']['code'],'rate_limited')
        self.assertEqual(blocked.headers['Retry-After'],'1')
        self.assertEqual(self.login_mobile()['user_id'],'owner')

    def test_password_backoff_grows_and_resets_after_window(self):
        self.set_password()
        body={'identifier':'+919876543210','password':'wrong-password'}
        for timestamp, expected_wait in ((1000,1),(1001,2),(1003,4),(1007,8)):
            with mock.patch.object(sessions,'now',return_value=timestamp):
                failed=self.post('password/login',body)
                blocked=self.post('password/login',body)
            self.assertEqual(failed.status_code,400)
            self.assertEqual(blocked.status_code,429)
            self.assertEqual(blocked.headers['Retry-After'],str(expected_wait))
        with mock.patch.object(sessions,'now',return_value=1007+900):
            reset=self.post('password/login',body)
            blocked=self.post('password/login',body)
        self.assertEqual(reset.status_code,400)
        self.assertEqual(blocked.headers['Retry-After'],'1')

    def test_success_clears_failures_and_other_address_is_independent(self):
        self.set_password()
        body={'identifier':'+919876543210','password':'wrong-password'}
        with mock.patch.object(sessions,'now',return_value=1000):
            self.assertEqual(self.post('password/login',body).status_code,400)
            other=self.post('password/login',body,environ_base={'REMOTE_ADDR':'127.0.0.2'})
            self.assertEqual(other.status_code,400)
            self.assertEqual(self.post('password/login',body).status_code,429)
        with mock.patch.object(sessions,'now',return_value=1001):
            good=self.post('password/login',dict(body,password='TwelveChars!'))
            self.assertEqual(good.status_code,200)
            failed=self.post('password/login',body)
            blocked=self.post('password/login',body)
        self.assertEqual(failed.status_code,400)
        self.assertEqual(blocked.headers['Retry-After'],'1')

    def test_invalid_password_inputs_do_not_bypass_backoff(self):
        self.set_password()
        with mock.patch.object(sessions,'now',return_value=1000):
            self.assertEqual(self.post('password/login',{'identifier':'+919876543210','password':None}).status_code,400)
            for bad in ([],{},'x'*129):
                with self.subTest(password=type(bad).__name__):
                    self.assertEqual(self.post('password/login',{'identifier':'+919876543210','password':bad}).status_code,429)
            self.assertEqual(self.post('password/login',{'identifier':'+919876543210','password':'TwelveChars!'}).status_code,429)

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

    def test_web_password_signin_obeys_backoff(self):
        self.set_password()
        body={'action':'password','destination':'+919876543210','password':'wrong-password'}
        with mock.patch.object(sessions,'now',return_value=1000):
            first=self.client.post('/signin',data=body,headers={'Origin':ORIGIN})
            blocked=self.client.post('/signin',data=dict(body,password='TwelveChars!'),headers={'Origin':ORIGIN})
        self.assertEqual(first.status_code,200)
        self.assertEqual(blocked.status_code,200)
        with mock.patch.object(sessions,'now',return_value=1001):
            success=self.client.post('/signin',data=dict(body,password='TwelveChars!'),headers={'Origin':ORIGIN})
        self.assertEqual(success.status_code,302)
        self.assertEqual(success.headers['Location'],'/dashboard')

    def test_account_disabled_between_password_check_and_lock_counts_failure(self):
        self.set_password()
        before=sessions.sql(self.conn,'SELECT COUNT(*) FROM "AuthThrottle"').fetchone()[0]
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
        after=sessions.sql(self.conn,'SELECT COUNT(*) FROM "AuthThrottle"').fetchone()[0]
        self.assertEqual(after,before+1)
