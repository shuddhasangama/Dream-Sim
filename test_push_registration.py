"""push 6d (phone test 2 Dec): push never registered for a member still in sign-up / verification.

The server accepts and stores (encrypted) the token of an ONBOARDING member; one log line per save /
refusal with a masked member id and never the token; the app's refusal (no token) is recorded so
the admin member page can say "Push: off (reason)"; and the admin "Send test push to my phone" finds
the registered phone. Firebase is faked (push_service._post): no real call is made."""
import json
import os
import unittest
from unittest import mock

import db
import push_service
import test_admin_dashboard
import test_week_api
from test_push_service import ON, TOKEN, FakeFcm

_Week = type('_Week', (test_week_api.WeekApiTests,), {k: None for k in dir(test_week_api.WeekApiTests) if k.startswith('test_')})
_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})


class OnboardingMemberRegistersTests(_Week):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, ON); env.start(); self.addCleanup(env.stop)
        # The owner's real situation: signed in, sign-up / verification still open.
        self.conn.execute('UPDATE "User" SET journey_state=?, bgv_status=?, stats_json=? WHERE id=?',
                          ('onboarding', 'pending', json.dumps({'signup_version': 3, 'signup_submitted': True}), 'owner'))
        self.conn.commit()

    def api(self, path, body, uid='owner'):
        return self.client.post('/api/v1' + path, json=body, headers=self.headers[uid])

    def test_an_onboarding_member_token_is_stored_encrypted(self):
        with self.assertLogs('dhashu.push', level='INFO') as logs:
            r = self.api('/push/devices', {'token': TOKEN, 'platform': 'android'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['data'], {'registered': True, 'push': 'ok'})
        row = db.fetch_one(self.conn, 'PushDevice', user_id='owner')
        self.assertIsNotNone(row)
        self.assertNotEqual(row['protected_token'], TOKEN)
        self.assertEqual(push_service._cipher().decrypt(row['protected_token'].encode()).decode(), TOKEN)
        line = ' '.join(r.getMessage() for r in logs.records)
        self.assertIn('push device saved member=', line)
        self.assertIn('platform=android', line)
        self.assertNotIn(TOKEN, line)
        self.assertNotIn('member=owner ', line + ' ')                  # masked, never the whole id

    def test_refresh_on_every_start_updates_the_same_row(self):
        for _ in range(3):
            self.assertEqual(self.api('/push/devices', {'token': TOKEN, 'platform': 'android'}).status_code, 200)
        self.assertEqual(len(db.fetch_all(self.conn, 'PushDevice', user_id='owner')), 1)

    def test_server_without_firebase_refuses_with_a_logged_reason(self):
        with mock.patch.dict(os.environ, {'FIREBASE_SERVICE_ACCOUNT_JSON': ''}), self.assertLogs('dhashu.push', level='WARNING') as logs:
            r = self.api('/push/devices', {'token': TOKEN, 'platform': 'android'})
        self.assertEqual(r.get_json()['data'], {'registered': False, 'push': 'not_configured'})
        self.assertIn('push device refused member=', logs.records[0].getMessage())
        self.assertIn('reason=not_configured', logs.records[0].getMessage())

    def test_a_refusal_is_recorded_without_a_token_and_cleared_by_a_later_save(self):
        with self.assertLogs('dhashu.push', level='INFO') as logs:
            r = self.api('/push/devices/declined', {'reason': 'denied'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn('reason=denied', logs.records[0].getMessage())
        self.assertEqual(push_service.admin_line(self.conn, 'owner'), 'off (notifications blocked on the phone)')
        self.assertEqual(self.api('/push/devices/declined', {'reason': 'anything'}).status_code, 400)
        self.assertEqual(self.api('/push/devices/declined', {'reason': 'denied', 'token': TOKEN}).status_code, 400)
        self.api('/push/devices', {'token': TOKEN, 'platform': 'android'})
        self.assertEqual(push_service.admin_line(self.conn, 'owner'), 'on (Android)')
        stats = json.loads(db.fetch_one(self.conn, 'User', id='owner')['stats_json'])
        self.assertNotIn('push_choice', stats)
        self.assertTrue(stats['signup_submitted'])                       # nothing else in stats touched

    def test_sign_out_removes_the_phone(self):
        self.api('/push/devices', {'token': TOKEN, 'platform': 'android'})
        self.assertEqual(self.api('/push/devices/remove', {'token': TOKEN}).get_json()['data'], {'removed': 1})
        self.assertEqual(push_service.admin_line(self.conn, 'owner'), 'off (phone not registered yet)')


class AdminFindsThePhoneTests(_Admin):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {**ON, 'DHASHU_OWNER_MEMBER_ID': 'u1'}); env.start(); self.addCleanup(env.stop)
        push_service._token_cache.update(value=None, expires=0)
        push_service.register(self.conn, 'u1', TOKEN, 'android')          # u1 is an onboarding member in this fixture
        self.conn.commit()

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def test_send_test_push_finds_the_onboarding_members_phone(self):
        self.login(role='owner')
        fcm = FakeFcm()
        with mock.patch.object(push_service, '_post', side_effect=fcm):
            r = self.client.post('/api/providers/test-push', json={}, headers=self.headers())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['result'], 'sent')
        self.assertEqual(fcm.sent[0]['message']['token'], TOKEN)
        self.assertNotIn(TOKEN, r.get_data(as_text=True))

    def test_member_page_shows_push_on_or_off_with_a_reason(self):
        self.login(role='owner')
        r = self.client.get('/api/members/u1')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['account']['push'], 'on (Android)')
        self.assertNotIn(TOKEN, r.get_data(as_text=True))
        self.assertEqual(self.client.get('/api/members/u2').get_json()['account']['push'], 'off (phone not registered yet)')
        with mock.patch.dict(os.environ, {'FIREBASE_SERVICE_ACCOUNT_JSON': ''}):
            self.assertEqual(self.client.get('/api/members/u1').get_json()['account']['push'],
                             'off (push is not set up on the server: not configured)')


if __name__ == '__main__':
    unittest.main()
