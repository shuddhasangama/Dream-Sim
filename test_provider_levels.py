"""provider-levels (owner, 2 Dec 12:16): Provider status in four honest levels (OK / Waiting for client /
Restricted, expected / Problem). MSG91's IP-whitelist answer is "Restricted, expected" only while the web
service's own OTP sends work (non-personal signal: last success / failure time); Razorpay with valid keys
and only Subscriptions / the Guru plan missing is "Waiting for client"; genuine failures stay Problem.
The Overview health strip uses the same levels and calls no provider. Every provider call is mocked."""
import io
import json
import os
import time
import unittest
import urllib.error
from unittest.mock import patch

import db
import delivery_signal
import provider_status
import test_admin_dashboard
import test_msg91_primary
from test_provider_status import KEYS, no_secret, routes

WHITELIST = {('GET', 'type=106'): (200, {'_text': 'Authentication failure'}), ('GET', 'type=4'): (200, {'_text': 'Authentication failure'}),
             ('POST', 'getTemplateVersions'): (401, {})}


class Db(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, KEYS); self.env.start(); self.addCleanup(self.env.stop)
        import sqlite3
        self.conn = sqlite3.connect(':memory:'); self.conn.row_factory = sqlite3.Row; db.init_db(self.conn); self.addCleanup(self.conn.close)

    def msg91(self, table=WHITELIST, conn=True):
        with patch.object(provider_status, '_http', side_effect=routes(table)):
            return provider_status.run('msg91', self.conn if conn else None)


class Msg91LevelTests(Db):
    def test_whitelist_answer_is_restricted_when_the_app_sends_fine(self):
        delivery_signal.record(self.conn, 'msg91', True, now=time.time() - 3600)
        r = self.msg91()
        self.assertEqual((r['status'], r['level'], r['level_label'], r['tone']), ('restricted', 'restricted', 'Restricted, expected', 'amber'))
        self.assertEqual(r['summary'], 'MSG91 only answers the main server (IP whitelist). SMS sending works from the app; this check from admin cannot read the balance.')
        self.assertRegex(r['note'], r'^Last OTP SMS sent successfully: \d{1,2} [A-Z][a-z]{2} \d{4}, \d{1,2}:\d{2} (am|pm) IST$')
        for item in r['items']:
            if not item['ok']:
                self.assertEqual(item['kind'], 'whitelist'); self.assertEqual(item['fix'], '')
        no_secret(self, r)

    def test_whitelist_answer_without_a_recent_send_stays_amber_with_that_note(self):
        r = self.msg91()
        self.assertEqual(r['level'], 'restricted')
        self.assertIn('No OTP SMS was sent successfully in the last 24 h', r['summary'])
        delivery_signal.record(self.conn, 'msg91', True, now=time.time() - 3 * 86400 + 60)   # older than a day
        self.assertIn('last 24 h', self.msg91()['summary'])

    def test_failing_sends_are_a_problem_even_with_the_whitelist_answer(self):
        delivery_signal.record(self.conn, 'msg91', True, now=time.time() - 7200)
        delivery_signal.record(self.conn, 'msg91', False, now=time.time() - 60)
        r = self.msg91()
        self.assertEqual((r['status'], r['level'], r['tone']), ('problem', 'problem', 'red'))
        self.assertEqual(r['summary'], 'OTP SMS sends from the app are failing.')
        self.assertFalse(next(i for i in r['items'] if i['label'] == 'Sending from the app')['ok'])

    def test_418_everywhere_is_the_same_pattern(self):
        r = self.msg91({('GET', 'balance'): (418, {}), ('POST', 'getTemplateVersions'): (418, {})}, conn=False)
        self.assertEqual(r['level'], 'restricted')

    def test_a_200_naming_the_ip_counts_as_the_whitelist_answer(self):
        table = {('GET', 'type=106'): (200, {'_text': 'Your IP address is not whitelisted'}), ('GET', 'type=4'): (200, {'_text': 'Your IP address is not whitelisted'}),
                 ('POST', 'getTemplateVersions'): (200, {'data': [{'template_data': 'Your code is ##OTP##', 'sender_id': 'DHASHU'}]})}
        delivery_signal.record(self.conn, 'msg91', True)
        self.assertEqual(self.msg91(table)['level'], 'restricted')

    def test_genuine_failures_stay_a_problem(self):
        unreadable_only = {('GET', 'type=106'): (200, {'_text': 'oops'}), ('GET', 'type=4'): (200, {'_text': 'oops'}),
                           ('POST', 'getTemplateVersions'): (200, {'data': [{'template_data': 'Your code is ##OTP##'}]})}
        delivery_signal.record(self.conn, 'msg91', True)
        self.assertEqual(self.msg91(unreadable_only)['level'], 'problem')          # no whitelist sign: our problem
        low = {('GET', 'type=106'): (200, {'_text': '20'}), ('GET', 'type=4'): (200, {'_text': '20'}),
               ('POST', 'getTemplateVersions'): (200, {'data': [{'template_data': 'Your code is ##OTP##'}]})}
        self.assertEqual(self.msg91(low)['level'], 'problem')                      # low credits must be fixed
        self.assertEqual(self.msg91({('GET', 'balance'): (500, {}), ('POST', 'getTemplateVersions'): (500, {})})['level'], 'problem')

    def test_all_good_is_ok_and_shows_the_last_send(self):
        good = {('GET', 'balance'): (200, {'_text': '1520'}), ('POST', 'getTemplateVersions'): (200, {'data': [{'template_data': 'Your code is ##OTP##'}]})}
        delivery_signal.record(self.conn, 'msg91', True)
        r = self.msg91(good)
        self.assertEqual(r['level'], 'ok')
        self.assertIn('Last OTP SMS sent successfully', r['note'])


class RazorpayLevelTests(Db):
    def razorpay(self, table, **env):
        with patch.object(provider_status, '_http', side_effect=routes(table)), patch.dict(os.environ, env):
            return provider_status.run('razorpay')

    def test_subscriptions_off_is_waiting_for_client(self):
        r = self.razorpay({('GET', '/v1/orders'): (200, {}), ('GET', '/v1/plans?count'): (401, {})})
        self.assertEqual((r['level'], r['level_label'], r['tone']), ('waiting_client', 'Waiting for client', 'blue'))
        self.assertEqual(r['summary'], "Razorpay Subscriptions is off on the client's account; one-time payments work; Guru subscriptions wait.")
        self.assertTrue(all(i.get('kind') == 'client' for i in r['items'] if not i['ok']))

    def test_plan_not_set_is_waiting_for_client(self):
        r = self.razorpay({('GET', '/v1/orders'): (200, {}), ('GET', '/v1/plans?count'): (200, {})}, RAZORPAY_GURU_PLAN_ID='', RAZORPAY_GURU_TEST_PLAN_ID='')
        self.assertEqual(r['level'], 'waiting_client')
        self.assertIn('RAZORPAY_GURU_PLAN_ID', r['summary'])

    def test_bad_keys_or_a_missing_webhook_secret_are_problems(self):
        self.assertEqual(self.razorpay({('GET', '/v1/orders'): (401, {}), ('GET', '/v1/plans?count'): (401, {})})['level'], 'problem')
        self.assertEqual(self.razorpay({('GET', '/v1/orders'): (200, {}), ('GET', '/v1/plans?count'): (401, {})}, RAZORPAY_WEBHOOK_SECRET='short')['level'], 'problem')
        wrong = {('GET', '/v1/orders'): (200, {}), ('GET', '/v1/plans?count'): (200, {}),
                 ('GET', '/v1/plans/plan_SYNTHETIC199'): (200, {'period': 'yearly', 'interval': 1, 'item': {'amount': 1, 'currency': 'INR'}})}
        self.assertEqual(self.razorpay(wrong)['level'], 'problem')

    def test_every_status_maps_to_one_of_four_levels(self):
        for status, level in (('ok', 'ok'), ('waiting_client', 'waiting_client'), ('restricted', 'restricted'), ('problem', 'problem'), ('not_configured', 'problem'), ('weird', 'problem')):
            self.assertEqual(provider_status.level_of(status), level)
        self.assertEqual(set(provider_status.LEVELS), {'ok', 'waiting_client', 'restricted', 'problem'})
        with patch.object(provider_status, 'razorpay', side_effect=RuntimeError('boom')), patch.dict(provider_status.CHECKS, {'razorpay': provider_status.razorpay}):
            self.assertEqual(provider_status.run('razorpay')['level'], 'problem')


class SignalTests(Db):
    def test_signal_is_non_personal_and_reads_back(self):
        now = int(time.time())
        delivery_signal.record(self.conn, 'msg91', True, now=now - 100)
        delivery_signal.record(self.conn, 'msg91', False, now=now - 50)
        rows = [dict(r) for r in self.conn.execute('SELECT * FROM "AuthThrottle" WHERE id LIKE ?', ('provider-signal:%',)).fetchall()]
        self.assertEqual({r['id'] for r in rows}, {'provider-signal:msg91:sent', 'provider-signal:msg91:failed'})
        self.assertEqual(set(rows[0]), {'id', 'attempts', 'expires_at'})          # no phone, code or provider text anywhere
        s = delivery_signal.last(self.conn, 'msg91', now)
        self.assertEqual((s['last_success'], s['last_failure'], s['failing'], s['recent_success']), (now - 100, now - 50, True, True))
        delivery_signal.record(self.conn, 'msg91', True, now=now)
        self.assertFalse(delivery_signal.last(self.conn, 'msg91', now)['failing'])
        self.assertFalse(delivery_signal.record(self.conn, 'unknown', True))


_Flow = type('_Flow', (test_msg91_primary.Msg91RouteTests,), {k: None for k in dir(test_msg91_primary.Msg91RouteTests) if k.startswith('test_')})


class WebServiceRecordsSendsTests(_Flow):
    def test_a_real_send_and_a_failed_send_are_recorded_without_the_number(self):
        self.assertEqual(self.request('signup/request', '+919812345678', '10.9.8.1').status_code, 202)
        s = delivery_signal.last(self.f.conn, 'msg91')
        self.assertTrue(s['recent_success']); self.assertFalse(s['failing'])
        self.factory.return_value.open.side_effect = urllib.error.HTTPError('u', 401, 'bad key', {}, io.BytesIO(b'{}'))
        later = time.time() + 30                                              # a later send fails
        with patch('delivery_signal.time.time', return_value=later):
            self.assertEqual(self.request('signup/request', '+919812340000', '10.9.8.2').status_code, 503)
        self.assertTrue(delivery_signal.last(self.f.conn, 'msg91', now=later)['failing'])
        stored = json.dumps([dict(r) for r in self.f.conn.execute('SELECT * FROM "AuthThrottle" WHERE id LIKE ?', ('provider-signal:%',)).fetchall()])
        self.assertNotIn('9812345678', stored); self.assertNotIn('9812340000', stored)


class StripAndRouteTests(test_admin_dashboard.AdminDashboardTests):
    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def test_overview_strip_uses_the_same_levels_and_calls_no_provider(self):
        from admin_dashboard import features
        self.login()
        with patch.dict(os.environ, KEYS), patch.object(provider_status, '_http', side_effect=routes({('GET', '/v1/orders'): (200, {}), ('GET', '/v1/plans?count'): (401, {})})):
            self.assertEqual(self.client.post('/api/providers/check', json={'provider': 'razorpay'}, headers=self.headers()).status_code, 200)
        delivery_signal.record(self.conn, 'msg91', True); self.conn.commit()
        with patch.object(provider_status, '_http', side_effect=AssertionError('no provider call on load')), \
             patch('urllib.request.urlopen', side_effect=AssertionError('no provider call on load')):
            chips = {c['key']: c for c in features.health(self.conn)}
            overview = self.client.get('/api/reports/overview').get_json()
            levels = self.client.get('/api/providers/levels').get_json()
        for c in chips.values():
            self.assertIn(c['level'], provider_status.LEVELS)
            self.assertEqual(c['level_label'], provider_status.LEVELS[c['level']]['label'])
        self.assertEqual((chips['provider_razorpay']['tone'], chips['provider_razorpay']['level']), ('blue', 'waiting_client'))
        self.assertIn('Waiting for client · checked', chips['provider_razorpay']['text'])
        self.assertEqual(chips['otp_sms']['level'], 'ok')
        self.assertTrue(any(c['key'] == 'provider_razorpay' for c in overview['health']))
        self.assertEqual(levels['last']['razorpay']['level'], 'waiting_client')

    def test_otp_chip_red_when_sends_fail_and_amber_when_none(self):
        from admin_dashboard import features
        self.assertEqual({c['key']: c for c in features.health(self.conn)}['otp_sms']['tone'], 'amber')
        delivery_signal.record(self.conn, 'msg91', False); self.conn.commit()
        self.assertEqual({c['key']: c for c in features.health(self.conn)}['otp_sms']['tone'], 'red')

    def test_levels_route_is_owner_only(self):
        self.login(role='support')
        self.assertEqual(self.client.get('/api/providers/levels').status_code, 403)


for _name in [n for n in dir(test_admin_dashboard.AdminDashboardTests) if n.startswith('test_')]:
    setattr(StripAndRouteTests, _name, None)


if __name__ == '__main__':
    unittest.main()
