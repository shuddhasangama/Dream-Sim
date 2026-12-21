"""security Part 4: the central per-route rate-limit layer. Member-keyed when signed in,
trusted-IP-keyed when not; the real Retry-After; tunable settings; signature-first webhook
and the auth routes are not double-limited; added latency measured."""
import os
from unittest import mock

import rate_budgets
import test_payments_flow as flow

_Flow = type('_Flow', (flow.PaymentsFlowTests,), {k: None for k in dir(flow.PaymentsFlowTests) if k.startswith('test_')})


class RateBudgetTests(_Flow):
    def test_groups_are_matched_by_path_and_method(self):
        g = rate_budgets.group_for
        self.assertEqual(g('/api/v1/payments/orders', 'POST'), 'payments_write')
        self.assertEqual(g('/api/v1/payments/history', 'GET'), 'member_default')
        self.assertEqual(g('/api/v1/guru/private', 'POST'), 'guru')
        self.assertEqual(g('/api/v1/support/reports', 'POST'), 'report')
        self.assertEqual(g('/api/v1/reach', 'GET'), 'search')
        self.assertEqual(g('/pay/checkout/x', 'GET'), 'pay_page')
        for exempt in ('/api/v1/auth/request', '/api/v1/payments/payu/webhook', '/api/v1/health'):
            self.assertIsNone(g(exempt, 'POST'))

    def test_a_member_budget_refuses_with_the_real_retry_after_and_the_catalogue_code(self):
        with mock.patch.dict(os.environ, {'DHASHU_RATE_MEMBER_DEFAULT': '3/45'}):
            answers = [self.api('history') for _ in range(4)]
        self.assertEqual([a.status_code for a in answers], [200, 200, 200, 429])
        self.assertEqual(answers[3].headers['Retry-After'], '45')
        self.assertEqual(answers[3].json['error']['code'], 'rate_limited')
        self.assertEqual(self.api('history', 'partner').status_code, 200)               # another member has their own budget

    def test_signed_out_requests_are_keyed_on_the_client_ip(self):
        with mock.patch.dict(os.environ, {'DHASHU_RATE_PAY_PAGE': '2/60'}):
            codes = [self.client.get('/pay/checkout/not-a-token', environ_base={'REMOTE_ADDR': '10.70.0.1'}).status_code for _ in range(3)]
            other = self.client.get('/pay/checkout/not-a-token', environ_base={'REMOTE_ADDR': '10.70.0.2'}).status_code
        self.assertEqual(codes[2], 429)
        self.assertNotEqual(other, 429)

    def test_settings_are_validated_and_can_switch_the_layer_off(self):
        self.assertEqual(rate_budgets.budget('guru', True, {'DHASHU_RATE_GURU': '5/60'}), (5, 60))
        self.assertEqual(rate_budgets.budget('guru', True, {'DHASHU_RATE_GURU': 'many'}), (60, 600))
        self.assertIsNone(rate_budgets.budget('uploads', False))
        with mock.patch.dict(os.environ, {'DHASHU_RATE_BUDGETS': '0', 'DHASHU_RATE_MEMBER_DEFAULT': '1/60'}):
            self.assertEqual([self.api('history').status_code for _ in range(3)], [200, 200, 200])

    def test_added_latency_is_small(self):
        result = rate_budgets.measure(self.conn, 100)
        self.assertLess(result['p95_ms'], 50)                                          # SQLite here; PostgreSQL figure in the report
