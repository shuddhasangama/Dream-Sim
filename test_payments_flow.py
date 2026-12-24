"""payments-verify Part A: the app's PayU flow end to end, with a FAKE PayU (PayU.call is replaced;
nothing leaves the machine).

Covers: PayU's reverse hash good/bad, amount tampering, order binding, owner checks, double tap and
double verify/webhook = one order and one grant, both-members gates (date, relationship entry,
engagement + marriage), Guru (checkout refused; earlier subscriptions keep access: active, grace,
lock), refunds, the hosted checkout token, history/receipts, startup guards, the price override and
that no key, salt or hash is ever returned."""
import json
import os
import time
import unittest
import uuid
from unittest import mock

import billing_catalog as catalog
import billing_payu
import billing_refunds
import billing_service
import db
import pay_service
import test_date_cycle_api
from test_segment_efg_routes import app_module

KEY = 'synthkey1'
SALT = 'test-salt-NEVER-RETURNED'
KEY_SECRET = SALT                     # older name, used by the tests built on this one
ENV = {'DHASHU_PAYMENT_BYPASS': '0', 'DHASHU_FEES_WAIVED': '0', 'DHASHU_BILLING_MODE': 'test', 'DHASHU_PAYMENT_PROVIDER': 'payu',
       'PAYU_TEST_MERCHANT_KEY': KEY, 'PAYU_TEST_MERCHANT_SALT': SALT, 'DHASHU_BILLING_TESTERS': ''}


def signed(fields, salt=SALT):
    """Fields as PayU signs them when it sends the browser (or a webhook) back."""
    return {**fields, 'hash': billing_payu.response_hash(fields, salt)}


class FakePayU:
    """In-memory PayU: transactions (verify_payment) and refunds (cancel_refund_transaction, check_action_status)."""
    def __init__(self):
        self.txns, self.refunds = {}, {}
        self.refund_state = 'success'

    def call(self, command, *variables):
        if command == 'verify_payment':
            txnid = variables[0]
            return {'status': 1, 'transaction_details': {txnid: self.txns.get(txnid, {'status': 'Not Found'})}}
        if command == 'cancel_refund_transaction':
            mihpayid, token, amount = variables
            rid = 'R' + uuid.uuid4().hex[:12]
            self.refunds.setdefault(str(mihpayid), {})[rid] = {'action': 'refund', 'status': self.refund_state, 'amt': amount,
                                                              'token': token, 'request_id': rid}
            return {'status': 1, 'msg': 'Refund Request Queued', 'request_id': rid}
        if command == 'check_action_status':
            found = self.refunds.get(str(variables[0]))
            return {'status': 1, 'transaction_details': {str(variables[0]): found} if found else 'No action status found'}
        raise AssertionError('unexpected provider call ' + command)

    def pay(self, txnid, amount, purchase_id, status='captured'):
        """PayU takes a payment for txnid: it is recorded here and the signed return fields come back."""
        mihpayid = str(10 ** 11 + len(self.txns) + 1)
        unmapped = {'captured': 'captured', 'authorized': 'auth', 'failed': 'failed', 'pending': 'pending'}[status]
        payu_status = {'captured': 'success', 'authorized': 'success', 'failed': 'failure', 'pending': 'pending'}[status]
        self.txns[txnid] = {'txnid': txnid, 'status': payu_status, 'unmappedstatus': unmapped, 'mihpayid': mihpayid,
                            'transaction_amount': billing_payu.rupees(amount), 'error_code': 'E308' if status == 'failed' else ''}
        return signed({'key': KEY, 'txnid': txnid, 'amount': billing_payu.rupees(amount), 'productinfo': 'Verification',
                       'firstname': 'Member', 'email': 'member@example.com', 'udf1': purchase_id, 'udf2': '', 'udf3': '',
                       'udf4': '', 'udf5': '', 'status': payu_status, 'unmappedstatus': unmapped, 'mihpayid': mihpayid})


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
        for uid in self.headers:
            user = db.fetch_one(self.conn, 'User', id=uid)
            stats = json.loads(user['stats_json'])
            stats['age'] = 30
            db.insert_row(self.conn, 'User', {**user, 'stats_json': json.dumps(stats)})
        self.conn.commit()
        env = mock.patch.dict(os.environ, ENV)
        env.start(); self.addCleanup(env.stop)
        self.fake = FakePayU()
        call = mock.patch.object(billing_payu.PayU, 'call', lambda client, command, *v: self.fake.call(command, *v))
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

    def purchase(self, data):
        return db.fetch_one(self.conn, 'BillingPurchase', id=data['purchase_id'])

    def fields(self, data, amount=None, status='captured'):
        row = self.purchase(data)
        return self.fake.pay(row['provider_id'], row['amount'] if amount is None else amount, row['id'], status)

    def pay(self, data, uid='owner', amount=None, status='captured'):
        return self.api('orders/' + data['purchase_id'] + '/verify', uid, {'fields': self.fields(data, amount, status)})

    def webhook(self, fields):
        return self.client.post('/api/v1/payments/payu/webhook', data=fields)

    def grants(self, uid, product):
        return [r for r in db.fetch_all(self.conn, 'BillingEntitlement', user_id=uid, product=product) if r['active']]

    def legacy_guru(self, uid='owner', paid_until=None, cancelled=False):
        """A Guru subscription bought earlier through the legacy gateway (Guru is no longer sold)."""
        pid, now = uuid.uuid4().hex, int(time.time())
        until = paid_until or now + 30 * 86400
        price = {'label': 'Guru', 'recurring': True, 'catalog_amount': 19900, 'version': 'india-v1', 'captured_at': now}
        db.insert_row(self.conn, 'BillingPurchase', {
            'id': pid, 'user_id': uid, 'product': 'guru', 'scope_id': uid, 'reference_id': uid, 'mode': 'test',
            'provider': catalog.LEGACY_GATEWAY, 'provider_id': 'sub_' + pid[:14], 'payment_id': 'pay_' + pid[:14], 'amount': 19900,
            'currency': 'INR', 'price_json': json.dumps(price), 'status': 'cancelled' if cancelled else 'paid', 'payment_status': 'captured',
            'refund_status': 'none', 'paid_until': until, 'created_at': now, 'updated_at': now, 'expires_at': now + 86400})
        db.insert_row(self.conn, 'BillingEntitlement', {'id': pid, 'purchase_id': pid, 'user_id': uid, 'product': 'guru', 'scope_id': uid,
                                                       'mode': 'test', 'active': 1, 'expires_at': until})
        return pid

    def subscribe(self, period_end, uid='owner'):
        """An earlier (legacy) Guru subscription paid to period_end. Returns ({'purchase_id'}, subscription id)."""
        pid = self.legacy_guru(uid, period_end)
        return {'purchase_id': pid}, 'sub_' + pid[:14]

    # ── offer, prices, test label ────────────────────────────────────────────────
    def test_offer_shows_the_real_catalogue_price_with_the_test_label(self):
        data = self.api('offer/verification').json['data']
        self.assertEqual((data['amount'], data['currency'], data['state']), (199900, 'INR', 'not_paid'))
        self.assertTrue(data['test_payment'])
        self.assertEqual(data['links']['refund_policy'], '/refund-policy')
        for product, amount in (('date_mechanics', 99900), ('relationship_entry', 99900), ('engagement_marriage', 199900), ('guru', 19900)):
            self.assertEqual(pay_service.offer(product)['amount'], amount)
        order = self.order()
        self.assertEqual((order['amount'], order['provider']), (199900, 'payu'))       # never Rs 1 in test mode
        self.assertEqual(self.purchase(order)['provider_id'], billing_payu.txnid(order['purchase_id']))
        self.assertEqual(order['checkout'], {'provider': 'payu', 'description': 'Verification'})   # no key, salt or signed form
        self.assertNotIn(SALT, json.dumps(order))
        self.assertNotIn(KEY, json.dumps(order))

    def test_price_override_is_what_every_screen_and_the_order_use(self):
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_PRICES_JSON': '{"verification": 1000}'}):
            self.assertEqual(self.api('offer/verification').json['data']['amount'], 1000)
            order = self.order()
            self.assertEqual((order['amount'], self.purchase(order)['amount']), (1000, 1000))
            form = self.client.get(order['checkout_path']).get_data(as_text=True)
            self.assertIn('name="amount" value="10.00"', form)                       # what PayU is asked to charge
            self.assertIn('₹10<', form)
            self.assertEqual(self.pay(order).json['data']['state'], 'paid')
            self.assertEqual(self.api('receipts/' + order['purchase_id']).json['data']['amount'], 1000)
        self.assertEqual(self.api('offer/verification').json['data']['amount'], 199900)    # override removed: Rs 1,999 again

    def test_client_cannot_send_an_amount_or_currency(self):
        r = self.api('orders', body={'product': 'verification', 'idempotency_key': uuid.uuid4().hex, 'amount': 100})
        self.assertEqual(r.status_code, 400)
        r = self.api('orders', body={'product': 'verification', 'idempotency_key': uuid.uuid4().hex, 'currency': 'USD'})
        self.assertEqual(r.status_code, 400)

    # ── PayU hash, binding, tampering ────────────────────────────────────────────
    def test_good_hash_grants_once_and_bad_hash_is_refused(self):
        data = self.order()
        good = self.fields(data)
        forged = signed({k: v for k, v in good.items() if k != 'hash'}, 'wrong-salt')
        bad = self.api('orders/' + data['purchase_id'] + '/verify', body={'fields': forged})
        self.assertEqual((bad.status_code, bad.json['error']['code']), (400, 'invalid_signature'))
        self.assertEqual(self.grants('owner', 'verification'), [])
        self.assertTrue(db.fetch_all(self.conn, 'SecurityEvent', kind='payment_signature_invalid'))
        ok = self.api('orders/' + data['purchase_id'] + '/verify', body={'fields': good})
        self.assertEqual((ok.status_code, ok.json['data']['state']), (200, 'paid'))
        again = self.api('orders/' + data['purchase_id'] + '/verify', body={'fields': good})
        self.assertEqual(again.json['data']['state'], 'paid')
        self.assertEqual(len(self.grants('owner', 'verification')), 1)
        self.assertNotIn(good['hash'], json.dumps(ok.json))

    def test_amount_tampering_is_refused(self):
        data = self.order()
        r = self.pay(data, amount=100)                     # Rs 1 paid against a Rs 1,999 order
        self.assertEqual((r.status_code, r.json['error']['code']), (409, 'payment_mismatch'))
        self.assertEqual(self.grants('owner', 'verification'), [])

    def test_order_binding_and_owner_checks(self):
        mine = self.order()
        other = self.order(uid='partner')
        theirs = self.fields(other)
        # The partner's (genuinely signed) payment cannot be applied to my purchase.
        r = self.api('orders/' + mine['purchase_id'] + '/verify', body={'fields': theirs})
        self.assertEqual((r.status_code, r.json['error']['code']), (409, 'payment_mismatch'))
        # Nor may I verify, refresh or read the partner's purchase.
        for path in ('orders/' + other['purchase_id'] + '/verify', 'orders/' + other['purchase_id'] + '/refresh'):
            body = {'fields': theirs} if path.endswith('verify') else {}
            self.assertEqual(self.api(path, body=body).status_code, 404)
        self.assertEqual(self.api('receipts/' + other['purchase_id']).status_code, 404)

    def test_double_tap_reuses_one_order_and_double_webhook_grants_once(self):
        key = uuid.uuid4().hex
        first, second = self.order(key=key), self.order(key=key)
        third = self.order()                                # a new tap with a new key still reuses the open order
        self.assertEqual(len({first['purchase_id'], second['purchase_id'], third['purchase_id']}), 1)
        fields = self.fields(first)
        self.assertEqual(self.webhook(fields).status_code, 200)
        self.assertEqual(self.webhook(fields).status_code, 200)            # PayU retry: silent duplicate
        self.assertEqual(len(self.grants('owner', 'verification')), 1)
        self.assertEqual(len(db.fetch_all(self.conn, 'BillingEvent', purchase_id=first['purchase_id'])), 1)
        again = self.order()
        self.assertEqual(again['state'], 'already_paid')                  # no second order, no second charge
        self.assertEqual(len(db.fetch_all(self.conn, 'BillingPurchase', user_id='owner', product='verification')), 1)

    def test_webhook_hash_is_required(self):
        data = self.order()
        fields = self.fields(data)
        self.assertEqual(self.webhook({**fields, 'hash': 'f' * 128}).status_code, 401)
        self.assertEqual(self.webhook({k: v for k, v in fields.items() if k != 'hash'}).status_code, 401)
        self.assertEqual(self.grants('owner', 'verification'), [])

    def test_webhook_confirms_when_the_app_was_closed_and_failures_never_grant(self):
        data = self.order()
        self.assertEqual(self.webhook(self.fields(data, status='failed')).status_code, 200)
        self.assertEqual(self.api('offer/verification').json['data']['state'], 'failed')
        self.assertEqual(self.purchase(data)['last_error_code'], 'E308')       # a code only, never provider text
        self.assertEqual(self.webhook(self.fields(data)).status_code, 200)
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

    def test_expired_unpaid_attempt_keeps_verification_readable_until_late_capture(self):
        data = self.order()
        billing_service.update(self.conn, data['purchase_id'], last_outcome='expired',
                               last_error_code='PENDING_EXPIRED')
        self.conn.commit()
        for _ in range(2):
            summary = self.request('/verification/summary')
            self.assertEqual(summary.status_code, 200)
            payment = summary.json['data']['payment']
            self.assertEqual(payment['state'], 'not_paid')
            self.assertFalse(payment['can_begin'])
            offer = self.api('offer/verification').json['data']
            self.assertEqual(offer['previous_attempt'], 'expired')
            self.assertEqual(offer['purchase_id'], data['purchase_id'])
        self.assertEqual(self.grants('owner', 'verification'), [])
        self.assertEqual(self.webhook(self.fields(data)).status_code, 200)
        self.assertEqual(self.api('offer/verification').json['data']['state'], 'paid')
        self.assertEqual(self.order()['state'], 'already_paid')

    def test_authorized_payment_is_pending_until_captured(self):
        data = self.order()
        r = self.pay(data, status='authorized')
        self.assertEqual(r.json['data']['state'], 'pending')
        self.assertEqual(self.grants('owner', 'verification'), [])
        self.fake.txns[self.purchase(data)['provider_id']]['unmappedstatus'] = 'captured'
        self.assertEqual(self.api('orders/' + data['purchase_id'] + '/refresh', body={}).json['data']['state'], 'paid')

    def test_missing_payu_keys_never_reserve_an_order(self):
        with mock.patch.dict(os.environ, {'PAYU_TEST_MERCHANT_KEY': ''}):
            r = self.api('orders', body={'product': 'verification', 'idempotency_key': uuid.uuid4().hex})
        self.assertEqual((r.status_code, r.json['error']['code']), (503, 'gateway_configuration'))
        self.assertEqual(db.fetch_all(self.conn, 'BillingPurchase', user_id='owner'), [])
        self.assertEqual(self.order()['state'], 'checkout')

    def test_an_old_provider_setting_still_uses_payu(self):
        with mock.patch.dict(os.environ, {'DHASHU_PAYMENT_PROVIDER': catalog.LEGACY_GATEWAY}):
            self.assertIsNone(catalog.startup_check(dict(os.environ)))
            self.assertEqual(self.order()['provider'], 'payu')

    # ── both members must pay ────────────────────────────────────────────────────
    def test_monday_payment_is_scoped_to_the_pair_and_survives_reopening_week(self):
        self.set_clock(day='Mon', hour=12)
        self.conn.execute('DELETE FROM "DatePlan"')
        self.conn.commit()
        def week(uid='owner'):
            return self.request('/week', uid=uid).json['data']['date_payment']
        self.assertEqual(week()['state'], 'not_paid')
        self.pay(self.order('date_mechanics', reference='lock-1'))
        self.assertEqual(week()['state'], 'waiting_for_match')
        self.assertTrue(week('partner')['partner_paid'])
        self.pay(self.order('date_mechanics', 'partner', 'lock-1'), 'partner')
        self.assertEqual(week()['state'], 'paid')
        self.assertEqual(week('partner')['state'], 'paid')

    def test_date_planning_opens_only_when_both_members_have_paid(self):
        self.set_clock(day='Thu',hour=12)  # first-date planning must precede the agreement cutoff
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

    # ── Guru: not sold; earlier subscriptions keep their access ──────────────────
    def test_guru_checkout_is_not_available(self):
        r = self.api('orders', body={'product': 'guru', 'idempotency_key': uuid.uuid4().hex})
        self.assertEqual((r.status_code, r.json['error']['code']), (503, 'guru_checkout_unavailable'))
        self.assertEqual(db.fetch_all(self.conn, 'BillingPurchase', user_id='owner', product='guru'), [])
        self.assertEqual(self.api('guru').json['data']['state'], 'not_subscribed')

    def test_earlier_guru_subscription_active_grace_lock_and_cancel_goes_to_support(self):
        now = int(time.time())
        self.subscribe(now + 30 * 86400)
        access = self.api('guru').json['data']
        self.assertEqual((access['state'], access['next_renewal'], access['provider']), ('active', now + 30 * 86400, catalog.LEGACY_GATEWAY))
        # After the paid month: 3 days of grace, then locked.
        conn = self.conn
        self.assertEqual(pay_service.guru_access(conn, 'owner', now + 30 * 86400 + 3600)['state'], 'grace')
        self.assertFalse(pay_service.guru_access(conn, 'owner', now + 30 * 86400 + 3600)['locked'])
        locked = pay_service.guru_access(conn, 'owner', now + 30 * 86400 + 3 * 86400 + 1)
        self.assertEqual((locked['state'], locked['locked']), ('locked', True))
        # The legacy gateway is not connected: cancelling is a clear "contact support" and nothing changes.
        r = self.api('guru/cancel', body={})
        self.assertEqual((r.status_code, r.json['error']['code']), (409, 'subscription_unavailable'))
        self.assertEqual(self.api('guru').json['data']['state'], 'active')

    def test_guru_chat_locks_without_a_subscription_and_opens_with_an_earlier_one(self):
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
        self.fake.refund_state = 'queued'                 # PayU queues a refund first
        billing_service.refund(self.conn, data['purchase_id'], reason='Charged twice', actor='admin-1')
        row = self.purchase(data)
        self.assertEqual((row['refund_status'], row['refund_reason'], row['refund_actor']), ('pending', 'Charged twice', 'admin-1'))
        for refund in self.fake.refunds[row['payment_id']].values():
            refund['status'] = 'success'
        self.assertTrue(billing_refunds.refresh(self.conn, data['purchase_id']))
        self.assertEqual(self.purchase(data)['refund_status'], 'processed')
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
        for secret in (SALT, 'card', 'vpa', 'hash', 'signature'):
            self.assertNotIn(secret, text)

    def test_verification_checkout_rechecks_basics_including_saved_and_submitted(self):
        user=db.fetch_one(self.conn,'User',id='owner')
        valid={**json.loads(user['stats_json']),'signup_version':3,'signup_stats_saved':True,
               'vision_schema_version':2,'chemistry_saved_at':123}
        for key,value in [('city','  '),('gender',None),('age',True),('age',121)]:
            for submitted in (False,True):
                with self.subTest(key=key,value=value,submitted=submitted):
                    stats={**valid,key:value,'signup_submitted':submitted}
                    db.insert_row(self.conn,'User',{**user,'stats_json':json.dumps(stats)})
                    self.conn.commit()
                    r=self.api('orders',body={'product':'verification','idempotency_key':uuid.uuid4().hex})
                    self.assertEqual(r.status_code,409,r.json)
                    self.assertEqual(r.json['error']['code'],'signup_incomplete')
                    self.assertFalse(db.fetch_all(self.conn,'BillingPurchase',user_id='owner'))

    def test_reopened_checkout_and_captured_payment_with_missing_basics(self):
        import profile_basics_audit
        data=self.order()
        user=db.fetch_one(self.conn,'User',id='owner')
        stats=json.loads(user['stats_json'])
        del stats['city']
        db.insert_row(self.conn,'User',{**user,'stats_json':json.dumps(stats)})
        self.conn.commit()
        page=self.client.get(data['checkout_path'])
        self.assertNotIn('https://test.payu.in/_payment',page.get_data(as_text=True))
        self.assertIn('city',page.get_data(as_text=True))
        # A capture from an already-open gateway must still be reconciled exactly once.
        self.assertEqual(self.pay(data).status_code,200)
        self.assertEqual(self.order()['state'],'already_paid')
        self.assertEqual(len(self.grants('owner','verification')),1)
        self.assertEqual(len(db.fetch_all(self.conn,'BillingPurchase',user_id='owner')),1)
        before=db.fetch_one(self.conn,'User',id='owner')
        report=profile_basics_audit.counts(self.conn)
        self.assertEqual((report['incomplete_captured'],report['incomplete_verified'],report['city']),(1,1,1))
        self.assertEqual(before,db.fetch_one(self.conn,'User',id='owner'))

    def test_android_planning_return_reopens_app_only_after_settlement(self):
        for product in ('date_mechanics','relationship_entry'):
            data=self.order(product,reference='lock-1')
            path='/pay/payu/return/'+data['checkout_path'].rsplit('/',1)[1]
            response=self.client.post(path,data=self.fields(data),headers={'User-Agent':'Android'})
            self.assertEqual(response.status_code,303)
            self.assertIn('intent://pay/return?purchase='+data['purchase_id'],response.location)
            self.assertIn('browser_fallback_url',response.location)
            with mock.patch.object(pay_service,'payu_return',side_effect=AssertionError('replayed verification')):
                fallback=self.client.get(path+'?app=missing',headers={'User-Agent':'Android'})
                self.assertEqual(fallback.status_code,200)
                self.assertIn('Back to DhaShu',fallback.get_data(as_text=True))

    def test_hosted_checkout_token_is_bound_and_expires(self):
        data = self.order()
        path = data['checkout_path']
        page = self.client.get(path)
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn('Test payment', html)
        self.assertIn('₹1,999', html)
        self.assertIn('/refund-policy', html)
        self.assertIn('https://test.payu.in/_payment', html)
        self.assertNotIn(SALT, html)
        self.assertEqual(self.client.get(path[:-2] + 'xx').status_code, 404)  # tampered token
        with mock.patch.object(pay_service, 'now', return_value=int(time.time()) + pay_service.TOKEN_SECONDS + 5):
            self.assertEqual(self.client.get(path).status_code, 404)        # expired
        token = path.rsplit('/', 1)[1]
        r = self.client.post('/pay/payu/return/' + token, data=self.fields(data))   # PayU sends the browser back
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn('Payment confirmed', r.get_data(as_text=True))
        self.assertEqual(self.api('offer/verification').json['data']['state'], 'paid')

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
    BASE = {'DHASHU_BILLING_MODE': 'test', 'PAYU_TEST_MERCHANT_KEY': 'testkey', 'PAYU_TEST_MERCHANT_SALT': 's' * 20,
            'RAILWAY_ENVIRONMENT_NAME': 'production'}

    def test_test_mode_is_allowed_in_production_with_test_keys(self):
        self.assertIsNone(catalog.startup_check(self.BASE))

    def test_the_live_payu_key_cannot_be_the_test_key(self):
        with self.assertRaises(RuntimeError) as caught:
            catalog.startup_check({**self.BASE, 'PAYU_MERCHANT_KEY': 'testkey'})
        self.assertIn('PAYU_TEST_MERCHANT_KEY', str(caught.exception))
        self.assertNotIn('testkey', str(caught.exception))

    def test_sandbox_is_refused_in_production(self):
        with self.assertRaises(RuntimeError) as caught:
            catalog.startup_check({**self.BASE, 'DHASHU_BILLING_MODE': 'sandbox'})
        self.assertIn('sandbox', str(caught.exception))

    def test_bypass_is_refused_in_test_and_live(self):
        for value in ('test', 'live'):
            for name in ('DHASHU_PAYMENT_BYPASS', 'DHASHU_FEES_WAIVED'):
                env = {**self.BASE, 'DHASHU_BILLING_MODE': value, name: '1'}
                with self.assertRaises(RuntimeError) as caught:
                    catalog.startup_check(env)
                self.assertIn(name, str(caught.exception))
                self.assertFalse(catalog.payment_bypass(env))

    def test_a_provider_setting_other_than_payu_only_warns(self):
        for value in (catalog.LEGACY_GATEWAY, 'anything'):
            catalog._provider_warned = False
            with self.assertLogs('dhashu.billing_catalog', 'WARNING'):
                self.assertIsNone(catalog.startup_check({**self.BASE, 'DHASHU_PAYMENT_PROVIDER': value}))
        for value in ('', 'payu', catalog.LEGACY_GATEWAY):
            self.assertEqual(catalog.provider_setting({'DHASHU_PAYMENT_PROVIDER': value}), 'payu')

    def test_test_mode_charges_the_catalogue_price(self):
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'test', 'DHASHU_PAYMENT_BYPASS': '0', 'DHASHU_BILLING_TESTERS': ''}):
            price = catalog.price('anyone', 'verification')
        self.assertEqual((price['amount'], price['test_payment']), (199900, True))

    def test_live_mode_charges_the_override_exactly(self):
        env = {'DHASHU_BILLING_MODE': 'live', 'DHASHU_PAYMENT_BYPASS': '0', 'DHASHU_BILLING_TESTERS': '',
               'DHASHU_BILLING_PRICES_JSON': '{"verification":1000}'}
        with mock.patch.dict(os.environ, env):
            price = catalog.price('anyone', 'verification')
        self.assertEqual((price['amount'], price['catalog_amount'], price['test_payment']), (1000, 1000, False))

    def test_both_price_readers_share_the_minimum(self):
        for raw, shown in (('{"verification":99}', 199900), ('{"verification":"1000"}', 199900), ('[1]', 199900), ('{"verification":100}', 100)):
            with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'test', 'DHASHU_PAYMENT_BYPASS': '0', 'DHASHU_BILLING_PRICES_JSON': raw}):
                self.assertEqual(catalog.amount('verification'), shown)
                if shown == 100:
                    self.assertEqual(catalog.price('anyone', 'verification')['amount'], 100)
                else:
                    with self.assertRaises(Exception):
                        catalog.price('anyone', 'verification')       # checkout refuses a broken override


if __name__ == '__main__':
    unittest.main()
