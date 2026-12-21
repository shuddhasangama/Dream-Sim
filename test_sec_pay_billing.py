"""sec-pay (review fixes): billing serialises on the member's own row (no LOCK TABLE),
each PayU notification is applied once, webhook failures raise the payment_webhook_failure alert
while duplicates stay a silent success, and payment status checks can run on provider_jobs.
SQLite + fake gateway; no network."""
import inspect
import json
import os
import threading
import time
import unittest
from unittest.mock import patch

from flask import Flask

import billing_payu
import billing_service as service
import db
import payment_gateway
import payu_webhook
import provider_jobs
import test_auth_postgres as pg
from api_contract import ApiError
from test_billing_service import BillingTests, FakeGateway, _real_by_name

KEY, SALT = 'secpaykey', 'secpay-test-salt'
_Billing = type('_Billing', (BillingTests,), {k: None for k in dir(BillingTests) if k.startswith('test_')})


class MemberLockTests(BillingTests):
    def test_no_table_lock_only_the_members_own_row(self):
        self.assertNotRegex(inspect.getsource(service), r"""['"]LOCK TABLE""")   # no table-lock SQL
        locked = []
        with patch('db.lock_user_rows', side_effect=lambda conn, *ids: locked.append(ids)):
            row = self.purchase()
            self.capture(row)
        self.assertTrue(locked)
        self.assertTrue(all(ids == ('a',) for ids in locked), locked)   # never another member, never empty

    def test_verification_payment_locks_the_member(self):
        import verification_payment
        self.assertNotIn('billing.transaction(conn)', inspect.getsource(verification_payment))


class PayUWebhookTests(_Billing):
    """The PayU webhook with the real PayU gateway (PayU.call answered here) on a test-keyed sandbox."""
    def setUp(self):
        super().setUp()
        p = patch.dict(os.environ, {'PAYU_TEST_MERCHANT_KEY': KEY, 'PAYU_TEST_MERCHANT_SALT': SALT})
        p.start(); self.addCleanup(p.stop)
        p = patch.object(payment_gateway, 'by_name', _real_by_name)
        p.start(); self.addCleanup(p.stop)
        self.txns = {}
        p = patch.object(billing_payu.PayU, 'call', lambda client, command, *v: self.answer(command, *v))
        p.start(); self.addCleanup(p.stop)
        app = Flask('sec-pay-webhook-test')
        payu_webhook.register(app, lambda: self.conn)
        self.client = app.test_client()

    def answer(self, command, *variables):
        if command != 'verify_payment':
            raise AssertionError(command)
        return {'status': 1, 'transaction_details': {variables[0]: self.txns.get(variables[0], {'status': 'Not Found'})}}

    def paid(self, row):
        txnid = row['provider_id']
        self.txns[txnid] = {'txnid': txnid, 'status': 'success', 'unmappedstatus': 'captured', 'mihpayid': '412345678901',
                            'transaction_amount': billing_payu.rupees(row['amount'])}
        fields = {'key': KEY, 'txnid': txnid, 'amount': billing_payu.rupees(row['amount']), 'productinfo': 'Verification',
                  'firstname': 'Member', 'email': 'm@example.com', 'udf1': row['id'], 'udf2': '', 'udf3': '', 'udf4': '', 'udf5': '',
                  'status': 'success', 'unmappedstatus': 'captured', 'mihpayid': '412345678901'}
        return {**fields, 'hash': billing_payu.response_hash(fields, SALT)}

    def post(self, fields):
        return self.client.post('/api/v1/payments/payu/webhook', data=fields)

    def test_failures_alert_with_codes_only(self):
        row = self.purchase()
        fields = self.paid(row)
        with patch('alerts.emit') as emit:
            self.assertEqual(self.post({**fields, 'hash': 'f' * 128}).status_code, 401)
            emit.assert_called_once_with('payment_webhook_failure', reason='invalid_signature', status=401, provider='payu')
        for call in emit.call_args_list:
            self.assertNotIn(row['id'], json.dumps(call.kwargs))
            self.assertNotIn('412345678901', json.dumps(call.kwargs))
        self.assertFalse(service.entitled(self.conn, 'a', 'verification', 'a'))

    def test_duplicate_delivery_is_a_silent_success(self):
        row = self.purchase()
        fields = self.paid(row)
        with patch('alerts.emit') as emit:
            self.assertEqual(self.post(fields).status_code, 200)
            self.assertEqual(self.post(fields).status_code, 200)
        emit.assert_not_called()
        self.assertEqual(len(db.fetch_all(self.conn, 'BillingEntitlement')), 1)
        self.assertEqual(len(db.fetch_all(self.conn, 'BillingEvent')), 1)

    def test_unexpected_error_alerts_and_is_not_swallowed(self):
        row = self.purchase()
        fields = self.paid(row)
        self.client.application.testing = False
        with patch('alerts.emit') as emit, patch.object(service, 'apply_payment', side_effect=RuntimeError('boom')):
            self.assertEqual(self.post(fields).status_code, 500)
        emit.assert_called_once_with('payment_webhook_failure', reason='internal_error', status=500, error='RuntimeError', provider='payu')
        self.assertEqual(db.fetch_all(self.conn, 'BillingEvent'), [])     # not recorded: the retry will apply it


class ReconcileJobTests(BillingTests):
    def gateway_with_capture(self, row):
        FakeGateway.payments = [{'id': '412345678901', 'status': 'captured', 'amount': 100, 'currency': 'INR'}]

    def test_async_check_records_a_job_and_the_worker_asks_the_provider(self):
        row = self.purchase()
        self.gateway_with_capture(row)
        with patch.dict(os.environ, {'DHASHU_ASYNC_BILLING': '1'}), \
                patch.object(service, 'reconcile', wraps=service.reconcile) as inline:
            first = service.request_reconcile(self.conn, 'a', row['id'])
            again = service.request_reconcile(self.conn, 'a', row['id'])
            inline.assert_not_called()                                   # no provider call in the request
            self.assertEqual(first['payment_status'], 'unpaid')
            self.assertEqual(first['job'], again['job'])                 # one job per purchase per window
            jobs = db.fetch_all(self.conn, 'ProviderJob', kind=service.RECONCILE_JOB)
            self.assertEqual([(j['user_id'], j['ref']) for j in jobs], [('a', row['id'])])
            self.assertTrue(provider_jobs.work_one(self.conn, [service.RECONCILE_JOB]))
        self.assertEqual(service.get(self.conn, row['id'])['payment_status'], 'captured')
        self.assertEqual(provider_jobs.status(self.conn, first['job'], 'a')['state'], 'succeeded')
        self.assertIsNone(provider_jobs.status(self.conn, first['job'], 'b'))   # owner-only

    def test_default_reconciles_inline_as_before(self):
        row = self.purchase()
        self.gateway_with_capture(row)
        result = service.request_reconcile(self.conn, 'a', row['id'])
        self.assertNotIn('job', result)
        self.assertEqual(result['payment_status'], 'captured')
        self.assertEqual(db.fetch_all(self.conn, 'ProviderJob'), [])

    def test_job_never_acts_for_another_member_or_environment(self):
        row = self.purchase()
        with patch.object(service, 'reconcile') as inline:
            service._reconcile_job(self.conn, {'user_id': 'b', 'ref': row['id']})
            with patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live_pilot'}):
                service._reconcile_job(self.conn, {'user_id': 'a', 'ref': row['id']})
            service._reconcile_job(self.conn, {'user_id': 'a', 'ref': 'missing'})
        inline.assert_not_called()
        with self.assertRaises(ApiError):
            service.request_reconcile(self.conn, 'b', row['id'])           # not the owner

    def test_worker_registers_the_billing_job(self):
        import bgv_worker  # noqa: F401
        self.assertIn(service.RECONCILE_JOB, provider_jobs.HANDLERS)


@unittest.skipUnless(os.environ.get('AUTH_TEST_POSTGRES_DSN_FILE'), 'No isolated PostgreSQL test instance configured')
class PostgresMemberLockTests(unittest.TestCase):
    connect = pg.PostgresAuthenticationTests.connect
    cleanup = pg.PostgresAuthenticationTests.cleanup

    def setUp(self):
        pg.PostgresAuthenticationTests.setUp(self)
        for uid in ('payer_a', 'payer_b'):
            self.conn.execute('INSERT INTO "User" (id,journey_state,bgv_status) VALUES (%s,%s,%s)',
                              (uid, 'dating', 'verified'))
        p = patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'sandbox', 'DHASHU_BILLING_TESTERS': 'payer_a,payer_b'})
        p.start(); self.addCleanup(p.stop)

    def test_one_members_billing_never_waits_for_another_member(self):
        first, second = self.connect(), self.connect()
        try:
            with service.transaction(first, 'payer_a'):
                result = {}

                def other_member():
                    start = time.monotonic()
                    result['quote'] = service.quote(second, 'payer_b', 'verification', None, 'web')
                    result['seconds'] = time.monotonic() - start
                t = threading.Thread(target=other_member); t.start(); t.join(timeout=5)
                self.assertFalse(t.is_alive(), "payer_b's quote waited on payer_a's billing lock")
                self.assertLess(result['seconds'], 2)
        finally:
            first.close(); second.close()

    def test_the_same_member_is_serialised(self):
        first, second = self.connect(), self.connect()
        try:
            order = []
            with service.transaction(first, 'payer_a'):
                def same_member():
                    service.quote(second, 'payer_a', 'verification', None, 'web')
                    order.append('second')
                t = threading.Thread(target=same_member); t.start(); t.join(timeout=1)
                self.assertTrue(t.is_alive(), "the member's second billing write did not wait")
                order.append('first')
            t.join(timeout=5)
            self.assertEqual(order, ['first', 'second'])
        finally:
            first.close(); second.close()


if __name__ == '__main__':
    unittest.main()
