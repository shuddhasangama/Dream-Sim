"""Owner refreshes use existing references only. All providers here are fakes (PayU.call is replaced)."""
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import billing_payu
import billing_service
import bgv_app
import db
import provider_jobs
from test_bgv_repair import Base, ENV, Member
from test_payments_flow import FakePayU, KEY, SALT


class TransactionChecks(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, {**ENV, 'DHASHU_PAYMENTS_ENABLED': '1', 'DHASHU_BILLING_MODE': 'test',
                                      'DHASHU_PAYMENT_BYPASS': '0', 'PAYU_TEST_MERCHANT_KEY': KEY, 'PAYU_TEST_MERCHANT_SALT': SALT})
        env.start()
        self.addCleanup(env.stop)
        self.login()
        self.m = Member(self.conn)
        probe = patch('provider_status.run')
        self.probe = probe.start()
        self.addCleanup(probe.stop)
        self.addCleanup(self.probe.assert_not_called)
        self.fake = FakePayU()
        self.calls = []

        def call(client, command, *variables):
            self.calls.append(command)
            return self.fake.call(command, *variables)
        p = patch.object(billing_payu.PayU, 'call', call)
        p.start()
        self.addCleanup(p.stop)

    def report(self, key):
        r = self.client.get('/api/providers/transactions/' + key)
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()['transactions']

    def post(self, key, ref=None):
        body = {'provider': key}
        if ref is not None:
            body['transaction_id'] = ref
        return self.client.post('/api/providers/check', json=body,
                                headers={'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()})

    def purchase(self):
        """A PayU verification payment the member opened and has not finished."""
        pid = billing_service.quote(self.conn, self.m.uid, 'verification', None, 'web')['id']
        billing_service.update(self.conn, pid, status='checkout_ready', provider_id=billing_payu.txnid(pid))
        self.conn.commit()
        return pid

    def pending(self):
        self.m.as_on_production()
        rid = self.m.row('individual_result')['id']
        old = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
        self.conn.execute("""UPDATE "BgvRequest" SET state='pending',updated_at=? WHERE id=?""", (old, rid))
        self.conn.commit()
        return rid

    def test_empty_disabled_and_unbound(self):
        for key in ('signzy', 'payu'):
            self.assertEqual(self.report(key), [])
            self.assertEqual(self.post(key, 'unknown').status_code, 404)
        self.assertEqual(self.post('signzy').status_code, 400)        # (payu with no transaction is its key check)
        refs = {'signzy': self.pending(), 'payu': self.purchase()}
        with patch.dict(os.environ, {'DHASHU_BGV_APP_ENABLED': '0', 'DHASHU_PAYMENTS_ENABLED': '0'}):
            for key, ref in refs.items():
                self.assertEqual(self.report(key), [])
                self.assertEqual(self.post(key, ref).status_code, 409)
        self.assertFalse(db.fetch_all(self.conn, 'ProviderJob', ref=refs['payu']))

    def test_result_only_and_no_double_click(self):
        ref = self.pending()
        rows = self.report('signzy')
        self.assertEqual([r['transaction_id'] for r in rows if r['enabled']], [ref])
        self.assertNotIn('protected_input', str(rows))
        self.assertEqual(self.post('signzy', self.m.row('individual_search')['id']).status_code, 404)
        self.assertEqual(self.post('signzy', ref).status_code, 202)
        self.assertEqual(self.post('signzy', ref).status_code, 409)
        with patch('bgv_app.Client.execute', side_effect=self.m.execute):
            bgv_app.work_one(self.conn, ref)
        self.assertEqual(self.m.calls, ['individual_result'])
        self.assertFalse(any(r['enabled'] for r in self.report('signzy')))

    def test_missing_seal_and_wrong_environment(self):
        ref = self.pending()
        with patch.dict(os.environ, {'SIGNZY_ENV': 'production'}):
            self.assertEqual(self.post('signzy', ref).status_code, 404)
        self.conn.execute("""UPDATE "BgvRequest" SET protected_input='broken' WHERE id=?""", (ref,))
        self.conn.commit()
        self.assertEqual(self.post('signzy', ref).status_code, 409)

    def test_checkout_only_one_job_and_worker_rechecks_switch(self):
        ref = self.purchase()
        self.assertTrue(self.report('payu')[0]['enabled'])
        self.assertEqual(self.post('payu', ref).status_code, 202)
        self.assertEqual(self.post('payu', ref).status_code, 409)
        self.assertEqual(len(db.fetch_all(self.conn, 'ProviderJob', ref=ref)), 1)
        with patch.dict(os.environ, {'DHASHU_PAYMENTS_ENABLED': '0'}), patch('billing_service.reconcile') as call:
            self.assertTrue(provider_jobs.work_one(self.conn, kinds={'billing_reconcile'}))
            call.assert_not_called()

    def test_payment_worker_only_reads_status_then_cools_down(self):
        ref = self.purchase()
        self.assertEqual(self.post('payu', ref).status_code, 202)
        self.assertTrue(provider_jobs.work_one(self.conn, kinds={'billing_reconcile'}))
        self.assertEqual(self.calls, ['verify_payment'])                  # a read, never a charge or a refund
        self.assertFalse(self.report('payu')[0]['enabled'])
        self.assertTrue(self.report('payu')[0]['last_checked_at'])
        billing_service.update(self.conn, ref, status='paid', payment_status='captured')
        self.conn.commit()
        self.assertEqual(self.post('payu', ref).status_code, 409)

    def test_pending_refund_is_read_only_and_processed_is_final(self):
        ref = self.purchase()
        row = billing_service.get(self.conn, ref)
        self.fake.pay(row['provider_id'], row['amount'], ref)
        billing_service.reconcile(self.conn, self.m.uid, ref)
        self.fake.refund_state = 'queued'
        billing_service.refund(self.conn, ref, reason='test', actor='owner')
        self.assertEqual(billing_service.get(self.conn, ref)['refund_status'], 'pending')
        for refund in self.fake.refunds[billing_service.get(self.conn, ref)['payment_id']].values():
            refund['status'] = 'success'
        self.calls.clear()
        self.assertEqual(self.post('payu', ref).status_code, 202)
        self.assertTrue(provider_jobs.work_one(self.conn, kinds={'billing_reconcile'}))
        self.assertEqual(self.calls, ['check_action_status'])            # reads the refund, never asks for another
        self.assertEqual(self.report('payu')[0]['status'], 'refund processed')
        self.assertFalse(self.report('payu')[0]['enabled'])

    def test_terminal_or_foreign_payment_is_refused(self):
        ref = self.purchase()
        with patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live'}):
            self.assertEqual(self.post('payu', ref).status_code, 404)
        billing_service.update(self.conn, ref, status='paid', payment_status='captured')
        self.conn.commit()
        self.assertEqual(self.post('payu', ref).status_code, 409)
        self.assertFalse(db.fetch_all(self.conn, 'ProviderJob', ref=ref))

    def test_owner_required_even_for_local_reads(self):
        self.conn.execute('''UPDATE "AdminIdentity" SET role='support' ''')
        self.conn.commit()
        self.assertEqual(self.client.get('/api/providers/transactions/signzy').status_code, 403)
        self.assertEqual(self.post('signzy', 'any').status_code, 403)
