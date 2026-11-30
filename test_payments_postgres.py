"""security Part 2.4: payment races on a disposable localhost PostgreSQL. Two devices, double
taps, two verify calls, verify + webhook at the same moment: exactly one order, one captured
payment and one entitlement. Razorpay is the in-memory fake (no network)."""
import concurrent.futures
import json
import os
import time
import unittest
import uuid
from unittest import mock

from flask import Flask

import billing_service
import db
import pay_service
import test_auth_postgres as pg
from billing_razorpay import Razorpay
from test_payments_flow import ENV, WEBHOOK_SECRET, FakeRazorpay, sign


@unittest.skipUnless(os.environ.get('AUTH_TEST_POSTGRES_DSN_FILE'), 'No isolated PostgreSQL configured')
class PostgresPaymentRaceTests(unittest.TestCase):
    connect = pg.PostgresAuthenticationTests.connect
    cleanup = pg.PostgresAuthenticationTests.cleanup

    def setUp(self):
        pg.PostgresAuthenticationTests.setUp(self)
        env = mock.patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.fake = FakeRazorpay()
        call = mock.patch.object(Razorpay, 'call', lambda gateway, method, path, body=None: self.fake.call(gateway, method, path, body))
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
        self.assertEqual(self.fake.creates, 1)

    def test_two_verify_calls_record_one_capture_and_one_grant(self):
        data = self.order()
        oid = data['checkout']['order_id']
        pid, signature = self.fake.pay_order(oid)
        body = {'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': signature}
        results = self.together(*[lambda c: pay_service.verify(c, 'owner', data['purchase_id'], body) for _ in range(3)])
        self.assertTrue(all(isinstance(r, dict) and r['state'] == 'paid' for r in results), results)
        self.assertEqual(len(self.grants()), 1)
        row = db.fetch_one(self.conn, 'BillingPurchase', id=data['purchase_id'])
        self.assertEqual((row['payment_status'], row['payment_id']), ('captured', pid))

    def test_verify_and_webhook_at_the_same_moment_grant_once(self):
        data = self.order()
        oid = data['checkout']['order_id']
        pid, signature = self.fake.pay_order(oid)
        raw = json.dumps({'created_at': int(time.time()), 'event': 'payment.captured', 'payload': {'payment': {'entity': self.fake.payments[pid]}}}).encode()
        verify = lambda c: pay_service.verify(c, 'owner', data['purchase_id'], {'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': signature})
        hook = lambda c: billing_service.webhook(c, raw, sign(raw.decode(), WEBHOOK_SECRET), 'evt_race')
        twice = lambda c: billing_service.webhook(c, raw, sign(raw.decode(), WEBHOOK_SECRET), 'evt_race')
        self.together(verify, hook, twice)
        self.assertEqual(len(self.grants()), 1)
        self.assertEqual(len(db.fetch_all(self.conn, 'BillingEvent', purchase_id=data['purchase_id'])), 1)

    def test_a_test_mode_payment_never_opens_a_live_gate(self):
        data = self.order()
        oid = data['checkout']['order_id']
        pid, signature = self.fake.pay_order(oid)
        with self.app.app_context():
            pay_service.verify(self.conn, 'owner', data['purchase_id'], {'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': signature})
        self.assertTrue(billing_service.entitled(self.conn, 'owner', 'verification', 'owner'))
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live', 'RAZORPAY_KEY_ID': 'rzp_live_x'}):
            self.assertFalse(billing_service.entitled(self.conn, 'owner', 'verification', 'owner'))   # mode is stored per purchase
