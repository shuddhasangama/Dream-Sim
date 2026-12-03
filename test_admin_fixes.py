"""admin-fixes (owner walk-through, 2 Dec): Users search (name / id / phone with or without +91 /
email, safe input, never logged), member page plain values, waitlist invites (missing settings named,
no localhost link when deployed, duplicates grouped, test entries marked), payment receipts in the
admin, Marketing website registrations, and the full-name blind index. Providers are never called:
the Razorpay test double refuses any call, and no SMS is sent."""
import json
import logging
import os
import time
import uuid
from unittest.mock import patch

from cryptography.fernet import Fernet

import db
import member_crypto
import pay_service
import test_admin_dashboard
import test_admin_payments
import verified_identity
import waitlist_invites
import waitlist_service
from admin_dashboard import reports

_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})
_Pay = type('_Pay', (test_admin_payments.AdminPaymentsTests,),
            {k: None for k in dir(test_admin_payments.AdminPaymentsTests) if k.startswith('test_')})

INDEX_KEY = 'admin-fixes-test-blind-index-key-0123456789'
CRYPTO = {'DHASHU_BLIND_INDEX_KEY': INDEX_KEY, 'DHASHU_FIELD_ENCRYPTION': '1', 'DHASHU_DATA_ENCRYPTION_KEY': Fernet.generate_key().decode()}
WAIT_KEYS = {'DHASHU_WAITLIST_ENABLED': '1', 'WAITLIST_ENCRYPTION_KEY': Fernet.generate_key().decode(), 'WAITLIST_HASH_KEY': 'admin-fixes-waitlist-hash-key-0123456789'}
ENTRY = {'name': 'Asha Rao', 'email': 'asha.rao@example.com', 'market_id': 'IN-BLR', 'gender': 'A woman', 'age_band': '25–29',
         'neighbourhoods': ['indiranagar'], 'answers': {}, 'consent': True, 'consent_version': waitlist_service.CONSENT_VERSION}


class SearchTests(_Admin):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, CRYPTO); env.start(); self.addCleanup(env.stop)
        # An encrypted phone (only its blind index can match), a plain email and a verified full name.
        db.insert_row(self.conn, 'User', {'id': 'su_asha77', 'journey_state': 'onboarding', 'bgv_status': 'declared', 'stats_json': json.dumps({'signup_version': 3, 'city': 'Bangalore'})})
        db.insert_row(self.conn, 'Account', {'id': 'asu', 'user_id': 'su_asha77', 'phone': '+919876543210', 'email': 'Asha.Member@Example.com',
                                             'auth_enabled': 1, 'verified_phone': 1, 'created_at': str(self.now)})
        self.conn.commit()
        stored = self.conn.execute('SELECT phone, phone_index FROM "Account" WHERE user_id = ?', ('su_asha77',)).fetchone()
        self.assertTrue(member_crypto.is_sealed(stored['phone']))          # really encrypted: no plain digits to match
        self.assertIsNotNone(stored['phone_index'])
        verified_identity.set_name_index(self.conn, 'su_asha77', 'Asha  K. Rao'); self.conn.commit()

    def search(self, q, **extra):
        return self.client.post('/api/search/users', json={'q': q, **extra}, headers={'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()})

    def ids(self, q, **extra):
        r = self.search(q, **extra)
        self.assertEqual(r.status_code, 200, (q, r.get_json()))
        return [row['user_id'] for row in r.get_json()['rows']]

    def test_finds_by_name_id_phone_and_email(self):
        self.login()
        for q in ('asha k rao', 'ASHA K. RAO', '  Asha   K.  Rao '):           # full verified name, any case and spacing
            self.assertEqual(self.ids(q), ['su_asha77'], q)
        self.assertEqual(self.ids('Rao'), [])                                 # a part of a name cannot match a blind index
        self.assertEqual(self.ids('asha77'), ['su_asha77'])                   # part of the member id
        self.assertEqual(self.ids('SU_ASHA77'), ['su_asha77'])
        for q in ('9876543210', '+919876543210', '919876543210', '+91 98765 43210', '98765-43210'):
            self.assertEqual(self.ids(q), ['su_asha77'], q)                    # with or without +91, encrypted phone
        self.assertEqual(self.ids('9000000001'), ['u1'])                      # a plain (older) phone, without +91
        self.assertEqual(self.ids('asha.member@example.com'), ['su_asha77'])  # email, any case
        self.assertEqual(self.ids('MEMBER@EXAMPLE'), ['su_asha77'])           # part of an email
        result = self.search('nobody-here').get_json()
        self.assertEqual((result['rows'], result['searched']), ([], True))
        everyone = self.search('').get_json()
        self.assertEqual(({r['user_id'] for r in everyone['rows']}, everyone['searched']), ({'u1', 'u2', 'su_asha77'}, False))

    def test_search_keeps_the_list_filter_and_sort(self):
        self.login()
        self.assertEqual(self.ids('9000000002'), ['u2'])
        self.assertEqual(self.ids('9000000002', filter='enabled'), [])        # u2 has login disabled
        self.assertEqual(self.ids('', filter='enabled', sort='account'), ['su_asha77', 'u1'])
        self.assertEqual(self.search('u', sort='nonsense').status_code, 400)
        self.assertEqual(self.search('u', filter='nonsense').status_code, 400)

    def test_injection_like_text_is_safe(self):
        self.login()
        for q in ("' OR 1=1 --", '%', '%%', "%' --", '"; DROP TABLE "Account"; --', "') UNION SELECT password_hash FROM \"Account\" --", '\\', '_%_'):
            self.assertEqual(self.ids(q), [], q)
        self.assertEqual(self.ids('su_'), ['su_asha77'])                     # '_' is a literal underscore, not a wildcard
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM "Account"').fetchone()[0], 3)
        self.assertEqual(self.search('x' * 129).status_code, 400)
        self.assertEqual(self.search('a\x00b').status_code, 400)
        self.assertEqual(self.search('a\nb').status_code, 400)
        self.assertEqual(self.search(['list']).status_code, 400)
        self.assertEqual(self.client.post('/api/search/users', json={'q': 'u1', 'extra': 1}, headers={'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}).status_code, 400)

    def test_only_signed_in_admins_with_users_access_can_search(self):
        self.assertEqual(self.client.post('/api/search/users', json={'q': 'u1'}, headers={'Origin': 'http://localhost'}).status_code, 401)
        self.login(role='marketing')
        self.assertEqual(self.search('u1').status_code, 403)

    def test_search_text_is_never_logged_or_audited(self):
        self.login()
        texts = ('9876543210', 'asha.member@example.com', 'Asha K Rao')
        with self.assertLogs(level=logging.DEBUG) as captured:
            logging.getLogger('admin-fixes-test').debug('marker')
            for q in texts:
                self.search(q)
        logged = '\n'.join(captured.output)
        audit = json.dumps([dict(r) for r in self.conn.execute('SELECT * FROM "AdminAudit"').fetchall()])
        for q in texts + ('98765',):
            self.assertNotIn(q.lower(), logged.lower())
            self.assertNotIn(q.lower(), audit.lower())
        self.assertIn('report_search', audit)                                 # that a search happened is recorded

    def test_name_search_without_the_key_finds_nothing_and_never_fails(self):
        self.login()
        with patch.dict(os.environ, {'DHASHU_BLIND_INDEX_KEY': ''}):
            self.assertEqual(self.ids('Asha K Rao'), [])

    def test_member_summary_uses_plain_values(self):
        self.login()
        r = self.client.post('/api/user-summary', json={'user_id': 'u1'}, headers={'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()})
        account = r.get_json()['account'][0]
        self.assertIs(account['auth_enabled'], True)                         # Yes/No on the page, never 1
        self.assertIs(account['locked'], False)


class EveryReportOpensTests(_Admin):
    def test_every_report_page_answers(self):
        # Regression guard (admin-fixes): the report route's branch chain broke once while adding Marketing
        # registrations; every page and its usual filters must answer 200.
        self.login()
        for path in ('overview', 'users', 'users?filter=enabled', 'users?sort=account', 'sessions', 'sessions?status=Revoked', 'checks', 'marketing',
                     'marketing?page=2', 'audit', 'activities', 'markets', 'payments', 'resets', 'signzy', 'guru', 'problems', 'providers'):
            r = self.client.get('/api/reports/' + path)
            self.assertEqual(r.status_code, 200, (path, r.get_json()))

class LoginPageTests(_Admin):
    """admin-fixes item 10: the Golden thread sign-in page keeps every security rule; only the words improve."""
    def test_page_keeps_the_security_attributes_and_makes_no_outside_request(self):
        page = self.client.get('/').get_data(as_text=True)
        for needle in ('id="email" name="email" type="email" autocomplete="username"', 'type="password" autocomplete="current-password"',
                       'autocomplete="one-time-code"', 'pattern="[0-9]{6}"', 'aria-label="Show password"', 'Administrator sign in',
                       'Two paths. One <em>thread.</em>', 'Access is provisioned privately. Member app logins do not grant access.'):
            self.assertIn(needle, page)
        self.assertNotIn('value="office@', page)                                        # no built-in email
        css = open('admin_dashboard/static/dashboard.css', encoding='utf-8').read()
        for text in (page, css):
            self.assertNotRegex(text, r'https?://(?!www\.w3\.org)')                    # no outside fonts, scripts or images
            self.assertNotIn('style="', text)                                            # nothing the strict CSP would block
        self.assertIn("url('/static/fonts/newsreader-variable.ttf')", css)
        self.assertEqual(self.client.get('/static/fonts/newsreader-variable.ttf').status_code, 200)
        self.assertIn("style-src 'self'", self.client.get('/').headers['Content-Security-Policy'])

    def test_wrong_details_are_generic_and_a_lockout_says_how_long(self):
        wrong = self.client.post('/api/login', json={'email': 'office@shuddhasangama.org', 'password': 'wrong', 'code': '000000'}, headers={'Origin': 'http://localhost'})
        # dec3 (owner, 3 Dec; wording deliberately changed): one message for any wrong part.
        self.assertEqual((wrong.status_code, wrong.get_json()['error']), (401, 'Email, password or code is incorrect.'))
        unknown = self.client.post('/api/login', json={'email': 'nobody@example.com', 'password': 'wrong', 'code': '000000'}, headers={'Origin': 'http://localhost'})
        self.assertEqual(unknown.get_json()['error'], wrong.get_json()['error'])            # never says which part was wrong
        for _ in range(12):
            r = self.client.post('/api/login', json={'email': 'nobody@example.com', 'password': 'bad', 'code': '000000'}, headers={'Origin': 'http://localhost'})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.get_json()['error'], 'Too many attempts. Try again in 15 minutes.')   # dec3 wording
        self.assertEqual(r.get_json()['retry_after_minutes'], 15)

class NameIndexTests(_Admin):
    def test_confirmed_identity_writes_the_index_and_the_backfill_fills_older_members(self):
        with patch.dict(os.environ, {'DHASHU_BLIND_INDEX_KEY': INDEX_KEY}):
            user = db.fetch_one(self.conn, 'User', id='u1')
            with patch.object(db, 'insert_row'):
                verified_identity.apply(self.conn, 'u1', 'sid', {'name': 'Ravi Kumar', 'age': 30}, 'preproduction')
            self.assertEqual(self.conn.execute('SELECT name_index FROM "Account" WHERE user_id=?', ('u1',)).fetchone()[0], member_crypto.name_index('ravi kumar'))
            self.assertNotIn('Ravi', json.dumps(dict(self.conn.execute('SELECT * FROM "Account" WHERE user_id=?', ('u1',)).fetchone())))
            import importlib.util, pathlib
            spec = importlib.util.spec_from_file_location('backfill', pathlib.Path('tools/backfill_name_index.py'))
            tool = importlib.util.module_from_spec(spec); spec.loader.exec_module(tool)
            self.conn.execute('UPDATE "Account" SET name_index = NULL'); self.conn.commit()
            lines = []
            with patch.object(verified_identity, 'owner_identity', side_effect=lambda conn, uid: {'name': 'Ravi Kumar'} if uid == 'u1' else None):
                dry = tool.run(self.conn, apply=False, out=lines.append)
                done = tool.run(self.conn, apply=True, out=lines.append)
                again = tool.run(self.conn, apply=True, out=lines.append)
            self.assertEqual((dry['missing'], dry['filled']), (1, 0))
            self.assertEqual((done['missing'], done['filled']), (1, 1))
            self.assertEqual(again['missing'], 0)                                # idempotent
            self.assertNotIn('Ravi', '\n'.join(lines))                            # counts only
            self.assertIsNotNone(user)


class WaitlistTests(_Admin):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, WAIT_KEYS); env.start(); self.addCleanup(env.stop)

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def add(self, **change):
        waitlist_service.submit(self.conn, dict(ENTRY, **change))
        email = change.get('email', ENTRY['email'])
        return self.conn.execute('SELECT id FROM "WaitlistEntry" WHERE contact_hash = ?', (waitlist_service.digest('email:' + email),)).fetchone()['id']

    def test_new_invite_and_invited_status_show_at_once(self):
        entry = self.add(); self.login()
        made = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers()).get_json()
        report = self.client.get('/api/reports/waitlist').get_json()
        self.assertEqual([(i['invite_id'], i['status']) for i in report['invites']], [(made['invite_id'], 'pending')])
        self.assertEqual(report['entries'][0]['status'], 'invited')
        self.assertEqual((made['entry_id'], made['link_problem']), (entry, None))     # locally the link is still made
        self.assertEqual(report['missing_settings'], [])

    def test_missing_key_is_named_in_plain_words(self):
        entry = self.add(); self.login()
        with patch.dict(os.environ, {'WAITLIST_HASH_KEY': ''}):
            report = self.client.get('/api/reports/waitlist').get_json()
            self.assertEqual([m['setting'] for m in report['missing_settings']], ['WAITLIST_HASH_KEY'])
            r = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers())
        self.assertEqual(r.status_code, 503)
        self.assertIn('Set WAITLIST_HASH_KEY on dhashu-admin', r.get_json()['error'])
        self.assertNotIn("'WAITLIST_HASH_KEY'", r.get_data(as_text=True))
        os.environ.pop('WAITLIST_HASH_KEY')
        r = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers())   # unset entirely
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("'WAITLIST_HASH_KEY'", r.get_data(as_text=True))
        self.assertIsNone(self.conn.execute('SELECT 1 FROM "WaitlistInvite"').fetchone())

    def test_a_raw_key_error_from_any_owner_action_is_a_plain_sentence(self):
        self.login()
        import member_lock
        with patch.object(member_lock, 'lock', side_effect=KeyError('MEMBER_LOCK_SETTING')):
            r = self.client.post('/api/members/lock', json={'user_id': 'u1', 'reason': 'A long enough reason here'}, headers=self.headers())
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json()['error'], 'Set MEMBER_LOCK_SETTING on dhashu-admin. This setting is missing, so this action cannot run yet.')

    def test_deployed_admin_never_shows_a_localhost_or_http_link(self):
        entry = self.add(); self.login()
        for origin in ('', 'http://app.example.org', 'https://localhost', 'https://127.0.0.1:8000'):
            with patch.dict(os.environ, {'RAILWAY_ENVIRONMENT': 'production', 'AUTH_PUBLIC_ORIGIN': origin}):
                made = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers()).get_json()
                self.assertIsNone(made['link'], origin)
                self.assertIn('Set AUTH_PUBLIC_ORIGIN on dhashu-admin', made['link_problem'])
                self.assertTrue(made['code'])                                     # the code is still shown once
                self.assertIn('AUTH_PUBLIC_ORIGIN', self.client.get('/api/reports/waitlist').get_json()['link_problem'])
        with patch.dict(os.environ, {'RAILWAY_ENVIRONMENT': 'production', 'AUTH_PUBLIC_ORIGIN': 'https://app.example.org'}):
            made = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers()).get_json()
            self.assertTrue(made['link'].startswith('https://app.example.org/invite/'))
        with patch.dict(os.environ, {'RAILWAY_ENVIRONMENT': 'production', 'AUTH_PUBLIC_ORIGIN': '', 'DHASHU_WAITLIST_INVITES_SEND': '1',
                                     'MSG91_AUTH_KEY': 'k' * 20, 'MSG91_INVITE_TEMPLATE_ID': 'a' * 24}), \
                patch('urllib.request.urlopen', side_effect=AssertionError('no SMS may be sent')):
            r = self.client.post('/api/waitlist/invites', json={'entry_id': entry, 'phone': '+919812345678'}, headers=self.headers())
            self.assertEqual(r.status_code, 400)                                  # never text a wrong link

    def test_duplicates_show_once_and_the_smoke_test_entry_is_last_and_marked(self):
        first = self.add()
        # The same person again with a different stored hash (e.g. an older hash key): kept, shown once.
        payload = waitlist_service.cipher().encrypt(json.dumps(dict(ENTRY, email='Asha.Rao@Example.com', name='asha  rao')).encode()).decode()
        db.insert_row(self.conn, 'WaitlistEntry', {'id': 'dup-row', 'contact_hash': 'older-hash', 'market_id': 'IN-BLR', 'status': 'waiting',
                                                   'contact_verified': 0, 'protected_data': payload, 'created_at': '2099-01-01T00:00:00+00:00'})
        self.add(email='smoke@example.invalid', name='Deploy Smoke', source='deployment-smoke-test')
        other = self.add(email='ravi@example.com', name='Ravi')
        self.login()
        entries = self.client.get('/api/reports/waitlist').get_json()['entries']
        self.assertEqual([(e['registrations'], e['test_entry']) for e in entries], [(2, False), (1, False), (1, True)])
        self.assertEqual((entries[0]['entry_id'], sorted(entries[0]['entry_ids'])), (first, sorted([first, 'dup-row'])))
        self.assertEqual(entries[1]['entry_id'], other)
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM "WaitlistEntry"').fetchone()[0], 4)   # nothing deleted

    def test_marketing_shows_website_registrations_without_test_entries(self):
        self.add(); self.add(email='ravi@example.com', name='Ravi'); self.add(email='smoke@example.invalid', source='deployment-smoke-test')
        self.login()
        w = self.client.get('/api/reports/marketing').get_json()['waitlist']
        self.assertEqual((w['registrations'], w['test_entries']), (2, 1))
        self.assertEqual(sum(c['registrations'] for c in w['by_city']), 2)
        self.assertEqual(sum(d['registrations'] for d in w['by_day']), 2)
        text = json.dumps(w)
        for private in ('asha', 'ravi', 'example.com'):
            self.assertNotIn(private, text.lower())
        with patch.dict(os.environ, {'WAITLIST_ENCRYPTION_KEY': ''}):
            self.assertIn('Set WAITLIST_ENCRYPTION_KEY', self.client.get('/api/reports/marketing').get_json()['waitlist']['unavailable'])
        self.assertNotIn('waitlist', self.client.get('/api/reports/marketing?page=2').get_json())


class ReceiptTests(_Pay):
    def test_admin_sees_the_members_receipt_masked_and_audited(self):
        self.login()
        pay = {p['product']: p for p in self.client.get('/api/reports/payments').get_json()['payments']}['verification']
        self.assertEqual((pay['receipt'], pay['receipt_number']), (True, 'DS-' + ('p' * 10).upper()))
        self.assertEqual(pay['payment_reference'], 'pay_…' + 'pppppppppp'[-4:])
        self.assertIsNotNone(pay['paid_at'])
        self.assertIsNone(pay['refund_note'])
        r = self.client.get('/api/payments/receipt/' + 'p' * 32)
        self.assertEqual(r.status_code, 200)
        receipt = r.get_json()
        member = pay_service.receipt(self.conn, 'u1', 'p' * 32)                 # the member's own receipt (Settings > Payments)
        self.assertEqual(receipt['receipt_number'], member['receipt_number'])
        self.assertEqual((receipt['amount'], receipt['label'], receipt['paid_at']), (member['amount'], member['label'], member['paid_at']))
        self.assertNotIn('pay_pppppppppp', r.get_data(as_text=True))           # masked: never the full payment id
        self.assertIn('payment_receipt_view', self.actions())
        self.assertEqual(self.client.get('/api/payments/receipt/nope').status_code, 404)
        self.assertEqual(self.client.get('/api/payments/receipt/' + 'x' * 65).status_code, 400)

    def test_member_sees_a_receipt_for_a_payment_made_in_signup(self):
        history = pay_service.history(self.conn, 'u1')['payments']
        self.assertTrue({p['product']: p['receipt'] for p in history}['verification'])

    def test_why_a_paid_payment_cannot_be_refunded_is_said(self):
        self.login()
        pay = {p['product']: p for p in self.client.get('/api/reports/payments').get_json()['payments']}
        self.assertIn('Guru subscriptions are cancelled', pay['guru']['refund_note'])
        with patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live'}):
            import admin_payments
            rows = {p['product']: p for p in admin_payments.listing(self.conn)['payments']}
        self.assertFalse(rows['verification']['can_refund'])
        self.assertIn('Paid in test mode; billing is now in live mode', rows['verification']['refund_note'])

    def test_receipt_is_owner_only(self):
        for role in ('support', 'marketing'):
            self.login(role=role)
            self.assertEqual(self.client.get('/api/payments/receipt/' + 'p' * 32).status_code, 403)
        self.assertNotIn('payment_receipt_view', self.actions())



class GuruTesterAdminTests(_Admin):
    def test_guru_page_counts_testers_in_test_mode_and_the_member_page_says_so(self):
        self.login()
        with patch.dict(os.environ, {'DHASHU_GURU_TESTERS': 'u1, bad id!', 'DHASHU_BILLING_MODE': 'test'}):
            self.assertEqual(self.client.get('/api/reports/guru').get_json()['guru_testers'], 1)
            self.assertEqual(self.client.get('/api/members/u1').get_json()['account']['guru'], 'Tester access (test mode)')
            self.assertIsNone(self.client.get('/api/members/u2').get_json()['account']['guru'])
        with patch.dict(os.environ, {'DHASHU_GURU_TESTERS': 'u1', 'DHASHU_BILLING_MODE': 'live'}):
            self.assertEqual(self.client.get('/api/reports/guru').get_json()['guru_testers'], 0)      # ignored in live
            self.assertIsNone(self.client.get('/api/members/u1').get_json()['account']['guru'])


if __name__ == '__main__':
    import unittest
    unittest.main()
