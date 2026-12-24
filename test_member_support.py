"""e2e-flow 8, 11, 16: notification choices, "Report a problem", the public app config
(version check), and the owner-only admin list of problem reports."""
import json
import os
from unittest import mock

import member_support
import test_admin_dashboard
import test_self_signup

_Signup = type('_Signup', (test_self_signup.SelfSignupTests,),
               {k: None for k in dir(test_self_signup.SelfSignupTests) if k.startswith('test_')})
_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})


class NotificationSettingsTests(_Signup):
    def test_defaults_then_saved_and_read_back(self):
        uid, h = self.signup()
        r = self.client.get('/api/v1/settings/notifications', headers=h)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json['data']['preferences'],
                         {'matches': True, 'dates': True, 'partner': True, 'verification': True, 'guru_billing': True, 'news': True})   # forms 14 adds guru_billing; Fix 4: all on by default
        self.assertFalse(r.json['data']['push_enabled'])                      # off until Firebase
        r = self.client.put('/api/v1/settings/notifications', headers=h, json={'preferences': {'news': False, 'dates': False}})   # turned off in Settings
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json['data']['preferences']['news'], False)
        self.assertEqual(r.json['data']['preferences']['dates'], False)
        again = self.client.get('/api/v1/settings/notifications', headers=h).json['data']['preferences']
        self.assertEqual((again['news'], again['dates'], again['matches']), (False, False, True))   # a saved choice wins over the default
        self.assertEqual(self.client.get('/api/v1/settings/notifications', headers=h).headers['Cache-Control'], 'no-store')

    def test_validation_and_sign_in_required(self):
        uid, h = self.signup()
        for body in ({'preferences': {'unknown': True}}, {'preferences': {'news': 'yes'}}, {'preferences': [], 'x': 1}, {}):
            r = self.client.put('/api/v1/settings/notifications', headers=h, json=body)
            self.assertEqual(r.status_code, 400, body)
            self.assertEqual(r.json['error']['code'], 'validation_error')
        self.assertEqual(self.client.get('/api/v1/settings/notifications').status_code, 401)

    def test_each_member_sees_only_their_own_choices(self):
        _, a = self.signup('+919000000001')
        _, b = self.signup('+919000000002')
        self.client.put('/api/v1/settings/notifications', headers=a, json={'preferences': {'news': False}})
        self.assertFalse(self.client.get('/api/v1/settings/notifications', headers=a).json['data']['preferences']['news'])
        self.assertTrue(self.client.get('/api/v1/settings/notifications', headers=b).json['data']['preferences']['news'])


class ProblemReportTests(_Signup):
    def test_report_is_stored_with_only_the_typed_message(self):
        uid, h = self.signup()
        r = self.client.post('/api/v1/support/reports', headers=h,
                             json={'category': 'bug', 'message': '  The Week tab shows nothing.\x07 ', 'app_version': '1.0.0'})
        self.assertEqual(r.status_code, 200, r.json)
        self.assertTrue(r.json['data']['received'])
        row = dict(self.conn.execute('SELECT * FROM "ProblemReport"').fetchone())
        self.assertEqual((row['user_id'], row['category'], row['message'], row['app_version'], row['status']),
                         (uid, 'bug', 'The Week tab shows nothing.', '1.0.0', 'new'))

    def test_validation_messages_are_plain(self):
        uid, h = self.signup()
        cases = [({'category': 'bug', 'message': 'short'}, 'at least 10'),
                 ({'category': 'weird', 'message': 'A long enough message.'}, 'Choose what'),
                 ({'category': 'bug', 'message': 'x' * 1001}, 'under 1000'),
                 ({'category': 'bug'}, 'Choose a topic'),
                 ({'category': 'bug', 'message': 'A long enough message.', 'screenshot': 'data:'}, 'Choose a topic')]
        for body, text in cases:
            r = self.client.post('/api/v1/support/reports', headers=h, json=body)
            self.assertEqual(r.status_code, 400, body)
            self.assertIn(text, r.json['error']['message'])
        # A bad version is dropped, not stored.
        self.client.post('/api/v1/support/reports', headers=h, json={'category': 'other', 'message': 'A long enough message.', 'app_version': "1.0; drop"})
        self.assertIsNone(self.conn.execute('SELECT app_version FROM "ProblemReport"').fetchone()['app_version'])
        # Without sign-in the request is refused (401, or 403 by the API's same-site check) and nothing is stored.
        before = self.conn.execute('SELECT COUNT(*) AS n FROM "ProblemReport"').fetchone()['n']
        self.assertIn(self.client.post('/api/v1/support/reports', json={'category': 'bug', 'message': 'A long enough message.'}).status_code, (401, 403))
        self.assertEqual(self.conn.execute('SELECT COUNT(*) AS n FROM "ProblemReport"').fetchone()['n'], before)

    def test_rate_limited_per_member(self):
        uid, h = self.signup()
        for i in range(member_support.REPORTS_PER_DAY):
            self.assertEqual(self.client.post('/api/v1/support/reports', headers=h,
                                              json={'category': 'bug', 'message': f'Problem number {i} here.'}).status_code, 200)
        r = self.client.post('/api/v1/support/reports', headers=h, json={'category': 'bug', 'message': 'One report too many.'})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json['error']['code'], 'rate_limited')
        self.assertIn('24 hours', r.json['error']['message'])

    def test_account_deletion_purge_removes_the_members_rows(self):
        import account_deletion
        uid, h = self.signup()
        self.client.post('/api/v1/support/reports', headers=h, json={'category': 'bug', 'message': 'A long enough message.'})
        self.client.put('/api/v1/settings/notifications', headers=h, json={'preferences': {'news': True}})
        account_deletion.purge(self.conn, uid)
        self.assertIsNone(self.conn.execute('SELECT 1 FROM "ProblemReport" WHERE user_id = ?', (uid,)).fetchone())
        self.assertIsNone(self.conn.execute('SELECT 1 FROM "NotificationPreference" WHERE user_id = ?', (uid,)).fetchone())


class AppConfigTests(_Signup):
    def test_public_cacheable_and_off_when_unset(self):
        r = self.client.get('/api/v1/catalog/app-config')
        self.assertEqual(r.status_code, 200)
        data = r.json['data']
        self.assertIsNone(data['min_version'])                                # no update screen
        self.assertEqual(data['support_email'], 'hello@dhashu.com')
        self.assertTrue(data['store_url_android'].startswith('https://play.google.com/'))
        self.assertIn('max-age', r.headers['Cache-Control'])
        etag = r.headers['ETag']
        self.assertEqual(self.client.get('/api/v1/catalog/app-config', headers={'If-None-Match': etag}).status_code, 304)

    def test_minimum_version_and_links_from_settings(self):
        env = {'DHASHU_MIN_APP_VERSION': '1.2.0', 'DHASHU_PRIVACY_URL': 'https://example.org/privacy',
               'DHASHU_TERMS_URL': 'http://insecure.example/terms', 'AUTH_PUBLIC_ORIGIN': 'https://app.example.org'}
        with mock.patch.dict(os.environ, env):
            data = self.client.get('/api/v1/catalog/app-config').json['data']
        self.assertEqual(data['min_version'], '1.2.0')
        self.assertEqual(data['privacy_url'], 'https://example.org/privacy')
        self.assertIsNone(data['terms_url'])                                  # https only
        self.assertEqual(data['delete_account_url'], 'https://app.example.org/delete-account')
        with mock.patch.dict(os.environ, {'DHASHU_MIN_APP_VERSION': 'latest!'}):
            self.assertIsNone(member_support.app_config()['min_version'])     # junk is ignored


class ProblemReportAdminTests(_Admin):
    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def test_owner_sees_reports_by_opaque_member_and_views_are_audited(self):
        member_support.create_report(self.conn, 'user-abcdef123456', {'category': 'display', 'message': 'Buttons overlap on my phone.'})
        self.login()
        report = self.client.get('/api/reports/problems').get_json()
        self.assertEqual(report['rows'][0]['category'], 'display')
        self.assertEqual(report['rows'][0]['member'], 'member-123456')
        self.assertNotIn('user-abcdef123456', json.dumps(report))
        actions = {r['action'] for r in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()}
        self.assertIn('report_view', actions)

    def test_other_roles_are_refused(self):
        self.login()
        for role in ('support', 'marketing'):
            self.conn.execute('UPDATE "AdminIdentity" SET role = ?', (role,))
            self.conn.commit()
            self.assertEqual(self.client.get('/api/reports/problems').status_code, 403, role)
