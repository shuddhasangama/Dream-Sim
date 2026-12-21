"""payments-verify A5/B6: Admin › Payments and "Reset this step". Owner only; every view and
action audited; opaque member ids; never card data, keys or provider text; refunds are full,
reasoned and once only (the fake PayU never touches the network). One price resolver feeds
the price list and the payment-link dropdown; a legacy gateway's rows stay listed, labelled."""
import json
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import billing_catalog
import billing_payu
import db
import test_admin_dashboard

_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})
ENV = {'DHASHU_BILLING_MODE': 'test', 'DHASHU_PAYMENT_BYPASS': '0', 'PAYU_TEST_MERCHANT_KEY': 'synthkey1',
       'PAYU_TEST_MERCHANT_SALT': 'key-secret-NEVER-SHOWN'}


class AdminPaymentsTests(_Admin):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.refunds = []

        def call(client, command, *variables):
            if command == 'cancel_refund_transaction':
                self.refunds.append((variables[0], variables[2]))
                return {'status': 1, 'msg': 'Refund Request Queued', 'request_id': 'R' + uuid.uuid4().hex[:12]}
            raise AssertionError('unexpected provider call ' + command)
        p = patch.object(billing_payu.PayU, 'call', call); p.start(); self.addCleanup(p.stop)
        now = int(time.time())
        for pid, product, amount in (('p' * 32, 'verification', 199900), ('g' * 32, 'guru', 19900)):
            db.insert_row(self.conn, 'BillingPurchase', {'id': pid, 'user_id': 'u1', 'product': product, 'scope_id': 'u1', 'reference_id': 'u1',
                          'mode': 'test', 'provider': 'payu' if product != 'guru' else billing_catalog.LEGACY_GATEWAY, 'amount': amount, 'currency': 'INR', 'price_json': json.dumps({'label': product, 'recurring': product == 'guru', 'catalog_amount': amount, 'version': 'v'}),
                          'status': 'paid', 'payment_status': 'captured', 'refund_status': 'none', 'provider_id': ('ds' if product != 'guru' else 'sub_') + pid[:10],
                          'payment_id': '4123456789' + str(len(product)), 'paid_until': now + 86400 if product == 'guru' else None, 'subscription_status': 'active' if product == 'guru' else None,
                          'created_at': now, 'updated_at': now, 'expires_at': now + 900})
            db.insert_row(self.conn, 'BillingEntitlement', {'id': pid, 'purchase_id': pid, 'user_id': 'u1', 'product': product, 'scope_id': 'u1', 'mode': 'test', 'active': 1, 'expires_at': None})

    def post(self, path, body):
        return self.client.post(path, json=body, headers={'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()})

    def actions(self):
        return [r['action'] for r in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()]

    def test_owner_lists_filters_and_refunds_once_with_a_reason(self):
        self.login()
        r = self.client.get('/api/reports/payments')
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertTrue(data['test_mode'])
        self.assertEqual({p['product'] for p in data['payments']}, {'verification', 'guru'})
        text = r.get_data(as_text=True)
        for secret in ('key-secret-NEVER-SHOWN', '+91900'):
            self.assertNotIn(secret, text)
        self.assertEqual([p['product'] for p in self.client.get('/api/reports/payments?product=guru').get_json()['payments']], ['guru'])
        self.assertEqual(self.client.get('/api/reports/payments?status=nonsense').status_code, 400)
        refundable = {p['product']: p['can_refund'] for p in data['payments']}
        self.assertEqual(refundable, {'verification': True, 'guru': False})            # a legacy subscription: not refunded here
        names = {p['product']: (p['provider_name'], p['legacy']) for p in data['payments']}
        self.assertEqual(names, {'verification': ('PayU', False), 'guru': (billing_catalog.LEGACY_PROVIDERS[billing_catalog.LEGACY_GATEWAY], True)})
        # quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): a reason is optional with no minimum; only more than 1,000 characters is refused.
        self.assertEqual(self.post('/api/payments/refund', {'purchase_id': 'p' * 32, 'reason': 'x' * 1001}).status_code, 400)
        ok = self.post('/api/payments/refund', {'purchase_id': 'p' * 32, 'reason': 'Charged twice by mistake'})
        self.assertEqual(ok.status_code, 200, ok.get_json())
        self.assertEqual(ok.get_json()['refund_status'], 'pending')                               # PayU queues it
        self.assertEqual(self.refunds, [('41234567891' + '2', '1999.00')])                          # exactly the captured amount
        row = db.fetch_one(self.conn, 'BillingPurchase', id='p' * 32)
        self.assertEqual(row['refund_reason'], 'Charged twice by mistake')
        # The step locks again once PayU reports the refund processed (the worker or "Check with PayU" reads it).
        import billing_refunds
        token = db.fetch_all(self.conn, 'BillingRefund', purchase_id='p' * 32)[0]['token']
        done = {'transaction_details': {'412345678912': {'r1': {'action': 'refund', 'status': 'success', 'amt': '1999.00', 'token': token, 'request_id': 'R1'}}}}
        with patch.object(billing_payu.PayU, 'call', lambda client, command, *v: done):
            self.assertTrue(billing_refunds.refresh(self.conn, 'p' * 32))
        self.assertFalse(db.fetch_one(self.conn, 'BillingEntitlement', id='p' * 32)['active'])
        again = self.post('/api/payments/refund', {'purchase_id': 'p' * 32, 'reason': 'Charged twice by mistake'})
        self.assertEqual(again.status_code, 409)                                                  # never twice
        self.assertEqual(len(self.refunds), 1)
        self.assertIn('payment_refund', self.actions())
        self.assertIn('payment_refund_refused', self.actions())

    def test_price_override_shows_in_the_price_list_and_the_link_dropdown(self):
        self.login()
        with patch.dict(os.environ, {'DHASHU_BILLING_PRICES_JSON': '{"verification": 1000}'}):
            links = self.client.get('/api/payments/links').get_json()
            prices = self.client.get('/api/payments/settings').get_json()['prices']
        offered = {p['product']: p['amount'] for p in links['products']}
        self.assertEqual(offered['verification'], 1000)
        listed = {p['product']: p for p in prices}
        self.assertEqual((listed['verification']['amount'], listed['verification']['catalogue_amount'],
                          listed['verification']['overridden'], listed['verification']['charged']), (1000, 199900, True, 1000))
        back = {p['product']: p['amount'] for p in self.client.get('/api/payments/links').get_json()['products']}
        self.assertEqual(back['verification'], 199900)                                            # override removed

    def test_check_with_payu_reads_only_and_a_legacy_row_is_refused(self):
        self.login()
        db.insert_row(self.conn, 'BillingPurchase', {'id': 'c' * 32, 'user_id': 'u1', 'product': 'verification', 'scope_id': 'u1', 'reference_id': 'u1',
                      'mode': 'test', 'provider': 'payu', 'amount': 199900, 'currency': 'INR', 'price_json': json.dumps({'label': 'Verification', 'catalog_amount': 199900, 'version': 'v'}),
                      'status': 'checkout_ready', 'payment_status': 'unpaid', 'refund_status': 'none', 'provider_id': billing_payu.txnid('c' * 32),
                      'created_at': int(time.time()), 'updated_at': int(time.time()), 'expires_at': int(time.time()) + 900})
        self.conn.commit()
        asked = []

        def call(client, command, *variables):
            asked.append(command)
            return {'status': 1, 'transaction_details': {variables[0]: {'txnid': variables[0], 'status': 'success', 'unmappedstatus': 'captured',
                                                                         'mihpayid': '498765432101', 'transaction_amount': '1999.00'}}}
        with patch.object(billing_payu.PayU, 'call', call):
            r = self.post('/api/payments/check', {'purchase_id': 'c' * 32})
            self.assertEqual(r.status_code, 200, r.get_json())
            legacy = self.post('/api/payments/check', {'purchase_id': 'g' * 32})
        self.assertEqual(asked, ['verify_payment'])
        self.assertEqual(db.fetch_one(self.conn, 'BillingPurchase', id='c' * 32)['payment_status'], 'captured')
        self.assertEqual(legacy.status_code, 409)
        self.assertIn('payment_check', self.actions())
        self.assertIn('payment_check_refused', self.actions())
        for role in ('support', 'marketing'):
            self.login(role=role)
            self.assertEqual(self.post('/api/payments/check', {'purchase_id': 'c' * 32}).status_code, 403)

    def test_support_and_marketing_cannot_see_or_refund(self):
        for role in ('support', 'marketing'):
            self.login(role=role)
            self.assertEqual(self.client.get('/api/reports/payments').status_code, 403)
            self.assertEqual(self.post('/api/payments/refund', {'purchase_id': 'p' * 32, 'reason': 'Charged twice'}).status_code, 403)
            self.assertEqual(self.client.get('/api/reports/resets').status_code, 403)
        self.assertEqual(self.refunds, [])

    def test_reset_route_is_owner_only_reasoned_and_audited(self):
        old = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
        db.insert_row(self.conn, 'DigiLockerSession', {'id': 's-stuck', 'user_id': 'u2', 'environment': 'preproduction', 'state': 'outcome_unknown',
                      'consent_version': 'digilocker-screening-v3', 'created_at': old, 'updated_at': old, 'expires_at': '2099-01-01', 'attempts': 1})
        self.login()
        rows = self.client.get('/api/reports/resets').get_json()['rows']
        self.assertEqual([(r['user_id'], r['step']) for r in rows], [('u2', 'digilocker')])
        self.assertEqual(self.post('/api/verification/reset', {'user_id': 'u2', 'step': 'digilocker', 'reason': 'Checked with Signzy: no request completed', 'provider_checked': False}).status_code, 400)
        r = self.post('/api/verification/reset', {'user_id': 'u2', 'step': 'digilocker', 'reason': 'Checked with Signzy: no request completed', 'provider_checked': True})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(db.fetch_one(self.conn, 'DigiLockerSession', id='s-stuck')['state'], 'reset')
        history = self.client.get('/api/reports/resets').get_json()['history']
        self.assertEqual(history[0]['reason'], 'Checked with Signzy: no request completed')
        self.assertIn('verification_reset_digilocker', self.actions())
        self.assertIn('resets', self.client.get('/api/session').get_json()['sections'])

    def test_resets_page_lists_an_unavailable_digilocker_session_with_its_reason(self):
        # digilocker-stuck (2 Dec): a member held up by a Signzy refusal is visible to the owner.
        old = (datetime.now(timezone.utc) - timedelta(days=1, hours=14)).isoformat()
        db.insert_row(self.conn, 'DigiLockerSession', {'id': 's-refused', 'user_id': 'u2', 'environment': 'preproduction', 'state': 'unavailable',
                      'consent_version': 'digilocker-screening-v3', 'created_at': old, 'updated_at': old, 'expires_at': old, 'attempts': 0})
        self.login()
        rows = self.client.get('/api/reports/resets').get_json()['rows']
        self.assertEqual([(r['user_id'], r['step'], r['state']) for r in rows], [('u2', 'digilocker', 'unavailable')])
        self.assertTrue(rows[0]['reason'].startswith('Signzy refused the request'))
        self.assertGreater(rows[0]['age_hours'], 30)
        r = self.post('/api/verification/reset', {'user_id': 'u2', 'step': 'digilocker', 'reason': 'Signzy key failure, nothing was charged', 'provider_checked': True})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(db.fetch_one(self.conn, 'DigiLockerSession', id='s-refused')['state'], 'reset')
        self.assertIn('verification_reset_digilocker', self.actions())
