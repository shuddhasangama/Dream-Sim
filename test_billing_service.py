"""Payment safety regressions: isolated SQLite and a fake PayU gateway, no real charges."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import db
import billing_catalog as catalog
import billing_service as service
import payment_gateway
from api_contract import ApiError


class FakeGateway:
    """Stands in for PayUGateway: no network. status() answers with whatever the test put in payments."""
    name = catalog.PROVIDER
    calls = 0
    payments = []
    refunds = []

    def create_order(self, row):
        type(self).calls += 1
        return 'ds' + row['id'].replace('-', '')[:23]

    def build_checkout(self, row, label):
        return {'provider': self.name, 'description': label}

    def status(self, row):
        return list(type(self).payments)

    def refund(self, row, entry):
        type(self).refunds.append(entry['amount'])
        return {'id': 'R' + str(len(type(self).refunds)), 'status': 'processed'}

    def refund_status(self, row, entry):
        return None

    def call(self, *args):
        return {}


def fake_active(product):
    if catalog.PRODUCTS.get(product, {}).get('recurring'):
        raise ApiError(payment_gateway.GURU_CLOSED, payment_gateway.GURU_CLOSED_MESSAGE, 503)
    return FakeGateway()


_real_by_name = payment_gateway.by_name


def fake_by_name(name):
    return FakeGateway() if name == catalog.PROVIDER else _real_by_name(name)


class BillingTests(unittest.TestCase):
    def setUp(self):
        # Regression coverage for the pre-launch chat and subscription contracts.
        legacy = patch('launch_controls.GUIDED_GURU', False)
        legacy.start()
        self.addCleanup(legacy.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        p = patch.dict(os.environ, {'DATABASE_URL': '', 'DHASHU_BILLING_MODE': 'sandbox', 'DHASHU_PAYMENT_BYPASS': '0',
                                    'DHASHU_BILLING_TESTERS': 'a,b'}, clear=False)
        p.start(); self.addCleanup(p.stop)
        self.conn = db.get_connection(Path(self.temp.name) / 'billing.db')
        self.addCleanup(self.conn.close); db.init_db(self.conn)
        for uid in ('a', 'b', 'outsider'):
            db.insert_row(self.conn, 'User', {'id': uid, 'journey_state': 'dating', 'bgv_status': 'verified'})
        for name, fake in (('active', fake_active), ('by_name', fake_by_name)):
            p = patch.object(payment_gateway, name, fake); p.start(); self.addCleanup(p.stop)
        FakeGateway.calls, FakeGateway.payments, FakeGateway.refunds = 0, [], []

    def purchase(self, product='verification'):
        q = service.quote(self.conn, 'a', product, None, 'web')
        service.checkout(self.conn, 'a', q['id'], accept_recurring=True)
        return service.get(self.conn, q['id'])

    def capture(self, row, **extra):
        payment = {'id': '4' + '0' * 10 + str(len(row['id'])), 'status': 'captured', 'amount': 100, 'currency': 'INR', **extra}
        with service.transaction(self.conn, row['user_id']):
            service.apply_payment(self.conn, service.get(self.conn, row['id']), payment)

    def test_catalog_and_routing(self):
        self.assertEqual(catalog.PRODUCTS['engagement_marriage']['amount'], 199900)
        self.assertEqual(catalog.price('a', 'guru')['amount'], 100)
        self.assertEqual(catalog.price('a', 'guru')['catalog_amount'], 19900)
        self.assertEqual(catalog.route('web'), 'payu')
        for channel in ('ios', 'android'):
            with self.assertRaises(ApiError): catalog.route(channel)
        with self.assertRaises(ApiError): catalog.price('outsider', 'guru')

    def test_duplicate_checkout_and_competing_quotes(self):
        row = self.purchase()
        self.assertEqual(row['provider'], 'payu')
        service.checkout(self.conn, 'a', row['id'])
        self.assertEqual(FakeGateway.calls, 1)
        quote = service.quote(self.conn, 'a', 'verification', None, 'web')
        with self.assertRaises(ApiError): service.checkout(self.conn, 'a', quote['id'])
        self.assertEqual(FakeGateway.calls, 1)

    def test_capture_grants_once_and_wrong_amount_does_not(self):
        row = self.purchase()
        with self.assertRaises(ApiError): self.capture(row, amount=199900)
        self.assertFalse(service.entitled(self.conn, 'a', 'verification', 'a'))
        self.capture(row); self.capture(row)
        self.assertEqual(len(db.fetch_all(self.conn, 'BillingEntitlement')), 1)
        self.assertTrue(service.entitled(self.conn, 'a', 'verification', 'a'))

    def test_ownership(self):
        row = self.purchase()
        with self.assertRaises(ApiError): service.get(self.conn, row['id'], 'b')
        with self.assertRaises(ApiError): service.quote(self.conn, 'a', 'verification', 'b', 'web')
        with self.assertRaises(ApiError): service.quote(self.conn, 'a', 'date_mechanics', 'missing', 'web')

    def test_uncertain_create_is_never_retried(self):
        q = service.quote(self.conn, 'a', 'verification', None, 'web')
        with patch.object(FakeGateway, 'create_order', side_effect=TimeoutError):
            with self.assertRaises(TimeoutError): service.checkout(self.conn, 'a', q['id'])
        self.assertEqual(service.checkout(self.conn, 'a', q['id'])['status'], 'reconciling')
        self.assertEqual(FakeGateway.calls, 0)

    def test_refund_revokes_and_late_capture_cannot_restore(self):
        row = self.purchase(); self.capture(row)
        service.refund(self.conn, row['id'], reason='test', actor='owner')
        self.capture(row)
        self.assertEqual(FakeGateway.refunds, [100])
        self.assertFalse(service.entitled(self.conn, 'a', 'verification', 'a'))
        self.assertEqual(service.get(self.conn, row['id'])['status'], 'refunded')

    def test_guru_checkout_is_not_available_and_cancel_goes_to_support(self):
        q = service.quote(self.conn, 'a', 'guru', None, 'web')
        with self.assertRaises(ApiError) as caught:
            service.checkout(self.conn, 'a', q['id'], accept_recurring=True)
        self.assertEqual(caught.exception.code, 'guru_checkout_unavailable')
        self.assertEqual(FakeGateway.calls, 0)
        with self.assertRaises(ApiError) as caught:
            service.cancel_subscription(self.conn, 'a', q['id'])
        self.assertEqual(caught.exception.code, 'subscription_unavailable')

    def test_environment_separation(self):
        row = self.purchase(); self.capture(row)
        with patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live_pilot'}):
            self.assertFalse(service.entitled(self.conn, 'a', 'verification', 'a'))
            with self.assertRaises(ApiError): service.reconcile(self.conn, 'a', row['id'])

    def test_expired_quote(self):
        q = service.quote(self.conn, 'a', 'verification', None, 'web')
        with patch.object(service.time, 'time', return_value=time.time() + 1800):
            with self.assertRaises(ApiError): service.checkout(self.conn, 'a', q['id'])

    def test_reconciled_refund_does_not_leave_access_active(self):
        row = self.purchase(); self.capture(row)
        self.capture(row, amount_refunded=100)
        self.assertFalse(service.entitled(self.conn, 'a', 'verification', 'a'))

    def test_reconcile_reads_payu(self):
        row = self.purchase()
        FakeGateway.payments = [{'id': '412345678901', 'status': 'captured', 'amount': 100, 'currency': 'INR'}]
        self.assertEqual(service.reconcile(self.conn, 'a', row['id'])['status'], 'paid')
        self.assertTrue(service.entitled(self.conn, 'a', 'verification', 'a'))

    def test_legacy_gateway_purchase_is_kept_but_never_sent_anywhere(self):
        row = self.purchase(); self.capture(row)
        service.update(self.conn, row['id'], provider=catalog.LEGACY_GATEWAY); self.conn.commit()
        self.assertEqual(service.reconcile(self.conn, 'a', row['id'])['status'], 'paid')   # read as it is
        with self.assertRaises(ApiError) as caught:
            service.refund(self.conn, row['id'])
        self.assertEqual(caught.exception.code, 'legacy_gateway')
        self.assertEqual(catalog.provider_name(catalog.LEGACY_GATEWAY), catalog.LEGACY_PROVIDERS[catalog.LEGACY_GATEWAY])

    def test_live_payu_key_is_never_used_outside_live(self):
        import billing_payu
        with patch.dict(os.environ, {'PAYU_MERCHANT_KEY': 'livekey', 'PAYU_MERCHANT_SALT': 'livesalt',
                                     'PAYU_TEST_MERCHANT_KEY': '', 'PAYU_TEST_MERCHANT_SALT': ''}):
            with self.assertRaises(ApiError): billing_payu.PayU()


if __name__ == '__main__': unittest.main()
