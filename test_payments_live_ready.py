"""dec-pay: real charges (live mode), server-owned amounts, startup refusal of unsafe
production settings, PayU-signed webhooks only. PayU is faked: no network."""
import os
import unittest
from unittest import mock

import billing_catalog
import payment_gateway
import test_billing_api
from api_contract import ApiError
from test_billing_service import _real_by_name

LIVE_ENV = {'RAILWAY_ENVIRONMENT_NAME': 'production', 'DHASHU_BILLING_MODE': 'live', 'PAYU_MERCHANT_KEY': 'livekey1',
            'PAYU_MERCHANT_SALT': 'secret-value'}


class CatalogTests(unittest.TestCase):
    def test_live_charges_the_catalogue_price_to_every_member(self):
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live', 'DHASHU_BILLING_TESTERS': ''}):
            price = billing_catalog.price('anyone', 'verification')
            self.assertEqual((price['amount'], price['catalog_amount'], price['tax_treatment']), (199900, 199900, 'inclusive-total'))
            self.assertTrue(billing_catalog.real_billing('anyone'))
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'sandbox', 'DHASHU_BILLING_TESTERS': 'tester'}):
            self.assertEqual(billing_catalog.price('tester', 'verification')['amount'], 100)     # sandbox unchanged
            with self.assertRaises(ApiError):
                billing_catalog.price('anyone', 'verification')                                  # testers only
            self.assertFalse(billing_catalog.real_billing('anyone'))
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'disabled'}):
            self.assertFalse(billing_catalog.real_billing('anyone'))
            with self.assertRaises(ApiError):
                billing_catalog.price('anyone', 'verification')

    def test_live_gateway_requires_live_keys(self):
        import billing_payu
        test_only = {'DHASHU_BILLING_MODE': 'live', 'PAYU_MERCHANT_KEY': '', 'PAYU_MERCHANT_SALT': '',
                     'PAYU_TEST_MERCHANT_KEY': 'testkey', 'PAYU_TEST_MERCHANT_SALT': 's'}
        with mock.patch.dict(os.environ, test_only):
            with self.assertRaises(ApiError):
                billing_payu.PayU()
        with mock.patch.dict(os.environ, {**test_only, 'PAYU_MERCHANT_KEY': 'livekey', 'PAYU_MERCHANT_SALT': 's'}):
            self.assertIn('secure.payu.in', billing_payu.PayU().checkout_url)


class StartupCheckTests(unittest.TestCase):
    def test_production_refuses_sandbox_and_a_shared_key(self):
        self.assertIsNone(billing_catalog.startup_check(LIVE_ENV))
        self.assertIsNone(billing_catalog.startup_check({**LIVE_ENV, 'DHASHU_BILLING_MODE': 'disabled'}))
        self.assertIsNone(billing_catalog.startup_check({**LIVE_ENV, 'DHASHU_BILLING_MODE': 'test'}))
        for broken, word in (({'PAYU_TEST_MERCHANT_KEY': 'livekey1'}, 'PAYU_TEST_MERCHANT_KEY'),
                             ({'DHASHU_BILLING_MODE': 'sandbox'}, 'sandbox'),
                             ({'DHASHU_BILLING_MODE': 'nonsense'}, 'DHASHU_BILLING_MODE')):
            with self.assertRaises(RuntimeError) as ctx:
                billing_catalog.startup_check({**LIVE_ENV, **broken})
            self.assertIn(word, str(ctx.exception))
            self.assertNotIn('secret-value', str(ctx.exception))                                 # names only, never values
            self.assertNotIn('livekey1', str(ctx.exception))


class LiveRouteTests(unittest.TestCase):
    """The billing API fixture (composition, so its own tests are not re-run), in live
    mode with no testers list."""
    def setUp(self):
        self.f = test_billing_api.BillingApiTests('test_browser_flow_and_owner_isolation')
        self.f.setUp(); self.addCleanup(self.f.doCleanups)
        p = mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live', 'DHASHU_BILLING_TESTERS': '',
                                         'PAYU_MERCHANT_KEY': 'livekey1', 'PAYU_MERCHANT_SALT': 'livesalt1'})
        p.start(); self.addCleanup(p.stop)
        self.client, self.post = self.f.client, self.f.post

    def webhook(self, fields):
        with mock.patch.object(payment_gateway, 'by_name', _real_by_name):
            return self.client.post('/api/v1/payments/payu/webhook', data=fields)

    def test_every_member_buys_at_the_server_price_and_cannot_set_it(self):
        quote = self.post('quotes', {'product': 'verification'})
        self.assertEqual(quote.status_code, 200, quote.json)
        self.assertEqual(quote.json['data']['amount'], 199900)
        self.assertEqual(self.post('quotes', {'product': 'verification', 'amount': 100}).status_code, 400)
        checkout = self.post('purchases/' + quote.json['data']['id'] + '/checkout', {})
        self.assertEqual(checkout.status_code, 200)
        self.assertEqual(checkout.json['data']['checkout']['amount'], 199900)

    def test_the_override_is_the_live_price(self):
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_PRICES_JSON': '{"verification":1000}'}):
            quote = self.post('quotes', {'product': 'verification'})
            self.assertEqual(quote.json['data']['amount'], 1000)
            self.assertEqual(self.client.get('/api/v1/billing/config').json['data']['products']['verification']['amount'], 1000)

    def test_the_simulated_gateway_is_refused_while_real_billing_is_on(self):
        self.assertEqual(self.client.post('/pay/availability/confirm', headers={'Origin': 'http://localhost'}).status_code, 404)

    def test_webhooks_must_carry_payus_hash(self):
        fields = {'key': 'livekey1', 'txnid': 'ds0000000000000000000000001', 'amount': '1999.00', 'status': 'success'}
        self.assertEqual(self.webhook(fields).status_code, 401)                                  # unsigned
        self.assertEqual(self.webhook({**fields, 'hash': 'f' * 128}).status_code, 401)           # wrong hash


if __name__ == '__main__':
    unittest.main()
