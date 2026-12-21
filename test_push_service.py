"""Push batch: device register/remove (owner only), event -> push respects the member's choices,
lock-screen text has no personal data, invalid tokens are cleaned up, FCM is mocked, and push is
off quietly when the Firebase setting is missing or invalid. No real Firebase call is made: the
service account below is a throwaway key generated for the test (never a real one)."""
import json
import os
import re
import sqlite3
import unittest
from unittest import mock

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

import billing_catalog
import db
import provider_jobs
import push_service
import test_week_api

_Week = type('_Week', (test_week_api.WeekApiTests,), {k: None for k in dir(test_week_api.WeekApiTests) if k.startswith('test_')})
TOKEN = 'fcm-token-' + 'a' * 140          # synthetic, not a device token
OTHER = 'fcm-token-' + 'b' * 140


def fake_account():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return json.dumps({'type': 'service_account', 'project_id': 'dhashu-test', 'client_email': 'push@dhashu-test.iam.example',
                       'private_key': pem, 'token_uri': 'https://oauth2.googleapis.com/token'})


ACCOUNT = fake_account()
ON = {'FIREBASE_SERVICE_ACCOUNT_JSON': ACCOUNT, 'DHASHU_DATA_ENCRYPTION_KEY': Fernet.generate_key().decode()}


class FakeFcm:
    """Plays oauth2.googleapis.com and fcm.googleapis.com; records what was sent."""
    def __init__(self, send_status=200, send_body=None):
        self.sent, self.send_status, self.send_body = [], send_status, send_body or {}
    def __call__(self, url, body, headers, timeout):
        if url.startswith('https://oauth2.googleapis.com/'):
            assert b'assertion=' in body
            return 200, {'access_token': 'ya29.synthetic', 'expires_in': 3600}
        assert url == 'https://fcm.googleapis.com/v1/projects/dhashu-test/messages:send'
        self.sent.append(json.loads(body))
        return self.send_status, self.send_body


class PushTests(_Week):
    def setUp(self):
        super().setUp()
        self.env = mock.patch.dict(os.environ, ON); self.env.start(); self.addCleanup(self.env.stop)
        push_service._token_cache.update(value=None, expires=0)
        push_service._registered = False

    def api(self, method, path, uid='owner', body=None):
        return self.client.open('/api/v1' + path, method=method, json=body, headers=self.headers[uid])

    # ── devices ──
    def test_register_stores_the_token_encrypted_and_never_returns_it(self):
        r = self.api('POST', '/push/devices', body={'token': TOKEN, 'platform': 'android'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['data'], {'registered': True, 'push': 'ok'})
        self.assertNotIn(TOKEN, r.get_data(as_text=True))
        row = db.fetch_one(self.conn, 'PushDevice', user_id='owner')
        self.assertNotEqual(row['protected_token'], TOKEN)
        self.assertNotIn(TOKEN, json.dumps(dict(row)))
        self.assertEqual(row['id'], push_service.device_id(TOKEN))

    def test_two_registrations_at_once_keep_one_row_and_no_error(self):
        """4 Dec (Sentry UniqueViolation PushDevice_pkey): app launch and resume register the same
        phone at once. Both read "no row" before either writes; the second must update, not fail."""
        real = db.fetch_one
        def before_the_other_commits(conn, table, **where):
            return None if table == 'PushDevice' else real(conn, table, **where)
        with mock.patch.object(db, 'fetch_one', side_effect=before_the_other_commits):
            first = push_service.register(self.conn, 'owner', TOKEN, 'android')
            created = real(self.conn, 'PushDevice', id=push_service.device_id(TOKEN))['created_at']
            second = push_service.register(self.conn, 'owner', TOKEN, 'ios')
        self.assertEqual(first, {'registered': True, 'push': 'ok'})
        self.assertEqual(second, {'registered': True, 'push': 'ok'})
        rows = self.conn.execute('SELECT platform, created_at FROM "PushDevice" WHERE id=?', (push_service.device_id(TOKEN),)).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['platform'], 'ios')                 # the later call's values win
        self.assertEqual(rows[0]['created_at'], created)              # first insert's time kept

    def test_remove_only_touches_the_callers_own_devices(self):
        self.api('POST', '/push/devices', body={'token': TOKEN, 'platform': 'android'})
        self.api('POST', '/push/devices/remove', uid='partner', body={'token': TOKEN})       # not theirs: nothing removed
        self.assertIsNotNone(db.fetch_one(self.conn, 'PushDevice', user_id='owner'))
        r = self.api('POST', '/push/devices/remove', body={'token': TOKEN})
        self.assertEqual(r.get_json()['data'], {'removed': 1})
        self.assertIsNone(db.fetch_one(self.conn, 'PushDevice', user_id='owner'))

    def test_the_same_phone_moves_to_the_member_who_signs_in_next(self):
        self.api('POST', '/push/devices', body={'token': TOKEN, 'platform': 'android'})
        self.api('POST', '/push/devices', uid='partner', body={'token': TOKEN, 'platform': 'android'})
        self.assertIsNone(db.fetch_one(self.conn, 'PushDevice', user_id='owner'))
        self.assertIsNotNone(db.fetch_one(self.conn, 'PushDevice', user_id='partner'))

    def test_account_deletion_removes_every_device(self):
        for t in (TOKEN, OTHER):
            self.api('POST', '/push/devices', body={'token': t, 'platform': 'android'})
        self.assertEqual(push_service.unregister(self.conn, 'owner')['removed'], 2)

    def test_bad_input_and_signed_out_are_refused(self):
        self.assertEqual(self.api('POST', '/push/devices', body={'token': 'x', 'platform': 'android'}).status_code, 400)
        self.assertEqual(self.api('POST', '/push/devices', body={'token': TOKEN, 'platform': 'windows'}).status_code, 400)
        self.assertEqual(self.api('POST', '/push/devices', body={'token': TOKEN, 'platform': 'android', 'user_id': 'partner'}).status_code, 400)
        self.assertIn(self.client.post('/api/v1/push/devices', json={'token': TOKEN, 'platform': 'android'}).status_code, (401, 403))   # signed out

    # ── events ──
    def test_events_respect_the_members_notification_choices(self):
        self.api('POST', '/push/devices', body={'token': TOKEN, 'platform': 'android'})
        self.assertIsNotNone(push_service.notify(self.conn, 'owner', 'new_match', 'w1'))
        self.conn.commit()                      # the caller's transaction ends (SQLite: frees the write lock)
        saved = self.api('PUT', '/settings/notifications', body={'preferences': {'matches': False}})
        self.assertEqual(saved.status_code, 200, saved.get_data(as_text=True)[:200])
        self.assertIsNone(push_service.notify(self.conn, 'owner', 'mutual_interest', 'l1'))
        self.assertIsNotNone(push_service.notify(self.conn, 'owner', 'date_confirmed', 'p1'))   # dates still on
        self.assertIsNone(push_service.notify(self.conn, 'partner', 'new_match', 'w1'))          # no device: nothing queued

    def test_lock_screen_text_has_no_personal_data(self):
        for event, (choice, title, body, link) in push_service.EVENTS.items():
            text = title + ' ' + body
            self.assertTrue(link.startswith('dhashu://'), event)
            self.assertNotRegex(text, r'\d{3,}', event)                         # no numbers, amounts or phones
            self.assertNotRegex(text, r'\{|\}|%s|%\(', event)                      # nothing filled in from data
            self.assertLessEqual(len(body), 90, event)
            message = push_service.message(event, TOKEN)['message']
            self.assertEqual(set(message['data']), {'link', 'event'})
            self.assertEqual(message['android']['notification']['sound'], 'default')
            self.assertEqual(message['apns']['payload']['aps']['sound'], 'default')

    def test_sending_runs_on_the_worker_and_cleans_up_invalid_tokens(self):
        self.api('POST', '/push/devices', body={'token': TOKEN, 'platform': 'android'})
        push_service.notify(self.conn, 'owner', 'verification_done', 'v1'); self.conn.commit()
        fcm = FakeFcm()
        with mock.patch.object(push_service, '_post', side_effect=fcm):
            self.assertTrue(provider_jobs.work_one(self.conn, kinds=['push_send']))
        self.assertEqual(fcm.sent[0]['message']['token'], TOKEN)
        self.assertEqual(fcm.sent[0]['message']['data']['link'], 'dhashu://verify')
        # FCM says the token is no longer registered: the device row is deleted.
        push_service.notify(self.conn, 'owner', 'verification_attention', 'v2'); self.conn.commit()
        gone = FakeFcm(404, {'error': {'status': 'NOT_FOUND', 'details': [{'errorCode': 'UNREGISTERED'}]}})
        with mock.patch.object(push_service, '_post', side_effect=gone):
            provider_jobs.work_one(self.conn, kinds=['push_send'])
        self.assertIsNone(db.fetch_one(self.conn, 'PushDevice', user_id='owner'))

    def test_busy_fcm_is_retried_with_back_off(self):
        self.api('POST', '/push/devices', body={'token': TOKEN, 'platform': 'android'})
        job = push_service.notify(self.conn, 'owner', 'date_changed', 'p2'); self.conn.commit()
        with mock.patch.object(push_service, '_post', side_effect=FakeFcm(503)):
            provider_jobs.work_one(self.conn, kinds=['push_send'])
        row = dict(self.conn.execute('SELECT state, attempts, run_after FROM "ProviderJob" WHERE id=?', (job,)).fetchone())
        self.assertEqual(row['state'], 'queued')
        self.assertEqual(row['attempts'], 1)
        self.assertIsNotNone(db.fetch_one(self.conn, 'PushDevice', user_id='owner'))         # kept: not an invalid token

    # ── off quietly ──
    def test_push_is_off_quietly_without_or_with_invalid_settings(self):
        for value, reason in (('', 'not_configured'), ('{"type": "service_account"}', 'invalid_settings'), ('not json', 'invalid_settings')):
            with mock.patch.dict(os.environ, {'FIREBASE_SERVICE_ACCOUNT_JSON': value}):
                self.assertEqual(push_service.status()['reason'], reason)
                self.assertFalse(push_service.enabled())
                r = self.api('POST', '/push/devices', body={'token': TOKEN, 'platform': 'android'})
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.get_json()['data']['registered'], False)
                self.assertIsNone(push_service.notify(self.conn, 'owner', 'new_match', 'x'))
        self.assertNotIn('private_key', json.dumps(push_service.status()))

    def test_no_token_or_key_reaches_the_log(self):
        with self.assertLogs('dhashu.push', level='WARNING') as logs:
            with mock.patch.dict(os.environ, {'FIREBASE_SERVICE_ACCOUNT_JSON': ''}):
                push_service.log_startup()
            push_service._report('fcm_500')
        text = '\n'.join(logs.output)
        self.assertNotIn(TOKEN, text)
        self.assertNotIn('PRIVATE KEY', text)


if __name__ == '__main__':
    unittest.main()


class PushHookTests(_Week):
    """Each wired event queues its push for the right member, and a push never breaks the action."""
    def setUp(self):
        super().setUp()
        self.env = mock.patch.dict(os.environ, ON); self.env.start(); self.addCleanup(self.env.stop)
        self.calls = []
        self.notify = mock.patch.object(push_service, 'notify', side_effect=lambda conn, uid, event, ref='': self.calls.append((uid, event)) or 'job')
        self.notify.start(); self.addCleanup(self.notify.stop)

    def test_mutual_interest_tells_the_partner(self):
        a = self.match('owner', 'partner'); b = self.match('partner', 'owner')
        self.action('owner', a, 'interest')
        self.assertEqual(self.calls, [])
        self.action('partner', b, 'interest')
        self.assertIn(('owner', 'mutual_interest'), self.calls)

    def test_a_failing_push_never_breaks_the_action(self):
        self.notify.stop()
        with mock.patch.object(push_service, 'enabled', side_effect=RuntimeError('fcm down')):
            a = self.match('owner', 'partner'); b = self.match('partner', 'owner')
            self.action('owner', a, 'interest')
            self.assertEqual(self.action('partner', b, 'interest').status_code, 200)
        self.assertEqual(len(db.fetch_all(self.conn, 'LockIn')), 1)
        self.notify.start()

    def test_guru_renewal_reminder_once_per_paid_month_and_never_when_cancelled(self):
        import time as _t
        self.notify.stop()
        now = int(_t.time())
        push_service.register(self.conn, 'owner', TOKEN, 'android'); self.conn.commit()
        base = {'product': 'guru', 'scope_id': 'owner', 'reference_id': 'owner', 'mode': 'test', 'provider': billing_catalog.LEGACY_GATEWAY, 'amount': 19900,
                'currency': 'INR', 'price_json': '{}', 'payment_status': 'captured', 'refund_status': 'none', 'created_at': now, 'updated_at': now, 'expires_at': now}
        db.insert_row(self.conn, 'BillingPurchase', {**base, 'id': 'g1', 'user_id': 'owner', 'status': 'paid', 'paid_until': now + 86400})
        db.insert_row(self.conn, 'BillingPurchase', {**base, 'id': 'g2', 'user_id': 'partner', 'scope_id': 'partner', 'reference_id': 'partner', 'status': 'cancelled', 'paid_until': now + 86400})
        self.conn.commit()
        self.assertEqual(push_service.guru_renewal_reminders(self.conn, now), 1)
        self.assertEqual(push_service.guru_renewal_reminders(self.conn, now), 1)       # same job (deduplicated), not a second push
        jobs = self.conn.execute('SELECT COUNT(*) FROM "ProviderJob" WHERE kind=?', ('push_send',)).fetchone()[0]
        self.assertEqual(jobs, 1)
        self.notify.start()

    def test_partner_paid_is_queued_from_the_single_capture_path(self):
        import billing_service
        with mock.patch('pay_service.partner', return_value='partner'), mock.patch.object(billing_service, 'fee_satisfied', return_value=False):
            billing_service._push_partner_paid(self.conn, {'id': 'p1', 'user_id': 'owner', 'product': 'date_mechanics', 'reference_id': 'l1', 'scope_id': 'l1'})
            billing_service._push_partner_paid(self.conn, {'id': 'p2', 'user_id': 'owner', 'product': 'verification', 'reference_id': 'owner', 'scope_id': 'owner'})
        self.assertEqual(self.calls, [('partner', 'partner_paid_date')])


class DeletionRemovesPhonesTests(_Week):
    def test_asking_for_deletion_removes_every_phone_at_once(self):
        with mock.patch.dict(os.environ, ON):
            push_service.register(self.conn, 'owner', TOKEN, 'android'); self.conn.commit()
            import account_deletion
            account_deletion.request_deletion(self.conn, 'owner')
            self.assertEqual(push_service.devices(self.conn, 'owner'), [])
