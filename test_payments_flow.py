"""payments-verify Part A: the app's Razorpay flow end to end, with a FAKE Razorpay
(Razorpay.call is replaced; nothing leaves the machine).

Covers: signature good/bad, amount tampering, order binding, owner checks, double tap and
double verify/webhook = one order and one grant, both-members gates (date, relationship
entry, engagement + marriage), Guru subscription lifecycle (active, renewal, failure,
grace, lock, cancel), refunds, the hosted checkout token, history/receipts, test-mode
startup guards and that no key, secret or signature is ever returned."""
import hashlib
import hmac
import json
import os
import time
import unittest
import uuid
from unittest import mock

import billing_catalog as catalog
import billing_service
import db
import pay_service
from billing_razorpay import Razorpay
import test_date_cycle_api
from test_segment_efg_routes import app_module

KEY_SECRET = 'test-key-secret-NEVER-RETURNED'
WEBHOOK_SECRET = 'w' * 32
ENV = {'DHASHU_PAYMENT_BYPASS': '0', 'DHASHU_FEES_WAIVED': '0', 'DHASHU_BILLING_MODE': 'test',
       'RAZORPAY_KEY_ID': 'rzp_test_synthetic', 'RAZORPAY_KEY_SECRET': KEY_SECRET,
       'RAZORPAY_WEBHOOK_SECRET': WEBHOOK_SECRET, 'RAZORPAY_GURU_PLAN_ID': 'plan_guru199', 'DHASHU_BILLING_TESTERS': ''}


def sign(message, secret=KEY_SECRET):
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


class FakeRazorpay:
    """In-memory Razorpay: orders, payments, subscriptions, invoices, plans, refunds."""
    def __init__(self):
        self.orders, self.payments, self.subs, self.invoices, self.refunds = {}, {}, {}, {}, {}
        self.creates = 0
        self.plan = {'id': 'plan_guru199', 'period': 'monthly', 'interval': 1, 'item': {'amount': 19900, 'currency': 'INR'}}

    def call(self, gateway, method, path, body=None):
        if method == 'POST' and path == 'orders':
            self.creates += 1
            oid = 'order_' + uuid.uuid4().hex[:14]
            self.orders[oid] = {'id': oid, 'amount': body['amount'], 'currency': body['currency'], 'receipt': body['receipt']}
            return self.orders[oid]
        if method == 'POST' and path == 'subscriptions':
            self.creates += 1
            sid = 'sub_' + uuid.uuid4().hex[:14]
            self.subs[sid] = {'id': sid, 'status': 'created', 'current_end': None, 'plan_id': body['plan_id'], 'total_count': body['total_count']}
            return self.subs[sid]
        if method == 'GET' and path.startswith('plans/'):
            return self.plan
        if method == 'GET' and path.startswith('payments/'):
            return self.payments[path.split('/')[1]]
        if method == 'GET' and path.startswith('invoices/'):
            return self.invoices[path.split('/')[1]]
        if method == 'GET' and path.startswith('subscriptions/'):
            return self.subs[path.split('/')[1]]
        if method == 'GET' and path.startswith('orders/') and path.endswith('/payments'):
            oid = path.split('/')[1]
            return {'items': [p for p in self.payments.values() if p.get('order_id') == oid]}
        if method == 'POST' and path.startswith('payments/') and path.endswith('/refund'):
            pay = self.payments[path.split('/')[1]]
            rid = 'rfnd_' + uuid.uuid4().hex[:14]
            self.refunds[rid] = {'id': rid, 'payment_id': pay['id'], 'amount': body['amount'], 'status': 'processed'}
            return self.refunds[rid]
        if method == 'POST' and path.startswith('subscriptions/') and path.endswith('/cancel'):
            sub = self.subs[path.split('/')[1]]
            sub['status'] = 'cancelled'
            return sub
        raise AssertionError('unexpected provider call ' + method + ' ' + path)

    def pay_order(self, oid, amount=None, status='captured'):
        pid = 'pay_' + uuid.uuid4().hex[:14]
        order = self.orders[oid]
        self.payments[pid] = {'id': pid, 'order_id': oid, 'amount': order['amount'] if amount is None else amount,
                              'currency': 'INR', 'status': status, 'amount_refunded': 0}
        return pid, sign(oid + '|' + pid)

    def pay_subscription(self, sid, period_end):
        pid = 'pay_' + uuid.uuid4().hex[:14]
        inv = 'inv_' + uuid.uuid4().hex[:14]
        self.payments[pid] = {'id': pid, 'order_id': 'order_' + uuid.uuid4().hex[:14], 'invoice_id': inv, 'amount': 19900,
                              'currency': 'INR', 'status': 'captured', 'amount_refunded': 0}
        self.invoices[inv] = {'id': inv, 'subscription_id': sid, 'payment_id': pid, 'status': 'paid', 'billing_end': period_end}
        self.subs[sid].update(status='active', current_end=period_end)
        return pid, sign(pid + '|' + sid)


_Cycle = test_date_cycle_api.DateCycleApiTests
_Base = type('_Base', (_Cycle,), {k: None for k in dir(_Cycle) if k.startswith('test_')})
del _Cycle


class PaymentsFlowTests(_Base):
    def setUp(self):
        # Regression coverage for the pre-launch chat and subscription contracts.
        legacy = mock.patch('launch_controls.GUIDED_GURU', False)
        legacy.start()
        self.addCleanup(legacy.stop)
        super().setUp()
        env = mock.patch.dict(os.environ, ENV)
        env.start(); self.addCleanup(env.stop)
        self.fake = FakeRazorpay()
        call = mock.patch.object(Razorpay, 'call', lambda gateway, method, path, body=None: self.fake.call(gateway, method, path, body))
        call.start(); self.addCleanup(call.stop)
        self.client = app_module.app.test_client()

    # ── helpers ──────────────────────────────────────────────────────────────────
    def api(self, path, uid='owner', body=None, method=None):
        return self.request('/payments/' + path, uid=uid, method=method or ('POST' if body is not None else 'GET'), body=body)

    def order(self, product='verification', uid='owner', reference=None, key=None):
        body = {'product': product, 'idempotency_key': key or uuid.uuid4().hex}
        if reference:
            body['reference'] = reference
        r = self.api('orders', uid, body)
        self.assertEqual(r.status_code, 200, r.json)
        return r.json['data']

    def pay(self, data, uid='owner', amount=None):
        oid = data['checkout']['order_id']
        pid, signature = self.fake.pay_order(oid, amount)
        return self.api('orders/' + data['purchase_id'] + '/verify', uid,
                        {'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': signature})

    def webhook(self, event, event_id=None):
        raw = json.dumps({'created_at': int(time.time()), **event}).encode()
        headers = {'Content-Type': 'application/json', 'X-Razorpay-Signature': sign(raw.decode(), WEBHOOK_SECRET)}
        if event_id:
            headers['X-Razorpay-Event-Id'] = event_id
        return self.client.post('/billing/webhooks/razorpay', data=raw, headers=headers)

    def grants(self, uid, product):
        return [r for r in db.fetch_all(self.conn, 'BillingEntitlement', user_id=uid, product=product) if r['active']]

    # ── offer, prices, test label ────────────────────────────────────────────────
    def test_offer_shows_the_real_catalogue_price_with_the_test_label(self):
        data = self.api('offer/verification').json['data']
        self.assertEqual((data['amount'], data['currency'], data['state']), (199900, 'INR', 'not_paid'))
        self.assertTrue(data['test_payment'])
        self.assertEqual(data['links']['refund_policy'], '/refund-policy')
        for product, amount in (('date_mechanics', 99900), ('relationship_entry', 99900), ('engagement_marriage', 199900), ('guru', 19900)):
            self.assertEqual(pay_service.offer(product)['amount'], amount)
        order = self.order()
        self.assertEqual(order['checkout']['amount'], 199900)              # never Rs 1 in test mode
        self.assertEqual(self.fake.orders[order['checkout']['order_id']]['amount'], 199900)
        self.assertNotIn(KEY_SECRET, json.dumps(order))
        self.assertEqual(order['checkout']['key'], 'rzp_test_synthetic')   # the PUBLIC key id only

    def test_client_cannot_send_an_amount_or_currency(self):
        r = self.api('orders', body={'product': 'verification', 'idempotency_key': uuid.uuid4().hex, 'amount': 100})
        self.assertEqual(r.status_code, 400)
        r = self.api('orders', body={'product': 'verification', 'idempotency_key': uuid.uuid4().hex, 'currency': 'USD'})
        self.assertEqual(r.status_code, 400)

    # ── signature, binding, tampering ────────────────────────────────────────────
    def test_good_signature_grants_once_and_bad_signature_is_refused(self):
        data = self.order()
        oid = data['checkout']['order_id']
        pid, good = self.fake.pay_order(oid)
        bad = self.api('orders/' + data['purchase_id'] + '/verify', body={'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': sign(oid + '|' + pid, 'wrong-secret')})
        self.assertEqual((bad.status_code, bad.json['error']['code']), (400, 'invalid_signature'))
        self.assertEqual(self.grants('owner', 'verification'), [])
        self.assertTrue(db.fetch_all(self.conn, 'SecurityEvent', kind='payment_signature_invalid'))
        ok = self.api('orders/' + data['purchase_id'] + '/verify', body={'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': good})
        self.assertEqual((ok.status_code, ok.json['data']['state']), (200, 'paid'))
        again = self.api('orders/' + data['purchase_id'] + '/verify', body={'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': good})
        self.assertEqual(again.json['data']['state'], 'paid')
        self.assertEqual(len(self.grants('owner', 'verification')), 1)
        self.assertNotIn(good, json.dumps(ok.json))

    def test_amount_tampering_is_refused(self):
        data = self.order()
        r = self.pay(data, amount=100)                     # Rs 1 captured against a Rs 1,999 order
        self.assertEqual((r.status_code, r.json['error']['code']), (409, 'payment_mismatch'))
        self.assertEqual(self.grants('owner', 'verification'), [])

    def test_order_binding_and_owner_checks(self):
        mine = self.order()
        other = self.order(uid='partner')
        pid, signature = self.fake.pay_order(other['checkout']['order_id'])
        # The partner's (genuinely signed) payment cannot be applied to my purchase.
        r = self.api('orders/' + mine['purchase_id'] + '/verify', body={'razorpay_order_id': other['checkout']['order_id'], 'razorpay_payment_id': pid, 'razorpay_signature': signature})
        self.assertEqual((r.status_code, r.json['error']['code']), (409, 'payment_mismatch'))
        # Nor may I verify, refresh or read the partner's purchase.
        for path in ('orders/' + other['purchase_id'] + '/verify', 'orders/' + other['purchase_id'] + '/refresh'):
            body = {'razorpay_order_id': other['checkout']['order_id'], 'razorpay_payment_id': pid, 'razorpay_signature': signature} if path.endswith('verify') else {}
            self.assertEqual(self.api(path, body=body).status_code, 404)
        self.assertEqual(self.api('receipts/' + other['purchase_id']).status_code, 404)

    def test_double_tap_reuses_one_order_and_double_webhook_grants_once(self):
        key = uuid.uuid4().hex
        first, second = self.order(key=key), self.order(key=key)
        third = self.order()                                # a new tap with a new key still reuses the open order
        self.assertEqual(len({first['purchase_id'], second['purchase_id'], third['purchase_id']}), 1)
        self.assertEqual(self.fake.creates, 1)
        oid = first['checkout']['order_id']
        pid, _ = self.fake.pay_order(oid)
        event = {'event': 'payment.captured', 'payload': {'payment': {'entity': self.fake.payments[pid]}}}
        self.assertEqual(self.webhook(event, 'evt_one').status_code, 200)
        self.assertEqual(self.webhook(event, 'evt_one').status_code, 200)   # Razorpay retry: silent duplicate
        self.assertEqual(len(self.grants('owner', 'verification')), 1)
        self.assertEqual(len(db.fetch_all(self.conn, 'BillingEvent', purchase_id=first['purchase_id'])), 1)
        again = self.order()
        self.assertEqual(again['state'], 'already_paid')                  # no second order, no second charge
        self.assertEqual(self.fake.creates, 1)

    def test_webhook_signature_and_replay(self):
        raw = json.dumps({'created_at': int(time.time()), 'event': 'payment.captured', 'payload': {}}).encode()
        r = self.client.post('/billing/webhooks/razorpay', data=raw, headers={'Content-Type': 'application/json', 'X-Razorpay-Signature': sign(raw.decode(), 'x' * 32)})
        self.assertEqual(r.status_code, 401)
        old = json.dumps({'created_at': int(time.time()) - 10 * 86400, 'event': 'payment.captured', 'payload': {}}).encode()
        r = self.client.post('/billing/webhooks/razorpay', data=old, headers={'Content-Type': 'application/json', 'X-Razorpay-Signature': sign(old.decode(), WEBHOOK_SECRET)})
        self.assertEqual(r.status_code, 400)

    def test_webhook_confirms_when_the_app_was_closed_and_failures_never_grant(self):
        data = self.order()
        oid = data['checkout']['order_id']
        fid, _ = self.fake.pay_order(oid, status='failed')
        failed = dict(self.fake.payments[fid], error_code='BAD_REQUEST_ERROR', error_description='Card declined for member X')
        self.webhook({'event': 'payment.failed', 'payload': {'payment': {'entity': failed}}}, 'evt_fail')
        state = self.api('offer/verification').json['data']
        self.assertEqual(state['state'], 'failed')
        row = db.fetch_one(self.conn, 'BillingPurchase', id=data['purchase_id'])
        self.assertEqual(row['last_error_code'], 'BAD_REQUEST_ERROR')
        self.assertNotIn('Card declined', json.dumps(row))                  # provider text never stored
        pid, _ = self.fake.pay_order(oid)
        self.webhook({'event': 'order.paid', 'payload': {'payment': {'entity': self.fake.payments[pid]}, 'order': {'entity': self.fake.orders[oid]}}}, 'evt_paid')
        self.assertEqual(self.api('offer/verification').json['data']['state'], 'paid')

    def test_cancelled_attempt_then_try_again_reuses_the_order(self):
        data = self.order()
        r = self.api('orders/' + data['purchase_id'] + '/outcome', body={'outcome': 'cancelled'})
        self.assertEqual(r.json['data']['state'], 'cancelled')
        again = self.order()
        self.assertEqual(again['purchase_id'], data['purchase_id'])
        self.assertEqual(self.pay(again).json['data']['state'], 'paid')
        # A late "cancelled" report never undoes a paid purchase.
        self.assertEqual(self.api('orders/' + data['purchase_id'] + '/outcome', body={'outcome': 'cancelled'}).json['data']['state'], 'paid')

    def test_authorized_payment_is_pending_until_captured(self):
        data = self.order()
        oid = data['checkout']['order_id']
        pid, signature = self.fake.pay_order(oid, status='authorized')
        r = self.api('orders/' + data['purchase_id'] + '/verify', body={'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': signature})
        self.assertEqual(r.json['data']['state'], 'pending')
        self.assertEqual(self.grants('owner', 'verification'), [])
        self.fake.payments[pid]['status'] = 'captured'
        self.assertEqual(self.api('orders/' + data['purchase_id'] + '/refresh', body={}).json['data']['state'], 'paid')

    def test_provider_create_failure_never_blocks_a_new_attempt(self):
        with mock.patch.object(Razorpay, 'call', side_effect=TimeoutError()):
            r = self.api('orders', body={'product': 'verification', 'idempotency_key': uuid.uuid4().hex})
        self.assertEqual((r.status_code, r.json['error']['code']), (503, 'provider_unavailable'))
        self.assertEqual(self.order()['state'], 'checkout')

    # ── both members must pay ────────────────────────────────────────────────────
    def test_date_planning_opens_only_when_both_members_have_paid(self):
        self.conn.execute('DELETE FROM "DatePlan"'); self.conn.commit()
        first = self.order('date_mechanics', reference='lock-1')
        self.assertEqual(self.pay(first).json['data']['state'], 'waiting_for_match')
        self.assertEqual(self.api('offer/date_mechanics?reference=lock-1', 'partner').json['data']['partner_paid'], True)
        self.assertFalse(pay_service.both_paid(self.conn, 'owner', 'date_mechanics', 'lock-1'))
        self.assertEqual(self.pay(self.order('date_mechanics', 'partner', 'lock-1'), 'partner').json['data']['state'], 'paid')
        self.assertTrue(pay_service.both_paid(self.conn, 'owner', 'date_mechanics', 'lock-1'))
        self.assertEqual(self.api('offer/date_mechanics?reference=lock-1').json['data']['state'], 'paid')
        # A stranger cannot pay for, or read, this pair's date.
        self.assertEqual(self.api('offer/date_mechanics?reference=lock-1', 'stranger').status_code, 404)

    def test_relationship_entry_and_engagement_need_both_members(self):
        self.assertFalse(pay_service.both_paid(self.conn, 'owner', 'relationship_entry', 'lock-1'))
        self.pay(self.order('relationship_entry', reference='lock-1'))
        self.assertFalse(pay_service.both_paid(self.conn, 'owner', 'relationship_entry', 'lock-1'))
        self.pay(self.order('relationship_entry', 'partner', 'lock-1'), 'partner')
        self.assertTrue(pay_service.both_paid(self.conn, 'partner', 'relationship_entry', 'lock-1'))
        db.insert_row(self.conn, 'Couple', {'id': 'couple-1', 'partner_a_id': 'owner', 'partner_b_id': 'partner', 'stage': 'relationship', 'entered_via': 'progression', 'start_date': '2026-11-01'})
        self.pay(self.order('engagement_marriage', reference='couple-1'))
        self.assertEqual(self.api('offer/engagement_marriage?reference=couple-1').json['data']['state'], 'waiting_for_match')
        self.pay(self.order('engagement_marriage', 'partner', 'couple-1'), 'partner')
        self.assertTrue(pay_service.both_paid(self.conn, 'owner', 'engagement_marriage', 'couple-1'))

    # ── Guru subscription lifecycle ──────────────────────────────────────────────
    def subscribe(self, period_end):
        data = self.order('guru')
        sid = data['checkout']['subscription_id']
        pid, signature = self.fake.pay_subscription(sid, period_end)
        r = self.api('orders/' + data['purchase_id'] + '/verify', body={'razorpay_subscription_id': sid, 'razorpay_payment_id': pid, 'razorpay_signature': signature})
        self.assertEqual(r.status_code, 200, r.json)
        return data, sid

    def test_guru_lifecycle_active_renewal_failure_grace_lock_and_cancel(self):
        self.assertEqual(self.api('guru').json['data']['state'], 'not_subscribed')
        now = int(time.time())
        data, sid = self.subscribe(now + 30 * 86400)
        self.assertEqual(self.fake.subs[sid]['total_count'], catalog.GURU_CYCLES)
        access = self.api('guru').json['data']
        self.assertEqual((access['state'], access['next_renewal']), ('active', now + 30 * 86400))
        # Renewal charged by webhook moves the paid month on.
        pid, _ = self.fake.pay_subscription(sid, now + 60 * 86400)
        self.webhook({'event': 'subscription.charged', 'payload': {'payment': {'entity': self.fake.payments[pid]}, 'subscription': {'entity': self.fake.subs[sid]}}}, 'evt_renew')
        self.assertEqual(self.api('guru').json['data']['paid_until'], now + 60 * 86400)
        # A failed renewal: grace for 3 days after the paid month, then locked.
        self.webhook({'event': 'subscription.pending', 'payload': {'subscription': {'entity': self.fake.subs[sid]}}}, 'evt_pending')
        conn = self.conn
        self.assertEqual(pay_service.guru_access(conn, 'owner', now + 60 * 86400 + 3600)['state'], 'grace')
        self.assertFalse(pay_service.guru_access(conn, 'owner', now + 60 * 86400 + 3600)['locked'])
        locked = pay_service.guru_access(conn, 'owner', now + 60 * 86400 + 3 * 86400 + 1)
        self.assertEqual((locked['state'], locked['locked']), ('locked', True))
        # Cancel: confirm sheet in the app -> access to the end of the paid month, no grace.
        cancelled = self.api('guru/cancel', body={}).json['data']
        self.assertEqual(cancelled['state'], 'cancelled_active')
        self.assertEqual(self.fake.subs[sid]['status'], 'cancelled')
        self.assertTrue(pay_service.guru_access(conn, 'owner', now + 60 * 86400 + 1)['locked'])

    def test_guru_chat_locks_when_the_subscription_lapses_and_reopens_when_paid(self):
        env = mock.patch.dict(os.environ, {'DHASHU_GURU_ENABLED': '1'})
        env.start(); self.addCleanup(env.stop)
        from cryptography.fernet import Fernet
        key = mock.patch.dict(os.environ, {'DHASHU_GURU_ENCRYPTION_KEY': Fernet.generate_key().decode()})
        key.start(); self.addCleanup(key.stop)
        r = self.request('/guru/private', uid='owner', method='POST', body={'action': 'message', 'topic': 'planning', 'text': 'hello', 'request_id': 'g1'})
        self.assertEqual((r.status_code, r.json['error']['code']), (402, 'guru_subscription_required'))
        self.subscribe(int(time.time()) + 30 * 86400)
        state = self.request('/guru/state', uid='owner').json['data']
        self.assertFalse(state['subscription']['locked'])

    def test_guru_is_open_when_billing_is_off(self):
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'disabled'}):
            self.assertFalse(pay_service.guru_access(self.conn, 'owner')['locked'])

    # ── refunds ──────────────────────────────────────────────────────────────────
    def test_refund_removes_the_entitlement_and_records_the_reason(self):
        data = self.order()
        self.pay(data)
        billing_service.refund(self.conn, data['purchase_id'], reason='Charged twice', actor='admin-1')
        row = db.fetch_one(self.conn, 'BillingPurchase', id=data['purchase_id'])
        self.assertEqual((row['refund_status'], row['refund_reason'], row['refund_actor']), ('processed', 'Charged twice', 'admin-1'))
        self.assertEqual(self.grants('owner', 'verification'), [])
        self.assertEqual(self.api('offer/verification').json['data']['state'], 'not_paid')
        history = self.api('history').json['data']['payments']
        self.assertEqual(history[0]['status'], 'refunded')
        with self.assertRaises(Exception):
            billing_service.refund(self.conn, data['purchase_id'])             # never refunded twice

    # ── history, receipts, hosted page ───────────────────────────────────────────
    def test_history_and_receipt_carry_the_test_label_and_no_card_data(self):
        data = self.order()
        self.pay(data)
        history = self.api('history').json['data']
        self.assertEqual(history['payments'][0]['status'], 'paid')
        self.assertTrue(history['payments'][0]['test_payment'])
        receipt = self.api('receipts/' + data['purchase_id']).json['data']
        self.assertEqual((receipt['amount'], receipt['tax_invoice'], receipt['test_payment']), (199900, False, True))
        self.assertTrue(receipt['receipt_number'].startswith('DS-'))
        text = json.dumps(receipt) + json.dumps(history)
        for secret in (KEY_SECRET, WEBHOOK_SECRET, 'card', 'vpa', 'signature'):
            self.assertNotIn(secret, text)

    def test_hosted_checkout_token_is_bound_and_expires(self):
        data = self.order()
        path = data['checkout_path']
        page = self.client.get(path)
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn('Test payment', html)
        self.assertIn('₹1,999', html)
        self.assertIn('/refund-policy', html)
        self.assertNotIn(KEY_SECRET, html)
        self.assertEqual(self.client.get(path[:-2] + 'xx').status_code, 404)  # tampered token
        with mock.patch.object(pay_service, 'now', return_value=int(time.time()) + pay_service.TOKEN_SECONDS + 5):
            self.assertEqual(self.client.get(path).status_code, 404)        # expired
        oid = data['checkout']['order_id']
        pid, signature = self.fake.pay_order(oid)
        token = path.rsplit('/', 1)[1]
        r = self.client.post('/pay/verify/' + token, json={'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': signature},
                             headers={'Origin': app_module.app.config.get('AUTH_PUBLIC_ORIGIN') or 'http://localhost'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.json['data']['state'], 'paid')

    def test_refund_policy_page_is_public(self):
        r = self.client.get('/refund-policy')
        self.assertEqual(r.status_code, 200)
        self.assertIn('Refund &amp; cancellation policy', r.get_data(as_text=True))
        with mock.patch.dict(os.environ, {'DHASHU_TERMS_URL': 'https://example.test/terms'}):
            self.assertIn('https://example.test/terms', self.client.get('/refund-policy').get_data(as_text=True))

    def test_rate_limit_on_create(self):
        for _ in range(10):
            self.api('orders', body={'product': 'verification', 'idempotency_key': uuid.uuid4().hex})
        r = self.api('orders', body={'product': 'verification', 'idempotency_key': uuid.uuid4().hex})
        self.assertEqual((r.status_code, r.json['error']['code']), (429, 'rate_limited'))




class TestModeStartupGuards(unittest.TestCase):
    BASE = {'DHASHU_BILLING_MODE': 'test', 'RAZORPAY_KEY_ID': 'rzp_test_x', 'RAZORPAY_KEY_SECRET': 's' * 20,
            'RAZORPAY_WEBHOOK_SECRET': 'w' * 32, 'RAILWAY_ENVIRONMENT_NAME': 'production'}

    def test_test_mode_is_allowed_in_production_with_test_keys(self):
        self.assertIsNone(catalog.startup_check(self.BASE))

    def test_live_key_in_test_mode_is_refused(self):
        for env in (self.BASE, {**self.BASE, 'RAILWAY_ENVIRONMENT_NAME': 'staging'}):
            with self.assertRaises(RuntimeError) as caught:
                catalog.startup_check({**env, 'RAZORPAY_KEY_ID': 'rzp_live_x'})
            self.assertIn('LIVE key', str(caught.exception))
            self.assertNotIn('rzp_live_x', str(caught.exception))

    def test_test_key_in_live_mode_is_refused(self):
        with self.assertRaises(RuntimeError) as caught:
            catalog.startup_check({**self.BASE, 'DHASHU_BILLING_MODE': 'live'})
        self.assertIn('TEST key', str(caught.exception))

    def test_bypass_is_refused_in_test_and_live(self):
        for value in ('test', 'live'):
            for name in ('DHASHU_PAYMENT_BYPASS', 'DHASHU_FEES_WAIVED'):
                env = {**self.BASE, 'DHASHU_BILLING_MODE': value, 'RAZORPAY_KEY_ID': catalog.key_prefix(value) + 'x', name: '1'}
                with self.assertRaises(RuntimeError) as caught:
                    catalog.startup_check(env)
                self.assertIn(name, str(caught.exception))
                self.assertFalse(catalog.payment_bypass(env))

    def test_test_mode_needs_secrets_in_production(self):
        for missing, word in (('RAZORPAY_KEY_SECRET', 'RAZORPAY_KEY_SECRET'), ('RAZORPAY_WEBHOOK_SECRET', 'RAZORPAY_WEBHOOK_SECRET'), ('RAZORPAY_KEY_ID', 'RAZORPAY_KEY_ID')):
            with self.assertRaises(RuntimeError) as caught:
                catalog.startup_check({**self.BASE, missing: ''})
            self.assertIn(word, str(caught.exception))

    def test_test_mode_charges_the_catalogue_price(self):
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'test', 'DHASHU_PAYMENT_BYPASS': '0', 'DHASHU_BILLING_TESTERS': ''}):
            price = catalog.price('anyone', 'verification')
        self.assertEqual((price['amount'], price['test_payment']), (199900, True))


if __name__ == '__main__':
    unittest.main()
