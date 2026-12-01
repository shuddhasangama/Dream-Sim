"""prd-waitlist: invite codes per waitlist entry and city, single use, expiring, hashed;
owner-only audited admin view; SMS only when switched on; signup redeems the code;
rate limited; never reveals whether a contact is on the waitlist."""
import unittest
import io
import json
import os
import time
from unittest import mock

from cryptography.fernet import Fernet

import db
import test_admin_dashboard
import test_self_signup
import waitlist_invites as invites
import waitlist_service as service
from api_contract import ApiError

KEYS = {'DHASHU_WAITLIST_ENABLED': '1', 'WAITLIST_ENCRYPTION_KEY': Fernet.generate_key().decode(),
        'WAITLIST_HASH_KEY': 'test-only-secret-at-least-32-characters'}
SEND_ON = {'DHASHU_WAITLIST_INVITES_SEND': '1', 'MSG91_AUTH_KEY': 'k' * 20, 'MSG91_INVITE_TEMPLATE_ID': 'a' * 24}
ENTRY = {'email': 'invitee@example.invalid', 'name': 'Private Name', 'market_id': 'IN-BLR', 'gender': 'A woman',
         'age_band': '25–29', 'neighbourhoods': ['indiranagar'], 'answers': {}, 'consent': True,
         'consent_version': service.CONSENT_VERSION}

_Signup = type('_Signup', (test_self_signup.SelfSignupTests,),
               {k: None for k in dir(test_self_signup.SelfSignupTests) if k.startswith('test_')})
_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})


def add_entry(conn, email='invitee@example.invalid'):
    service.submit(conn, dict(ENTRY, email=email))
    return conn.execute('SELECT id FROM "WaitlistEntry" WHERE contact_hash = ?', (service.digest('email:' + email),)).fetchone()['id']


class InviteServiceTests(_Signup):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, KEYS)
        p.start()
        self.addCleanup(p.stop)
        self.entry = add_entry(self.conn)

    def test_code_is_hashed_single_use_and_tied_to_entry_and_city(self):
        made = invites.create(self.conn, self.entry, 'owner-1')
        code = made['code']
        self.assertRegex(code, r'^[A-Z2-9]{5}-[A-Z2-9]{5}$')
        self.assertTrue(made['link'].endswith('/invite/' + code))
        row = dict(self.conn.execute('SELECT * FROM "WaitlistInvite"').fetchone())
        self.assertNotIn(code.replace('-', ''), json.dumps(row))
        self.assertEqual(row['code_hash'], service.digest('invite:' + code.replace('-', '')))
        self.assertEqual((row['entry_id'], row['market_id'], row['status']), (self.entry, 'IN-BLR', 'pending'))
        self.assertEqual(db.fetch_one(self.conn, 'WaitlistEntry', id=self.entry)['status'], 'invited')
        # full-journey (admin fix 3; behaviour deliberately changed): one display name per city, Bangalore (Bengaluru is an alias).
        self.assertEqual(invites.check(self.conn, code.lower())['city'], 'Bangalore')   # typed in any case
        uid, _ = self.signup()
        self.assertEqual(invites.redeem(self.conn, code, uid)['linked'], True)
        entry = db.fetch_one(self.conn, 'WaitlistEntry', id=self.entry)
        self.assertEqual((entry['user_id'], entry['status']), (uid, 'accepted'))
        with self.assertRaises(ApiError):
            invites.redeem(self.conn, code, uid)                      # single use
        with self.assertRaises(ApiError):
            invites.check(self.conn, code)
        actions = [r['action'] for r in self.conn.execute('SELECT action FROM "WaitlistAudit"').fetchall()]
        self.assertIn('invite:create', actions)
        self.assertIn('invite:used', actions)

    def test_expiry_setting_default_30_days_and_bounds(self):
        now = int(time.time())
        made = invites.create(self.conn, self.entry, 'owner-1', now=now)
        self.assertEqual(made['expires_at'], now + 30 * 86400)
        for value, days in (('7', 7), ('0', 1), ('999', 365), ('junk', 30)):
            with mock.patch.dict(os.environ, {'DHASHU_WAITLIST_INVITE_DAYS': value}):
                self.assertEqual(invites.invite_days(), days)
        # Past its expiry the code is refused and shown as expired.
        with mock.patch.object(invites.time, 'time', return_value=now + 31 * 86400):
            with self.assertRaises(ApiError):
                invites.check(self.conn, made['code'])
            self.assertEqual(invites.listing(self.conn)[0]['status'], 'expired')

    def test_a_new_invite_retires_the_old_one(self):
        first = invites.create(self.conn, self.entry, 'owner-1')
        second = invites.create(self.conn, self.entry, 'owner-1')
        with self.assertRaises(ApiError):
            invites.check(self.conn, first['code'])
        self.assertTrue(invites.check(self.conn, second['code'])['valid'])
        self.assertEqual(sorted(i['status'] for i in invites.listing(self.conn)), ['pending', 'revoked'])

    def test_invalid_answers_never_reveal_a_contact(self):
        made = invites.create(self.conn, self.entry, 'owner-1')
        answers = set()
        for code in ('', 'ABCDE-2345', 'ZZZZZ-ZZZZZ', 'invitee@example.invalid', '+919000000001'):
            with self.assertRaises(ApiError) as caught:
                invites.check(self.conn, code)
            answers.add((caught.exception.code, caught.exception.message, caught.exception.status))
        self.assertEqual(answers, {('invite_invalid', invites.INVALID, 404)})
        self.assertNotIn('invitee', json.dumps(invites.check(self.conn, made['code'])))

    def test_one_waitlist_entry_per_account(self):
        uid, _ = self.signup()
        invites.redeem(self.conn, invites.create(self.conn, self.entry, 'o')['code'], uid)
        other = add_entry(self.conn, 'second@example.invalid')
        with self.assertRaises(ApiError):
            invites.redeem(self.conn, invites.create(self.conn, other, 'o')['code'], uid)
        with self.assertRaises(ValueError):
            invites.create(self.conn, self.entry, 'o')                # already joined

    def test_sms_only_when_switched_on_and_phone_never_stored(self):
        with self.assertRaises(ValueError):                            # off by default
            invites.create_and_send(self.conn, self.entry, 'o', '+919812345678')
        with mock.patch.dict(os.environ, SEND_ON):
            self.assertTrue(invites.sending_enabled())
            with self.assertRaises(ValueError):
                invites.create_and_send(self.conn, self.entry, 'o', '12345')
            sent = {}

            def fake_open(request, timeout):
                sent['url'], sent['body'], sent['key'] = request.full_url, json.loads(request.data), request.headers.get('Authkey')
                return io.BytesIO(b'{"type":"success"}')
            with mock.patch.object(invites.urllib.request, 'urlopen', side_effect=fake_open):
                made = invites.create_and_send(self.conn, self.entry, 'o', '+91 98123 45678')
        self.assertEqual(made['status'], 'sent')
        self.assertEqual(sent['url'], 'https://control.msg91.com/api/v5/flow')
        self.assertEqual(sent['body']['template_id'], 'a' * 24)
        self.assertEqual(sent['body']['recipients'][0]['mobiles'], '919812345678')
        self.assertEqual(sent['body']['recipients'][0]['code'], made['code'])
        dump = json.dumps([dict(r) for r in self.conn.execute('SELECT * FROM "WaitlistInvite"').fetchall()]
                          + [dict(r) for r in self.conn.execute('SELECT * FROM "WaitlistAudit"').fetchall()])
        self.assertNotIn('9812345678', dump)
        self.assertEqual(invites.listing(self.conn)[0]['status'], 'sent')

    def test_sms_failure_keeps_the_link(self):
        with mock.patch.dict(os.environ, SEND_ON), \
                mock.patch.object(invites.urllib.request, 'urlopen', side_effect=OSError('down')):
            with self.assertRaises(ApiError) as caught:
                invites.create_and_send(self.conn, self.entry, 'o', '+919812345678')
        self.assertEqual(caught.exception.code, 'invite_send_failed')
        self.assertEqual(invites.listing(self.conn)[0]['status'], 'pending')

    def test_api_check_is_public_and_redeem_needs_sign_in_and_keeps_signup_rules(self):
        made = invites.create(self.conn, self.entry, 'owner-1')
        r = self.client.post('/api/v1/invites/check', json={'code': made['code']})
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(r.json['data'], {'valid': True, 'city': 'Bangalore', 'expires_at': r.json['data']['expires_at']})   # one display name (admin fix 3)
        self.assertEqual(self.client.post('/api/v1/invites/check', json={'code': 'nope'}).json['error']['code'], 'invite_invalid')
        # Not signed in: refused (cross-site guard first, then sign-in), and the code stays usable.
        self.assertIn(self.client.post('/api/v1/invites/redeem', json={'code': made['code']}).status_code, (401, 403))
        self.assertEqual(self.client.post('/api/v1/invites/redeem', json={'code': made['code']}, headers={'Origin': 'https://localhost'}).status_code, 401)
        uid, h = self.signup()
        r = self.client.post('/api/v1/invites/redeem', headers=h, json={'code': made['code']})
        self.assertEqual(r.status_code, 200, r.json)
        # Signup itself is unchanged: Stats still need age, sex and city.
        body = self.stats()
        body['city'] = ''
        self.assertEqual(self.client.put('/api/v1/signup/stats', headers=h, json=body).status_code, 400)
        self.assertEqual(self.client.put('/api/v1/signup/stats', headers=h, json=self.stats()).status_code, 200)

    def test_check_and_redeem_are_rate_limited(self):
        for _ in range(10):
            self.client.post('/api/v1/invites/check', json={'code': 'ZZZZZ-ZZZZZ'})
        r = self.client.post('/api/v1/invites/check', json={'code': invites.create(self.conn, self.entry, 'o')['code']})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json['error']['code'], 'rate_limited')

    def test_landing_page_shows_the_code_only(self):
        page = self.client.get('/invite/abcde-23456')
        self.assertEqual(page.status_code, 200)
        self.assertIn('data-invite-code>ABCDE-23456<', page.get_data(as_text=True))
        self.assertNotIn('data-invite-code', self.client.get('/invite/%3Cscript%3E').get_data(as_text=True))


class InviteAdminTests(_Admin):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, KEYS)
        p.start()
        self.addCleanup(p.stop)
        self.entry = add_entry(self.conn)

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def test_owner_creates_sees_status_and_every_step_is_audited(self):
        self.login()
        report = self.client.get('/api/reports/waitlist').get_json()
        # full-journey (admin fix 4; deliberately changed): who they are, masked: first name + last initial and the masked email.
        self.assertEqual(report['entries'][0]['contact'], 'Private N. · in•••@example.invalid')
        self.assertNotIn('invitee@example.invalid', json.dumps(report))
        self.assertFalse(report['can_send'])
        self.assertEqual(report['invite_days'], 30)
        made = self.client.post('/api/waitlist/invites', json={'entry_id': self.entry}, headers=self.headers()).get_json()
        self.assertEqual(made['status'], 'pending')
        self.assertIn('/invite/', made['link'])
        listed = self.client.get('/api/reports/waitlist').get_json()['invites']
        self.assertEqual([i['status'] for i in listed], ['pending'])
        self.assertNotIn(made['code'], json.dumps(listed))            # the code is shown once only
        r = self.client.post('/api/waitlist/invites/sent', json={'invite_id': made['invite_id']}, headers=self.headers())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get('/api/reports/waitlist').get_json()['invites'][0]['status'], 'sent')
        # Sending by SMS while switched off is refused with a plain reason.
        r = self.client.post('/api/waitlist/invites', json={'entry_id': self.entry, 'phone': '+919812345678'}, headers=self.headers())
        self.assertEqual(r.status_code, 400)
        actions = {r['action'] for r in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()}
        self.assertTrue({'report_view', 'waitlist_invite_pending', 'waitlist_invite_marked_sent'} <= actions)

    def test_other_roles_are_refused(self):
        self.login()
        headers = self.headers()
        for role in ('support', 'marketing'):
            self.conn.execute('UPDATE "AdminIdentity" SET role = ?', (role,))
            self.conn.commit()
            self.assertEqual(self.client.get('/api/reports/waitlist').status_code, 403, role)
            r = self.client.post('/api/waitlist/invites', json={'entry_id': self.entry}, headers=headers)
            self.assertEqual(r.status_code, 403, role)
        self.assertIsNone(self.conn.execute('SELECT 1 FROM "WaitlistInvite"').fetchone())


class CityDisplayTests(unittest.TestCase):
    """full-journey (admin fix 3): one canonical city everywhere; both spellings accepted on input."""
    def test_aliases_show_one_name_and_one_code(self):
        import launch_cities
        for value in ('Bengaluru', 'bangalore', ' BLR ', 'Bangalore'):
            self.assertEqual(launch_cities.display(value), 'Bangalore')
            self.assertEqual(launch_cities.code(value), 'BLR')
        self.assertEqual(launch_cities.display('Atlantis'), 'Atlantis')        # unknown: shown as it is
        self.assertIsNone(launch_cities.code('Atlantis'))
