"""Owner refreshes use existing references only. All providers here are fakes."""
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import billing_service
import bgv_app
import db
import provider_jobs
from test_bgv_repair import Base, ENV, Member


class TransactionChecks(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, {**ENV, 'DHASHU_PAYMENTS_ENABLED': '1',
                                      'DHASHU_BILLING_MODE': 'test'})
        env.start()
        self.addCleanup(env.stop)
        self.login()
        self.m = Member(self.conn)
        probe = patch('provider_status.run')
        self.probe = probe.start()
        self.addCleanup(probe.stop)
        self.addCleanup(self.probe.assert_not_called)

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
        # Simulate a subscription created before new Guru orders were disabled.
        with patch('launch_controls.GUIDED_GURU', False):
            pid = billing_service.quote(self.conn, self.m.uid, 'guru', None, 'web')['id']
        billing_service.update(self.conn, pid, status='checkout_ready', provider_id='sub_synthetic')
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
        for key in ('signzy', 'razorpay'):
            self.assertEqual(self.report(key), [])
            self.assertEqual(self.post(key).status_code, 400)
            self.assertEqual(self.post(key, 'unknown').status_code, 404)
        refs = {'signzy': self.pending(), 'razorpay': self.purchase()}
        with patch.dict(os.environ, {'DHASHU_BGV_APP_ENABLED': '0', 'DHASHU_PAYMENTS_ENABLED': '0'}):
            for key, ref in refs.items():
                self.assertEqual(self.report(key), [])
                self.assertEqual(self.post(key, ref).status_code, 409)
        self.assertFalse(db.fetch_all(self.conn, 'ProviderJob', ref=refs['razorpay']))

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
        self.assertTrue(self.report('razorpay')[0]['enabled'])
        self.assertEqual(self.post('razorpay', ref).status_code, 202)
        self.assertEqual(self.post('razorpay', ref).status_code, 409)
        self.assertEqual(len(db.fetch_all(self.conn, 'ProviderJob', ref=ref)), 1)
        with patch.dict(os.environ, {'DHASHU_PAYMENTS_ENABLED': '0'}), patch('billing_service.reconcile') as call:
            self.assertTrue(provider_jobs.work_one(self.conn, kinds={'billing_reconcile'}))
            call.assert_not_called()

    def test_payment_worker_only_reads_status_then_cools_down(self):
        ref = self.purchase()
        self.assertEqual(self.post('razorpay', ref).status_code, 202)
        with patch('billing_service.Razorpay') as gateway:
            gateway.return_value.call.return_value = {'items': []}
            self.assertTrue(provider_jobs.work_one(self.conn, kinds={'billing_reconcile'}))
            self.assertEqual([c.args[0] for c in gateway.return_value.call.call_args_list], ['GET', 'GET'])
        self.assertFalse(self.report('razorpay')[0]['enabled'])
        self.assertTrue(self.report('razorpay')[0]['last_checked_at'])
        billing_service.update(self.conn, ref, status='paid', payment_status='captured')
        self.conn.commit()
        self.assertEqual(self.post('razorpay', ref).status_code, 409)

    def test_pending_refund_is_read_only_and_processed_is_final(self):
        ref = self.purchase()
        billing_service.update(self.conn, ref, status='paid', payment_status='captured',
                               payment_id='pay_123', refund_status='pending', refund_id='rfnd_123')
        self.conn.commit()
        self.assertEqual(self.post('razorpay', ref).status_code, 202)
        with patch('billing_service.Razorpay') as gateway:
            gateway.return_value.call.return_value = {'id': 'rfnd_123', 'payment_id': 'pay_123',
                'amount': billing_service.get(self.conn, ref)['amount'], 'status': 'processed'}
            self.assertTrue(provider_jobs.work_one(self.conn, kinds={'billing_reconcile'}))
            gateway.return_value.call.assert_called_once_with('GET', 'refunds/rfnd_123')
        self.assertEqual(self.report('razorpay')[0]['status'], 'refund processed')
        self.assertFalse(self.report('razorpay')[0]['enabled'])

    def test_terminal_or_foreign_payment_is_refused(self):
        ref = self.purchase()
        with patch.dict(os.environ, {'DHASHU_BILLING_MODE': 'live'}):
            self.assertEqual(self.post('razorpay', ref).status_code, 404)
        billing_service.update(self.conn, ref, status='paid', payment_status='captured')
        self.conn.commit()
        self.assertEqual(self.post('razorpay', ref).status_code, 409)
        self.assertFalse(db.fetch_all(self.conn, 'ProviderJob', ref=ref))

    def test_owner_required_even_for_local_reads(self):
        self.conn.execute('''UPDATE "AdminIdentity" SET role='support' ''')
        self.conn.commit()
        self.assertEqual(self.client.get('/api/providers/transactions/signzy').status_code, 403)
        self.assertEqual(self.post('signzy', 'any').status_code, 403)
