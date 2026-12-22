"""security Part 2: payments must be impossible to cheat. Fake PayU only.
A changed signed field, cheaper-product swap, scope IDOR, client flags never unlocking anything,
refunded access locking again, velocity alerts and the owner's counter (codes only)."""
import json
import uuid
from unittest import mock

import db
import payment_guard
import test_payments_flow as flow

_Flow = type('_Flow', (flow.PaymentsFlowTests,), {k: None for k in dir(flow.PaymentsFlowTests) if k.startswith('test_')})


class PaymentAttackTests(_Flow):
    def test_a_changed_signed_field_is_refused(self):
        data = self.order()
        fields = self.fields(data)
        for name, value in (('amount', '1.00'), ('status', 'success '), ('udf1', 'someone-else')):
            r = self.api('orders/' + data['purchase_id'] + '/verify', body={'fields': {**fields, name: value}})
            self.assertEqual((r.status_code, r.json['error']['code']), (400, 'invalid_signature'), name)
        self.assertEqual(self.grants('owner', 'verification'), [])
        r = self.api('orders/' + data['purchase_id'] + '/verify', body={'fields': fields, 'paid': True})
        self.assertEqual(r.status_code, 400)                                         # only the PayU fields are accepted

    def test_paying_a_cheaper_product_cannot_unlock_a_dearer_one(self):
        dear = self.order('verification')                                            # Rs 1,999
        cheap = self.order('date_mechanics', reference='lock-1')                    # Rs 999
        r = self.api('orders/' + dear['purchase_id'] + '/verify', body={'fields': self.fields(cheap)})
        self.assertEqual((r.status_code, r.json['error']['code']), (409, 'payment_mismatch'))
        self.assertEqual(self.grants('owner', 'verification'), [])
        r = self.api('orders', body={'product': 'verification', 'idempotency_key': uuid.uuid4().hex, 'product_price': 'date_mechanics'})
        self.assertEqual(r.status_code, 400)                                         # no extra fields accepted

    def test_another_members_scope_is_refused(self):
        self.assertEqual(self.api('orders', 'stranger', {'product': 'date_mechanics', 'reference': 'lock-1', 'idempotency_key': uuid.uuid4().hex}).status_code, 404)
        self.assertEqual(self.api('orders', body={'product': 'guru', 'reference': 'partner', 'idempotency_key': uuid.uuid4().hex}).status_code, 400)
        self.assertEqual(self.api('orders', body={'product': 'verification', 'reference': 'partner', 'idempotency_key': uuid.uuid4().hex}).status_code, 400)

    def test_client_flags_never_unlock_a_gate(self):
        # Test the payment gate before Friday's unfinished first-date cutoff.
        self.set_clock(day='Thu',hour=12)
        self.conn.execute('DELETE FROM "DatePlan"'); self.conn.commit()
        for flag in ({'paid': True}, {'payment_bypass': True}, {'state': 'paid'}):
            r = self.request('/lock-ins/lock-1/availability', uid='owner', method='PUT', body={'slots': [{'day': 'Sat', 'meal_slot': 'dinner'}], **flag})
            self.assertIn(r.status_code, (400, 403, 409))
        r = self.request('/lock-ins/lock-1/availability', uid='owner', method='PUT', body={'slots': [{'day': 'Sat', 'meal_slot': 'dinner'}]})
        self.assertEqual(r.status_code, 403)                                         # no captured payment, no planning

    def test_members_cannot_refund_and_a_refund_locks_the_step_again(self):
        for path in ('refund', 'orders/x/refund', 'refunds'):
            self.assertIn(self.api(path, body={'purchase_id': 'x'}).status_code, (404, 405))
        data = self.order()
        self.pay(data)
        import billing_service
        billing_service.refund(self.conn, data['purchase_id'], reason='Duplicate charge', actor='owner-admin')
        import billing_refunds
        billing_refunds.refresh(self.conn, data['purchase_id'])                     # PayU reports it processed
        self.assertEqual(self.api('offer/verification').json['data']['state'], 'not_paid')
        r = self.request('/verification/digilocker/sessions', uid='owner', method='POST', body={'request_id': str(uuid.uuid4()), 'consent': True, 'consent_version': 'digilocker-screening-v3'})
        self.assertEqual(r.json['error']['code'], 'verification_payment_required')

    def test_repeated_signature_failures_alert_with_codes_only(self):
        data = self.order()
        fields = self.fields(data)
        pid, oid = fields['mihpayid'], fields['txnid']
        with mock.patch('alerts.emit') as emit:
            for _ in range(3):
                self.api('orders/' + data['purchase_id'] + '/verify', body={'fields': {**fields, 'hash': 'f' * 128}})
        emit.assert_called_with('payment_abuse', kind='payment_signature_invalid', count=3)
        args = json.dumps([c.kwargs for c in emit.call_args_list])
        for secret in ('owner', pid, oid, 'f' * 128):
            self.assertNotIn(secret, args)
        counts = payment_guard.counters(self.conn)
        self.assertEqual(counts['payment_signature_invalid'], {'events': 3, 'members': 1})

    def test_failed_payments_and_unpaid_orders_are_counted(self):
        data = self.order()
        for _ in range(5):
            self.api('orders/' + data['purchase_id'] + '/outcome', body={'outcome': 'failed', 'code': 'BAD_REQUEST_ERROR'})
        self.assertEqual(payment_guard.counters(self.conn)['payment_failed']['events'], 5)
        with mock.patch.dict('os.environ', {'DHASHU_PAY_ALERT_ORDER_UNPAID': '1/3600'}):
            self.order('date_mechanics', reference='lock-1')
        self.assertGreaterEqual(payment_guard.counters(self.conn)['order_unpaid']['events'], 1)

    def test_webhook_signature_failures_are_counted(self):
        fields = self.fields(self.order())
        r = self.webhook({**fields, 'hash': 'f' * 128})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(payment_guard.counters(self.conn)['webhook_signature_invalid']['events'], 1)

    def test_budget_setting_is_validated(self):
        self.assertEqual(payment_guard.budget('payment_failed', {'DHASHU_PAY_ALERT_PAYMENT_FAILED': '9/600'}), (9, 600))
        self.assertEqual(payment_guard.budget('payment_failed', {'DHASHU_PAY_ALERT_PAYMENT_FAILED': 'lots'}), (5, 3600))
