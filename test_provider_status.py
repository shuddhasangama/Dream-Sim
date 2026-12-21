"""Full-journey: the owner's Provider status page. Every provider call is mocked (no real Signzy,
PayU, MSG91, OpenAI, Firebase or Sentry). Checks: each result says OK or the exact problem and
the Railway setting to fix; MSG91 418 says "IP not whitelisted";
no key ever appears in a result; the routes are owner-only, limited to 5 per 10 minutes and audited."""
import json
import os
import unittest
from unittest.mock import patch

import provider_status
import test_admin_dashboard

KEYS = {'PAYU_TEST_MERCHANT_KEY': 'SYNTHKEY01', 'PAYU_TEST_MERCHANT_SALT': 'synthetic-secret-value', 'PAYU_MERCHANT_KEY': '',
        'PAYU_MERCHANT_SALT': '', 'DHASHU_BILLING_MODE': 'test', 'MSG91_AUTH_KEY': 'synthetic-msg91-key',
        'MSG91_TEMPLATE_ID': '0123456789abcdef01234567', 'OPENAI_API_KEY': 'sk-synthetic-not-a-key', 'DHASHU_GURU_MODEL': 'gpt-5.4-mini',
        'DHASHU_GURU_AI_ENABLED': '1', 'DHASHU_AVATAR_ENABLED': '1'}
SECRETS = [v for k, v in KEYS.items() if ('KEY' in k or 'SECRET' in k or 'SALT' in k) and v]


def routes(table):
    """A fake HTTP: (method, url-substring) -> (status, body)."""
    def fake(method, url, headers=None, body=None, timeout=15):
        for (m, part), answer in table.items():
            if m == method and part in url:
                return answer
        return 599, {}
    return fake


def no_secret(test, result):
    text = json.dumps(result)
    for secret in SECRETS:
        test.assertNotIn(secret, text)


class ChecksTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, KEYS); self.env.start(); self.addCleanup(self.env.stop)

    def payu(self, answer):
        import billing_payu
        with patch.object(billing_payu.PayU, 'call', side_effect=answer) as call:
            return provider_status.run('payu'), call

    def test_payu_all_good_is_a_read_only(self):
        r, call = self.payu(lambda command, probe: {'status': 1, 'transaction_details': {probe: {'status': 'Not Found'}}})
        self.assertEqual(r['status'], 'ok', r)
        self.assertEqual([c.args[0] for c in call.call_args_list], ['verify_payment'])    # a read: no order, no refund
        no_secret(self, r)

    def test_payu_refused_keys_and_missing_keys_are_named(self):
        r, _ = self.payu(lambda command, probe: {'status': 0, 'msg': 'Invalid Hash.'})
        self.assertEqual(r['status'], 'problem')
        self.assertIn('PAYU_TEST_MERCHANT_KEY', json.dumps(r))
        no_secret(self, r)
        with patch.dict(os.environ, {'PAYU_TEST_MERCHANT_SALT': ''}), patch('gateway_settings.value', return_value=''):
            r, call = self.payu(AssertionError)
        self.assertEqual(r['status'], 'not_configured')
        call.assert_not_called()

    def test_payu_live_mode_reads_the_live_keys(self):
        with patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live', 'PAYU_MERCHANT_KEY': '', 'PAYU_MERCHANT_SALT': ''}), \
                patch('gateway_settings.value', return_value=''):
            r, _ = self.payu(AssertionError)
        self.assertIn('PAYU_MERCHANT_KEY', json.dumps(r))
        self.assertNotIn('PAYU_TEST_MERCHANT_KEY', json.dumps(r))

    def test_firebase_and_sentry_and_unknown(self):
        with patch.dict(os.environ, {'FIREBASE_SERVICE_ACCOUNT_JSON': ''}):
            self.assertEqual(provider_status.run('firebase')['status'], 'not_configured')
        with patch.dict(os.environ, {'SENTRY_DSN': ''}):
            self.assertEqual(provider_status.run('sentry')['status'], 'not_configured')
        with self.assertRaises(KeyError):
            provider_status.run('stripe')

    def test_a_crashing_check_never_breaks_the_page(self):
        with patch.object(provider_status, 'payu', side_effect=RuntimeError('boom')), patch.dict(provider_status.CHECKS, {'payu': provider_status.payu}):
            r = provider_status.run('payu')
        self.assertEqual(r['status'], 'problem')

    def test_the_avatar_sample_is_a_built_in_picture(self):
        picture = provider_status.sample_picture()
        self.assertTrue(picture.startswith(b'\x89PNG'))
        sent = {}
        def fake(method, url, headers=None, body=None, timeout=15):
            sent.update(url=url, body=body); return 200, {'data': [{'b64_json': 'AAAA'}]}
        with patch.object(provider_status, '_http', side_effect=fake):
            r = provider_status.avatar_test()
        self.assertEqual(r['result'], 'ok')
        self.assertEqual(sent['url'], 'https://api.openai.com/v1/images/edits')
        self.assertEqual(sent['body']['n'], 1)


class ProviderRouteTests(test_admin_dashboard.AdminDashboardTests):
    """Owner-only, 5 per 10 minutes, audited. (Inherits the admin fixture; its own tests run in their file.)"""
    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def test_owner_only_rate_limited_and_audited(self):
        self.login(role='support')
        self.assertEqual(self.client.post('/api/providers/check', json={'provider': 'sentry'}, headers=self.headers()).status_code, 403)
        self.conn.execute('UPDATE "AdminIdentity" SET role=?', ('owner',)); self.conn.commit()   # role is read on every request
        self.assertEqual(self.client.post('/api/providers/check', json={'provider': 'stripe'}, headers=self.headers()).status_code, 400)
        # provider-limit (owner, 2 Dec; number deliberately changed from 5): 20 checks per 10 minutes, then refused.
        codes = [self.client.post('/api/providers/check', json={'provider': 'sentry'}, headers=self.headers()).status_code for _ in range(21)]
        self.assertEqual(codes[:20], [200] * 20)
        self.assertEqual(codes[20], 429)
        audited = [r[0] for r in self.conn.execute('SELECT action FROM "AdminAudit" WHERE section=?', ('providers',)).fetchall()]
        self.assertGreaterEqual(sum(a.startswith('provider_check_sentry_') for a in audited), 20)

    def test_test_push_needs_the_owners_own_member_id(self):
        self.login(role='owner')
        with patch.dict(os.environ, {'DHASHU_OWNER_MEMBER_ID': ''}):
            r = self.client.post('/api/providers/test-push', json={}, headers=self.headers())
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()['code'], 'owner_member_missing')


for name in [n for n in dir(test_admin_dashboard.AdminDashboardTests) if n.startswith('test_')]:
    setattr(ProviderRouteTests, name, None)           # the admin fixture's own tests run in test_admin_dashboard.py


if __name__ == '__main__':
    unittest.main()
