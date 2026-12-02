"""guru-testers (owner, 2 Dec): DHASHU_GURU_TESTERS lets listed members use Guru without a subscription
in TEST billing only. Live billing ignores the list, and startup is refused when both are set. No
purchase or receipt row is made for a tester. No provider is called (network refused, AI off)."""
import os
import unittest
from unittest import mock

from cryptography.fernet import Fernet

import pay_service
import prod_guard
import test_payments_flow

_Flow = type('_Flow', (test_payments_flow.PaymentsFlowTests,),
             {k: None for k in dir(test_payments_flow.PaymentsFlowTests) if k.startswith('test_')})
MESSAGE = {'action': 'message', 'topic': 'values', 'text': 'hello', 'request_id': 'tester-1'}


class GuruTesterTests(_Flow):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {'DHASHU_GURU_ENABLED': '1', 'DHASHU_GURU_ENCRYPTION_KEY': Fernet.generate_key().decode(),
                                           'DHASHU_GURU_AI_ENABLED': '0', 'OPENAI_API_KEY': ''})
        env.start(); self.addCleanup(env.stop)
        net = mock.patch('urllib.request.urlopen', side_effect=AssertionError('no provider may be called'))
        net.start(); self.addCleanup(net.stop)

    def purchases(self):
        return self.conn.execute('SELECT COUNT(*) FROM "BillingPurchase" WHERE product = ?', ('guru',)).fetchone()[0]

    def test_a_listed_tester_uses_guru_in_test_mode_without_a_purchase(self):
        before = self.purchases()
        with mock.patch.dict(os.environ, {'DHASHU_GURU_TESTERS': ' someone_else , owner '}):
            access = pay_service.guru_access(self.conn, 'owner')
            self.assertEqual(access, {'required': False, 'state': 'tester', 'locked': False, 'tester': True})
            topic = self.request('/guru/state', uid='owner').json['data']['topics'][0]['id']   # a topic open at this stage
            r = self.request('/guru/private', uid='owner', method='POST', body={**MESSAGE, 'topic': topic})
            self.assertEqual(r.status_code, 200, r.json)
            self.assertTrue(r.json['data']['history'])                                       # the message was answered
            state = self.request('/guru/state', uid='owner').json['data']
            self.assertTrue(state['subscription']['tester'])
            history = self.api('guru')
        self.assertEqual(self.purchases(), before)                                  # no purchase, so no receipt
        self.assertNotIn('guru', {p['product'] for p in pay_service.history(self.conn, 'owner')['payments']})
        self.assertIsNotNone(history)

    def test_a_member_not_on_the_list_still_sees_the_subscribe_offer(self):
        with mock.patch.dict(os.environ, {'DHASHU_GURU_TESTERS': 'someone_else'}):
            access = pay_service.guru_access(self.conn, 'owner')
            self.assertEqual((access['state'], access['locked']), ('not_subscribed', True))
            self.assertIn('offer', access)
            r = self.request('/guru/private', uid='owner', method='POST', body=MESSAGE)
        self.assertEqual((r.status_code, r.json['error']['code']), (402, 'guru_subscription_required'))

    def test_the_list_is_ignored_in_live_billing(self):
        with mock.patch.dict(os.environ, {'DHASHU_GURU_TESTERS': 'owner', 'DHASHU_BILLING_MODE': 'live'}):
            access = pay_service.guru_access(self.conn, 'owner')
        self.assertTrue(access['locked'])
        self.assertNotIn('tester', access)

    def test_bad_values_are_ignored_and_empty_means_nobody(self):
        self.assertEqual(pay_service.guru_testers({'DHASHU_GURU_TESTERS': ''}), set())
        self.assertEqual(pay_service.guru_testers({'DHASHU_GURU_TESTERS': ' , ,'}), set())
        self.assertEqual(pay_service.guru_testers({'DHASHU_GURU_TESTERS': 'su_907ff5744d19, not an id!, <x>, ' + 'a' * 65 + ',owner'}),
                         {'su_907ff5744d19', 'owner'})
        with mock.patch.dict(os.environ, {'DHASHU_GURU_TESTERS': 'owner extra'}):
            self.assertTrue(pay_service.guru_access(self.conn, 'owner')['locked'])


class GuruTesterStartupTests(unittest.TestCase):
    def test_startup_refuses_testers_with_live_billing_and_names_the_setting(self):
        with self.assertLogs('dhashu.prod_guard', 'ERROR') as log, self.assertRaises(RuntimeError) as refused:
            prod_guard.assert_safe_startup({'DHASHU_GURU_TESTERS': 'su_907ff5744d19', 'DHASHU_BILLING_MODE': 'live'})
        self.assertIn('DHASHU_GURU_TESTERS', str(refused.exception))
        self.assertIn('DHASHU_GURU_TESTERS', log.output[0])
        self.assertNotIn('su_907ff5744d19', log.output[0] + str(refused.exception))   # the setting's name, never its value
        prod_guard.assert_safe_startup({'DHASHU_GURU_TESTERS': 'su_907ff5744d19', 'DHASHU_BILLING_MODE': 'test'})
        prod_guard.assert_safe_startup({'DHASHU_GURU_TESTERS': '', 'DHASHU_BILLING_MODE': 'live'})
        prod_guard.assert_safe_startup({'DHASHU_GURU_TESTERS': 'su_907ff5744d19', 'DHASHU_BILLING_MODE': 'test', 'RAILWAY_ENVIRONMENT': 'production'})


if __name__ == '__main__':
    unittest.main()
