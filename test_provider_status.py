"""Full-journey: the owner's Provider status page. Every provider call is mocked (no real Signzy,
Razorpay, MSG91, OpenAI, Firebase or Sentry). Checks: each result says OK or the exact problem and
the Railway setting to fix; Subscriptions off is named plainly; MSG91 418 says "IP not whitelisted";
no key ever appears in a result; the routes are owner-only, limited to 5 per 10 minutes and audited."""
import json
import os
import unittest
from unittest.mock import patch

import provider_status
import test_admin_dashboard

KEYS = {'RAZORPAY_KEY_ID': 'rzp_test_SYNTHETICKEY01', 'RAZORPAY_KEY_SECRET': 'synthetic-secret-value', 'RAZORPAY_WEBHOOK_SECRET': 'w' * 20,
        'RAZORPAY_GURU_PLAN_ID': 'plan_SYNTHETIC199', 'DHASHU_BILLING_MODE': 'test', 'MSG91_AUTH_KEY': 'synthetic-msg91-key',
        'MSG91_TEMPLATE_ID': '0123456789abcdef01234567', 'OPENAI_API_KEY': 'sk-synthetic-not-a-key', 'DHASHU_GURU_MODEL': 'gpt-5.4-mini',
        'DHASHU_GURU_AI_ENABLED': '1', 'DHASHU_AVATAR_ENABLED': '1'}
SECRETS = [v for k, v in KEYS.items() if 'KEY' in k or 'SECRET' in k]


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

    def test_razorpay_all_good(self):
        table = {('GET', '/v1/orders'): (200, {'items': []}), ('GET', '/v1/plans?count'): (200, {'items': []}),
                 ('GET', '/v1/plans/plan_SYNTHETIC199'): (200, {'period': 'monthly', 'interval': 1, 'item': {'amount': 19900, 'currency': 'INR'}})}
        with patch.object(provider_status, '_http', side_effect=routes(table)):
            r = provider_status.run('razorpay')
        self.assertEqual(r['status'], 'ok', r)
        no_secret(self, r)

    def test_razorpay_subscriptions_off_is_named_plainly(self):
        table = {('GET', '/v1/orders'): (200, {}), ('GET', '/v1/plans?count'): (401, {'error': {'code': 'BAD_REQUEST_ERROR'}})}
        with patch.object(provider_status, '_http', side_effect=routes(table)):
            r = provider_status.run('razorpay')
        # provider-levels (owner, 2 Dec 12:16; deliberately changed from 'problem'): keys valid and only the
        # client's Subscriptions switch off is "Waiting for client", not a red Problem. Still never 'ok'.
        self.assertEqual(r['status'], 'waiting_client')
        self.assertEqual(r['level_label'], 'Waiting for client')
        subs = next(i for i in r['items'] if i['label'] == 'Subscriptions enabled')
        self.assertIn('Subscriptions is off in the Razorpay account', subs['detail'])
        self.assertIn('enable Subscriptions', subs['fix'])
        no_secret(self, r)

    def test_razorpay_wrong_plan_and_mode_mismatch(self):
        table = {('GET', '/v1/orders'): (200, {}), ('GET', '/v1/plans?count'): (200, {}),
                 ('GET', '/v1/plans/plan_SYNTHETIC199'): (200, {'period': 'yearly', 'interval': 1, 'item': {'amount': 199000, 'currency': 'INR'}})}
        with patch.object(provider_status, '_http', side_effect=routes(table)), patch.dict(os.environ, {'RAZORPAY_KEY_ID': 'rzp_live_x'}):
            r = provider_status.run('razorpay')
        labels = {i['label']: i for i in r['items']}
        self.assertFalse(labels['Mode matches the key']['ok'])
        self.assertFalse(labels['Guru plan is ₹199 monthly INR']['ok'])
        self.assertEqual(labels['Guru plan is ₹199 monthly INR']['fix'].split()[0], 'Create')

    def test_msg91_balance_template_and_418(self):
        table = {('GET', 'type=106'): (200, {'_text': '1520'}), ('GET', 'type=4'): (200, {'_text': '120'}),
                 ('POST', 'getTemplateVersions'): (200, {'data': [{'template_data': 'Your DhaShu code is ##OTP##', 'sender_id': 'DHASHU', 'DLT_TE_ID': '1207000000000000000'}]})}
        with patch.object(provider_status, '_http', side_effect=routes(table)):
            r = provider_status.run('msg91')
        labels = {i['label']: i for i in r['items']}
        self.assertTrue(labels['OTP route (106)']['ok'])
        self.assertFalse(labels['Transactional route (4)']['ok'])          # below 500: a warning
        self.assertIn('below 500', labels['Transactional route (4)']['detail'])
        self.assertIn('Sender ID: DHASHU', labels['OTP template']['detail'])
        self.assertIn('DLT template ID: 1207000000000000000', labels['OTP template']['detail'])
        no_secret(self, r)
        with patch.object(provider_status, '_http', side_effect=routes({('GET', 'balance'): (418, {}), ('POST', 'getTemplateVersions'): (418, {})})):
            r = provider_status.run('msg91')
        self.assertTrue(all('IP not whitelisted' in i['detail'] for i in r['items'] if not i['ok']))

    def test_openai_text_greeting_and_each_problem(self):
        ok = {'status': 'completed', 'output': [{'type': 'reasoning'}, {'type': 'message', 'content': [{'type': 'output_text', 'text': 'Welcome to DhaShu, Asha!'}]}]}
        sent = {}
        def fake(method, url, headers=None, body=None, timeout=15):
            sent.update(body=body, timeout=timeout); return 200, ok
        with patch.object(provider_status, '_http', side_effect=fake):
            r = provider_status.run('openai_text', owner_first_name='Asha Rao')
        self.assertEqual(r['status'], 'ok')
        self.assertEqual(r['items'][0]['detail'], 'Welcome to DhaShu, Asha!')
        self.assertEqual((sent['body']['max_output_tokens'], sent['body']['store'], sent['body']['reasoning']), (300, False, {'effort': 'low'}))
        self.assertIn('Asha', sent['body']['input'])
        for code, word, fix in ((401, 'invalid', 'OPENAI_API_KEY'), (404, 'not found', 'DHASHU_GURU_MODEL'), (429, 'quota', 'billing'), (0, 'Timed out', 'Try again')):
            with patch.object(provider_status, '_http', return_value=(code, {})):
                r = provider_status.run('openai_text', owner_first_name='Asha')
            self.assertIn(word, r['items'][0]['detail']); self.assertIn(fix, r['items'][0]['fix'])
            no_secret(self, r)
        with patch.dict(os.environ, {'DHASHU_GURU_AI_ENABLED': '0'}):
            self.assertEqual(provider_status.run('openai_text')['status'], 'not_configured')

    def test_openai_images_checks_reachability_and_generates_nothing(self):
        calls = []
        def fake(method, url, headers=None, body=None, timeout=15):
            calls.append((method, url)); return 200, {'id': 'gpt-image-2'}
        with patch.object(provider_status, '_http', side_effect=fake):
            r = provider_status.run('openai_images')
        self.assertEqual(r['status'], 'ok')
        self.assertEqual(calls, [('GET', 'https://api.openai.com/v1/models/gpt-image-2')])      # a lookup, never images/edits

    def test_firebase_and_sentry_and_unknown(self):
        with patch.dict(os.environ, {'FIREBASE_SERVICE_ACCOUNT_JSON': ''}):
            self.assertEqual(provider_status.run('firebase')['status'], 'not_configured')
        with patch.dict(os.environ, {'SENTRY_DSN': ''}):
            self.assertEqual(provider_status.run('sentry')['status'], 'not_configured')
        with self.assertRaises(KeyError):
            provider_status.run('stripe')

    def test_a_crashing_check_never_breaks_the_page(self):
        with patch.object(provider_status, 'razorpay', side_effect=RuntimeError('boom')), patch.dict(provider_status.CHECKS, {'razorpay': provider_status.razorpay}):
            r = provider_status.run('razorpay')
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
