"""security Part 2.4: payment races on a disposable localhost PostgreSQL. Two devices, double
taps, two verify calls, verify + webhook at the same moment: exactly one order, one captured
payment and one entitlement. PayU is the in-memory fake (no network)."""
import concurrent.futures
import os
import unittest
import uuid
from unittest import mock

from flask import Flask

import billing_payu
import billing_service
import db
import pay_service
import payu_webhook
import test_auth_postgres as pg
from test_payments_flow import ENV, FakePayU


@unittest.skipUnless(os.environ.get('AUTH_TEST_POSTGRES_DSN_FILE'), 'No isolated PostgreSQL configured')
class PostgresPaymentRaceTests(unittest.TestCase):
    connect = pg.PostgresAuthenticationTests.connect
    cleanup = pg.PostgresAuthenticationTests.cleanup

    def setUp(self):
        pg.PostgresAuthenticationTests.setUp(self)
        self.conn.execute('UPDATE "User" SET stats_json=%s WHERE id=%s',
                          ('{"age":30,"gender":"female","city":"Bangalore"}', 'owner'))
        env = mock.patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.fake = FakePayU()
        call = mock.patch.object(billing_payu.PayU, 'call', lambda client, command, *v: self.fake.call(command, *v))
        call.start(); self.addCleanup(call.stop)
        self.app = Flask(__name__); self.app.secret_key = 'race-test-secret-key-at-least-32-characters'

    def together(self, *fns):
        def run(fn):
            conn = self.connect()
            try:
                with self.app.app_context():
                    try:
                        return fn(conn)
                    except Exception as exc:          # noqa: BLE001 - a refused duplicate is a valid outcome
                        return exc
            finally:
                conn.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(fns)) as pool:
            return list(pool.map(run, fns))

    def order(self, conn=None, key=None):
        with self.app.app_context():
            return pay_service.create_order(conn or self.conn, 'owner', 'verification', None, key or uuid.uuid4().hex)

    def grants(self):
        return [r for r in db.fetch_all(self.conn, 'BillingEntitlement', user_id='owner') if r['active']]

    def test_double_tap_and_two_devices_create_one_order(self):
        results = self.together(*[lambda c: self.order(c) for _ in range(4)])
        ids = {r['purchase_id'] for r in results if isinstance(r, dict) and r.get('purchase_id')}
        self.assertEqual(len(ids), 1, results)
        self.assertEqual(len(db.fetch_all(self.conn, 'BillingPurchase', user_id='owner')), 1)

    def fields(self, data):
        row = db.fetch_one(self.conn, 'BillingPurchase', id=data['purchase_id'])
        return self.fake.pay(row['provider_id'], row['amount'], row['id'])

    def test_two_verify_calls_record_one_capture_and_one_grant(self):
        data = self.order()
        fields = self.fields(data)
        results = self.together(*[lambda c: pay_service.verify(c, 'owner', data['purchase_id'], fields) for _ in range(3)])
        self.assertTrue(all(isinstance(r, dict) and r['state'] == 'paid' for r in results), results)
        self.assertEqual(len(self.grants()), 1)
        row = db.fetch_one(self.conn, 'BillingPurchase', id=data['purchase_id'])
        self.assertEqual((row['payment_status'], row['payment_id']), ('captured', fields['mihpayid']))

    def test_verify_and_webhook_at_the_same_moment_grant_once(self):
        data = self.order()
        fields = self.fields(data)
        verify = lambda c: pay_service.verify(c, 'owner', data['purchase_id'], fields)
        hook = lambda c: payu_webhook.handle(c, dict(fields))
        self.together(verify, hook, hook)
        self.assertEqual(len(self.grants()), 1)
        self.assertEqual(len(db.fetch_all(self.conn, 'BillingEvent', purchase_id=data['purchase_id'])), 1)

    def test_a_test_mode_payment_never_opens_a_live_gate(self):
        data = self.order()
        with self.app.app_context():
            pay_service.verify(self.conn, 'owner', data['purchase_id'], self.fields(data))
        self.assertTrue(billing_service.entitled(self.conn, 'owner', 'verification', 'owner'))
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live', 'PAYU_MERCHANT_KEY': 'livekey', 'PAYU_MERCHANT_SALT': 'livesalt'}):
            self.assertFalse(billing_service.entitled(self.conn, 'owner', 'verification', 'owner'))   # mode is stored per purchase
