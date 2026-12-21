"""guru-admin (owner, 2 Dec 12:11): Admin › Guru, free access given in admin, and the Paid / Free switch.

Rule order (after verification, which the Guru routes check unchanged): free for everyone -> an active
free-access gift -> env tester (test billing only) -> subscription. Gifts and the switch apply in test
AND live billing and are never purchases, receipts or revenue. Switching to Free never cancels or
refunds a subscription (Guru subscriptions are not sold now; earlier ones are kept as legacy rows). PayU is
the payments test double; no provider is called (network refused, AI off); push is faked where a note is expected.
"""
import json
import os
import time
import unittest
import uuid
from unittest import mock

from cryptography.fernet import Fernet

import db
import guru_admin
import pay_service
import test_admin_dashboard
import test_payments_flow
from api_contract import ApiError

_Flow = type('_Flow', (test_payments_flow.PaymentsFlowTests,),
             {k: None for k in dir(test_payments_flow.PaymentsFlowTests) if k.startswith('test_')})
_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})
MESSAGE = {'action': 'message', 'topic': 'values', 'text': 'hello', 'request_id': 'guru-admin-1'}
REASON = 'Owner gift for the launch pilot.'


class AccessRuleTests(_Flow):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {'DHASHU_GURU_ENABLED': '1', 'DHASHU_GURU_ENCRYPTION_KEY': Fernet.generate_key().decode(),
                                           'DHASHU_GURU_AI_ENABLED': '0', 'OPENAI_API_KEY': '', 'DHASHU_GURU_TESTERS': ''})
        env.start(); self.addCleanup(env.stop)
        net = mock.patch('urllib.request.urlopen', side_effect=AssertionError('no provider may be called'))
        net.start(); self.addCleanup(net.stop)
        guru_admin.clear_cache(); self.addCleanup(guru_admin.clear_cache)
        self.pushes = []
        push = mock.patch('push_service.notify', side_effect=lambda conn, uid, event, ref='': self.pushes.append((uid, event, ref)) or 'job')
        push.start(); self.addCleanup(push.stop)

    def purchases(self):
        return self.conn.execute('SELECT COUNT(*) FROM "BillingPurchase" WHERE product = ?', ('guru',)).fetchone()[0]

    def access(self, uid='owner', mode='test', **env):
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': mode, **env}):
            guru_admin.clear_cache()
            return pay_service.guru_access(self.conn, uid)

    def chat(self, uid='owner'):
        topic = self.request('/guru/state', uid=uid).json['data']['topics'][0]['id']
        return self.request('/guru/private', uid=uid, method='POST', body={**MESSAGE, 'topic': topic, 'request_id': uuid.uuid4().hex})

    def test_paid_is_the_default(self):
        self.assertEqual(guru_admin.access_mode(self.conn), 'paid')
        for mode in ('test', 'live'):
            self.assertEqual(self.access(mode=mode)['state'], 'not_subscribed')

    def test_free_for_everyone_opens_guru_in_test_and_live_and_back_to_paid_shows_the_offer(self):
        before = self.purchases()
        out = guru_admin.set_mode(self.conn, 'free_for_all', 'Launch week: Guru free for everyone.', 'admin1')
        self.assertEqual(out['mode'], 'free_for_all')
        for mode in ('test', 'live'):
            self.assertEqual(self.access(mode=mode), {'required': False, 'state': 'free_for_all', 'locked': False, 'free_for_all': True})
        r = self.chat()
        self.assertEqual(r.status_code, 200, r.json)                         # answered, no subscription needed
        self.assertEqual(self.purchases(), before)                           # never a purchase or receipt
        with self.assertRaises(ApiError):
            guru_admin.set_mode(self.conn, 'free_for_all', 'Pressed twice by mistake here.', 'admin1')
        later = int(time.time()) + 600                                    # 10 minutes after the chat
        with mock.patch('time.time', return_value=later):
            guru_admin.set_mode(self.conn, 'paid', 'Launch week is over, back to paid.', 'admin1')
            self.assertEqual(self.access()['state'], 'free_ending')          # the chat in progress may finish
            self.assertEqual([p[1] for p in self.pushes], ['guru_now_paid'])  # one note, only to the member who used it
        with mock.patch('time.time', return_value=later + guru_admin.FREE_ENDING_SECONDS + 5):
            access = self.access()
        self.assertEqual((access['state'], access['locked']), ('not_subscribed', True))
        self.assertIn('offer', access)
        history = guru_admin.mode_history(self.conn)
        self.assertEqual([h['mode'] for h in history], ['paid', 'free_for_all'])
        self.assertEqual(history[1]['reason'], 'Launch week: Guru free for everyone.')

    def test_switching_to_free_never_cancels_or_refunds_a_subscription(self):
        now = int(time.time())
        data, sid = self.subscribe(now + 30 * 86400)
        row = lambda: self.conn.execute('SELECT status, refund_status, cancel_requested FROM "BillingPurchase" WHERE id = ?', (data['purchase_id'],)).fetchone()   # noqa: E731
        before = tuple(row())
        out = guru_admin.set_mode(self.conn, 'free_for_all', 'Free week for every member now.', 'admin1')
        self.assertEqual(out['active_subscribers'], 1)
        self.assertEqual(tuple(row()), before)
        self.assertEqual((self.fake.txns, self.fake.refunds), ({}, {}))      # nothing sent to any gateway
        guru_admin.set_mode(self.conn, 'paid', 'Free week ended, back to paid.', 'admin1')
        self.assertEqual(self.access()['state'], 'active')                   # the subscriber simply carries on

    def test_a_gift_opens_guru_in_test_and_live_and_closes_when_it_ends_or_is_removed(self):
        before = self.purchases()
        out = guru_admin.grant(self.conn, 'owner', 'admin1', REASON, days=30)
        for mode in ('test', 'live'):
            access = self.access(mode=mode)
            self.assertEqual((access['state'], access['free_access'], access['ends_at']), ('free_access', True, out['ends_at']))
        self.assertEqual(self.chat().status_code, 200)
        self.assertEqual(self.purchases(), before)
        self.assertNotIn('guru', {p['product'] for p in pay_service.history(self.conn, 'owner')['payments']})
        self.assertEqual(self.access('partner')['state'], 'not_subscribed')   # never another member's gift
        with mock.patch('time.time', return_value=out['ends_at'] + 1):
            self.assertEqual(self.access()['state'], 'not_subscribed')
            self.assertEqual(guru_admin.sweep_ended(self.conn), 1)
            self.assertEqual(guru_admin.sweep_ended(self.conn), 0)           # the ended note goes once
        self.assertEqual([p[1] for p in self.pushes], ['guru_free_ended'])
        guru_admin.revoke(self.conn, 'owner', 'admin1', 'Replacing it with an open-ended gift.')   # (real time: still active)
        self.assertEqual([p[1] for p in self.pushes], ['guru_free_ended'])                        # never a second note for one gift
        guru_admin.grant(self.conn, 'owner', 'admin1', REASON, until_removed=True, is_owner=True)
        self.assertEqual(self.access()['ends_at'], None)
        guru_admin.revoke(self.conn, 'owner', 'admin1', 'Pilot finished, gift removed.')
        self.assertEqual(self.access()['state'], 'not_subscribed')

    def test_gift_bounds(self):
        for days in (0, 366, '30', None):
            with self.assertRaises(ApiError):
                guru_admin.grant(self.conn, 'owner', 'admin1', REASON, days=days)
        # quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): a reason is optional with no minimum; only more than 1,000 characters is refused.
        for reason in ('x' * 1001,):
            with self.assertRaises(ApiError):
                guru_admin.grant(self.conn, 'owner', 'admin1', reason, days=30)
        with self.assertRaises(ApiError):
            guru_admin.grant(self.conn, 'owner', 'admin1', REASON, until_removed=True, is_owner=False)
        guru_admin.grant(self.conn, 'owner', 'admin1', REASON, days=365)
        with self.assertRaises(ApiError) as ctx:
            guru_admin.grant(self.conn, 'owner', 'admin1', REASON, days=10)  # one gift at a time
        self.assertEqual(ctx.exception.status, 409)
        with self.assertRaises(ApiError):
            guru_admin.grant(self.conn, 'nobody_here', 'admin1', REASON, days=10)

    def test_rule_order(self):
        guru_admin.grant(self.conn, 'owner', 'admin1', REASON, days=30)
        self.assertEqual(self.access(DHASHU_GURU_TESTERS='owner')['state'], 'free_access')        # gift before env tester
        guru_admin.set_mode(self.conn, 'free_for_all', 'Everyone free for the festival.', 'admin1')
        self.assertEqual(self.access()['state'], 'free_for_all')                                  # switch before gift
        guru_admin.set_mode(self.conn, 'paid', 'Festival over, paid again now.', 'admin1')
        guru_admin.revoke(self.conn, 'owner', 'admin1', 'Moving to the env tester list.')
        with mock.patch('time.time', return_value=int(time.time()) + guru_admin.FREE_ENDING_SECONDS + 60):
            self.assertEqual(self.access(DHASHU_GURU_TESTERS='owner')['state'], 'tester')         # tester in test mode
            self.assertTrue(self.access(mode='live', DHASHU_GURU_TESTERS='owner')['locked'])      # live ignores the env list

    def test_verification_is_still_required(self):
        guru_admin.set_mode(self.conn, 'free_for_all', 'Everyone free for the festival.', 'admin1')
        self.conn.execute('UPDATE "User" SET bgv_status = ? WHERE id = ?', ('pending', 'owner')); self.conn.commit()
        r = self.request('/guru/private', uid='owner', method='POST', body=MESSAGE)
        self.assertNotEqual(r.status_code, 200)                              # the verification gate is unchanged

    def test_usage_is_counted_without_text_or_member_ids(self):
        guru_admin.set_mode(self.conn, 'free_for_all', 'Everyone free for the festival.', 'admin1')
        self.chat(); self.chat()
        usage = guru_admin.usage(self.conn)
        self.assertEqual((usage['members_today'], usage['messages_today'], usage['guided_replies_7d']), (1, 2, 2))
        self.assertEqual(len(usage['chart']), 14)
        text = json.dumps(usage)
        self.assertNotIn('owner', text); self.assertNotIn('hello', text)
        self.assertIsNone(usage['cost_estimate_30d_inr'])                    # no price set: no guess
        with mock.patch.dict(os.environ, {'DHASHU_GURU_REPLY_COST_INR': '0.5'}):
            self.conn.execute('UPDATE "GuruUsageDay" SET ai_replies = 4'); self.conn.commit()
            self.assertEqual(guru_admin.usage(self.conn)['cost_estimate_30d_inr'], 2.0)

    def test_subscribers_and_money_never_count_gifts(self):
        now = int(time.time())
        self.subscribe(now + 30 * 86400)
        guru_admin.grant(self.conn, 'partner', 'admin1', REASON, days=30)
        subs = guru_admin.subscribers(self.conn)
        self.assertEqual(subs['active'], 1)
        self.assertEqual(subs['money_paise']['this_month']['test'] + subs['money_paise']['this_month']['live'], 19900)
        listed = {m['user_id']: m for m in guru_admin.members(self.conn)['rows']}
        self.assertEqual(listed['owner']['access_label'], 'Subscription')
        self.assertEqual(listed['partner']['access_label'], 'Free access (admin)')


class GuidedAdminTests(_Admin):
    def test_launch_has_no_paid_mode_or_ai_diagnostic(self):
        self.login()
        headers = {'Origin':'http://localhost', 'X-CSRF-Token':self.csrf()}
        self.assertTrue(self.client.get('/api/reports/guru').get_json()['guided'])
        self.assertEqual(self.client.get('/api/guru/admin').get_json()['mode'], 'free_for_all')
        with mock.patch('guru_provider.diagnose') as diagnose:
            for path, body in [('mode', {'mode':'paid','reason':REASON}), ('test-ai',{}), ('grants',{'user_id':'u1'})]:
                response = self.client.post('/api/guru/'+path,json=body,headers=headers)
                self.assertEqual(response.status_code,409,response.get_json())
            diagnose.assert_not_called()


class AdminGuruRouteTests(_Admin):
    def setUp(self):
        super().setUp()
        legacy = mock.patch('launch_controls.GUIDED_GURU', False)
        legacy.start()
        self.addCleanup(legacy.stop)
        env = mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'test', 'DHASHU_GURU_TESTERS': 'u2', 'DHASHU_PROVIDER_CHECK_LIMIT': '2'})
        env.start(); self.addCleanup(env.stop)
        guru_admin.clear_cache(); self.addCleanup(guru_admin.clear_cache)
        self.conn.execute('UPDATE "User" SET bgv_status = ? WHERE id = ?', ('verified', 'u1')); self.conn.commit()

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def post(self, path, body, csrf=True):
        return self.client.post(path, json=body, headers=self.headers() if csrf else {'Origin': 'http://localhost'})

    def audit(self):
        return [r['action'] for r in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()]

    def test_page_loads_without_any_provider_call(self):
        self.login()
        with mock.patch('provider_status._http', side_effect=AssertionError('no provider call on load')):
            data = self.client.get('/api/guru/admin').get_json()
        self.assertEqual(data['mode'], 'paid')
        self.assertFalse(data['status']['subscriptions'])                      # Guru subscriptions are not sold
        self.assertIn('not sold', data['status']['reason'])
        self.assertEqual({m['user_id']: m['access_label'] for m in data['members']['rows']}, {'u2': 'Tester (env)'})
        self.assertEqual(data['members']['rows'][0]['status'], 'verification pending')

    def test_obsolete_generic_check_cannot_probe_the_gateway(self):
        self.login()
        with mock.patch('provider_status.run') as probe:
            self.assertEqual(self.post('/api/guru/status/check', {}).status_code, 409)
            probe.assert_not_called()

    def test_switch_owner_only_csrf_reason_and_audit(self):
        self.login()
        body = {'mode': 'free_for_all', 'reason': 'Free week for all verified members.'}
        self.assertEqual(self.post('/api/guru/mode', body, csrf=False).status_code, 403)
        # quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): a reason is optional with no minimum; only more than 1,000 characters is refused.
        self.assertEqual(self.post('/api/guru/mode', {**body, 'reason': 'x' * 1001}).status_code, 400)
        self.assertEqual(self.post('/api/guru/mode', {**body, 'mode': 'half_price'}).status_code, 400)
        r = self.post('/api/guru/mode', body)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.client.get('/api/guru/admin').get_json()['mode'], 'free_for_all')
        self.assertIn('guru_mode_free_for_all', self.audit())
        self.conn.execute('UPDATE "AdminIdentity" SET role=?', ('support',)); self.conn.commit()
        self.assertEqual(self.post('/api/guru/mode', {**body, 'mode': 'paid'}).status_code, 403)
        self.assertEqual(self.client.get('/api/guru/admin').status_code, 403)

    def test_give_and_remove_free_access_with_bounds_and_audit(self):
        self.login()
        give = {'user_id': 'u1', 'reason': REASON, 'days': 30}
        self.assertEqual(self.post('/api/guru/grants', give, csrf=False).status_code, 403)
        for bad in ({**give, 'days': 366}, {**give, 'days': 0}, {**give, 'reason': 'x' * 1001}, {**give, 'user_id': 'bad id!'}, {**give, 'days': '30'}):
            self.assertIn(self.post('/api/guru/grants', bad).status_code, (400, 404), bad)
        r = self.post('/api/guru/grants', give)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.post('/api/guru/grants', give).status_code, 409)
        self.assertTrue(self.client.get('/api/guru/members/u1/access').get_json()['free_access'])
        rows = {m['user_id']: m for m in self.client.get('/api/guru/admin').get_json()['members']['rows']}
        self.assertEqual((rows['u1']['access_label'], rows['u1']['status']), ('Free access (admin)', 'active'))
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM "BillingPurchase"').fetchone()[0], 0)
        r = self.post('/api/guru/grants/revoke', {'user_id': 'u1', 'reason': 'Pilot finished, gift removed.'})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertFalse(self.client.get('/api/guru/members/u1/access').get_json()['free_access'])
        self.assertEqual(self.post('/api/guru/grants', {'user_id': 'u1', 'reason': REASON, 'until_removed': True}).status_code, 200)
        actions = self.audit()
        for expected in ('guru_free_access_given', 'guru_free_access_given_refused', 'guru_free_access_removed'):
            self.assertIn(expected, actions)
        self.assertNotIn(REASON, json.dumps([dict(r) for r in self.conn.execute('SELECT * FROM "AdminAudit"').fetchall()]))

    def test_export_is_masked_and_formula_safe(self):
        self.login()
        db.insert_row(self.conn, 'User', {'id': '=HYPERLINK(1)', 'journey_state': 'dating', 'bgv_status': 'verified'})
        db.insert_row(self.conn, 'Account', {'id': 'ax', 'user_id': '=HYPERLINK(1)', 'phone': '+919812345621', 'auth_enabled': 1, 'verified_phone': 1, 'created_at': str(self.now)})
        self.conn.execute('INSERT INTO "GuruAccessGrant" (id, user_id, granted_by, reason, starts_at, ends_at) VALUES (?,?,?,?,?,?)',
                          (uuid.uuid4().hex, '=HYPERLINK(1)', 'admin1', REASON, int(time.time()) - 10, None)); self.conn.commit()
        r = self.client.get('/api/guru/members/export')
        self.assertEqual(r.status_code, 200)
        text = r.get_data(as_text=True)
        self.assertIn("'=HYPERLINK(1)", text)
        self.assertIn('98••••21', text)
        self.assertNotIn('9812345621', text)
        self.assertNotIn(REASON, text)
        self.assertIn('export_guru_members rows=2', ' '.join(self.audit()))


if __name__ == '__main__':
    unittest.main()
