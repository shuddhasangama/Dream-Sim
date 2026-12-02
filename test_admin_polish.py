"""bgv-results admin polish (owner, 2 Dec): Verification & errors (errors of the last 7 days, plain names),
Payments (started vs confirmed paid time, totals, audited print, member receipts), Marketing (IST days,
people vs duplicate registrations, filters, export). No provider is ever called."""
import json
import os
import time
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

import billing_service
import db
import pay_service
import waitlist_service
from admin_dashboard import reports
from test_admin_features import NOW, _Base, member, paid
from test_admin_fixes import ENTRY, WAIT_KEYS


class VerificationErrorsTests(_Base):
    def error(self, ref, when, endpoint='/api/v1/verification/summary'):
        db.insert_row(self.conn, 'ErrorReport', {'id': uuid.uuid4().hex, 'reference': ref, 'occurred_at': when, 'status': 500, 'user_id': None,
                                                 'endpoint': endpoint, 'error_type': 'server'})

    def test_errors_default_to_the_last_7_days_with_plain_names(self):
        recent = datetime.fromtimestamp(time.time() - 86400, timezone.utc).isoformat()
        old = datetime.fromtimestamp(time.time() - 9 * 86400, timezone.utc).isoformat()
        self.error('ERR-NEW', recent, '/api/v1/verification/0123456789abcdef/check-again'); self.error('ERR-OLD', old); self.conn.commit()
        self.login()
        data = self.client.get('/api/reports/checks').get_json()
        self.assertEqual([e['reference'] for e in data['errors']], ['ERR-NEW'])
        self.assertEqual(data['errors'][0]['where'], 'Verification check again')           # no id, no raw path
        self.assertNotIn('endpoint', data['errors'][0])
        self.assertEqual((data['errors_window'], data['older_errors']), ('last 7 days', 1))
        everything = self.client.get('/api/reports/checks?errors=all').get_json()
        self.assertEqual({e['reference'] for e in everything['errors']}, {'ERR-NEW', 'ERR-OLD'})
        self.assertEqual(everything['errors_window'], 'all')

    def test_technical_rows_have_plain_labels(self):
        self.conn.execute('INSERT INTO "BgvRequest" (id,user_id,operation,environment,state,protected_input,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',
                          ('r1', 'u1', 'fir_result', 'preproduction', 'verified', 'x', 'x', 'x')); self.conn.commit()
        self.login()
        rows = self.client.get('/api/reports/checks').get_json()['rows']
        self.assertEqual(next(r for r in rows if r['operation'] == 'fir_result')['label'], 'FIR result')


class PaymentsPolishTests(_Base):
    def test_paid_time_is_the_confirmation_not_a_later_refund(self):
        member(self.conn, 'su_pay')
        pid = uuid.uuid4().hex
        db.insert_row(self.conn, 'BillingPurchase', {'id': pid, 'user_id': 'su_pay', 'product': 'verification', 'scope_id': 'su_pay', 'reference_id': 'su_pay', 'mode': 'test',
                                                     'provider': 'razorpay', 'amount': 199900, 'currency': 'INR', 'price_json': '{}', 'status': 'checkout_ready', 'payment_status': 'unpaid',
                                                     'refund_status': 'none', 'provider_id': 'order_x', 'created_at': NOW - 600, 'updated_at': NOW - 600, 'expires_at': NOW + 900})
        self.conn.commit()
        with patch('time.time', return_value=NOW - 300), patch('billing_service.grant'), patch('billing_service._push_partner_paid'):
            billing_service.apply_payment(self.conn, db.fetch_one(self.conn, 'BillingPurchase', id=pid), {'status': 'captured', 'amount': 199900, 'currency': 'INR', 'id': 'pay_abc12345'})
        # A refund much later moves updated_at; the paid time stays the capture time.
        self.conn.execute('UPDATE "BillingPurchase" SET status=?,refund_status=?,updated_at=? WHERE id=?', ('refunded', 'processed', NOW, pid)); self.conn.commit()
        row = db.fetch_one(self.conn, 'BillingPurchase', id=pid)
        self.assertEqual(billing_service.paid_at(self.conn, row), NOW - 300)
        receipt = pay_service.receipt(self.conn, 'su_pay', pid)
        self.assertEqual((receipt['paid_at'], receipt['started_at']), (NOW - 300, NOW - 600))
        listed = next(p for p in pay_service.history(self.conn, 'su_pay')['payments'] if p['id'] == pid)
        self.assertEqual((listed['paid_at'], listed['started_at']), (NOW - 300, NOW - 600))
        self.login()
        admin = next(p for p in self.client.get('/api/reports/payments').get_json()['payments'] if p['id'] == pid)
        self.assertEqual((admin['paid_at'], admin['started_at']), (NOW - 300, NOW - 600))

    def test_older_rows_use_the_capture_webhook_time(self):
        member(self.conn, 'su_old'); pid = paid(self.conn, 'su_old')
        db.insert_row(self.conn, 'BillingEvent', {'id': 'evt1', 'purchase_id': pid, 'kind': 'payment.captured', 'received_at': NOW - 45})
        self.conn.commit()
        self.assertEqual(billing_service.paid_at(self.conn, db.fetch_one(self.conn, 'BillingPurchase', id=pid)), NOW - 45)

    def test_totals_summary_and_audited_print(self):
        member(self.conn, 'su_a'); paid(self.conn, 'su_a'); member(self.conn, 'su_b'); pid = paid(self.conn, 'su_b', amount=49900)
        self.login()
        data = self.client.get('/api/reports/payments').get_json()
        self.assertEqual(data['summary']['paid']['test'], {'count': 2, 'amount': 249800})
        self.assertEqual(data['summary']['paid']['live'], {'count': 0, 'amount': 0})
        self.assertIn('Started', data['rule'])
        r = self.post(f'/api/payments/receipt/{pid}/printed', {})
        self.assertEqual(r.status_code, 200)
        self.assertIn('payment_receipt_print', self.actions())
        self.assertEqual(self.post('/api/payments/receipt/nope/printed', {}).status_code, 404)
        self.conn.execute('UPDATE "AdminIdentity" SET role=?', ('support',)); self.conn.commit()
        self.assertEqual(self.post(f'/api/payments/receipt/{pid}/printed', {}).status_code, 403)


class MarketingPolishTests(_Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, WAIT_KEYS); env.start(); self.addCleanup(env.stop)

    def waitlist(self, created, **change):
        payload = waitlist_service.cipher().encrypt(json.dumps(dict(ENTRY, **change)).encode()).decode()
        db.insert_row(self.conn, 'WaitlistEntry', {'id': uuid.uuid4().hex, 'contact_hash': uuid.uuid4().hex, 'market_id': 'IN-BLR', 'status': 'waiting',
                                                   'contact_verified': 0, 'protected_data': payload, 'created_at': created})

    def test_ist_days_people_duplicates_and_test_entries(self):
        # 19:00 UTC on 1 Dec is 00:30 IST on 2 Dec: counted on 2 Dec (IST), not 1 Dec (UTC).
        self.waitlist('2026-12-01T19:00:00+00:00')
        self.waitlist('2026-12-01T10:00:00+00:00', email='Asha.Rao@Example.com', name='asha  rao')     # the same person again
        self.waitlist('2026-12-01T10:00:00+00:00', email='ravi@example.com', name='Ravi')
        self.waitlist('2026-12-01T10:00:00+00:00', email='smoke@example.invalid', source='deployment-smoke-test')
        self.conn.commit()
        now = datetime(2026, 12, 2, 6, 0, tzinfo=timezone.utc)
        w = waitlist_service.marketing_counts(self.conn, 30, '', now=now)
        self.assertEqual((w['registrations'], w['people'], w['duplicates'], w['test_entries']), (3, 2, 1, 1))
        days = {d['day']: d['registrations'] for d in w['by_day']}
        self.assertEqual((days['2026-12-02'], days['2026-12-01']), (1, 2))
        self.assertEqual(len(w['by_day']), 30)                                   # a full 30-day series for the chart
        self.assertEqual(w['timezone'], 'IST')
        self.assertEqual(waitlist_service.marketing_counts(self.conn, 7, 'Mysore', now=now)['registrations'], 0)

    def test_app_signups_filters_and_summary(self):
        member(self.conn, 'su_recent', created=int(time.time()) - 3600)
        member(self.conn, 'su_older', created=int(time.time()) - 40 * 86400)
        member(self.conn, 'su_nocity', {'city': ''}, created=int(time.time()) - 60)
        paid(self.conn, 'su_recent')
        self.conn.commit(); self.login()
        all_time = self.client.get('/api/reports/marketing').get_json()
        week = self.client.get('/api/reports/marketing?days=7').get_json()
        self.assertGreater(all_time['summary']['app_signups'], week['summary']['app_signups'])
        self.assertIn('Not set', {c['city'] for c in week['cities']})
        self.assertEqual(week['summary']['paid_verifications'], 1)
        self.assertEqual(len(week['by_day']), 7)
        self.assertEqual(self.client.get('/api/reports/marketing?city=Bangalore&days=7').get_json()['summary']['app_signups'], 2)   # u1 (fixture) + su_recent
        self.assertEqual(self.client.get('/api/reports/marketing?days=5').status_code, 400)
        self.assertEqual(self.client.get('/api/reports/marketing?days=7&city=' + 'x' * 81).status_code, 400)

    def test_marketing_export_is_counts_only_injection_safe_and_audited(self):
        member(self.conn, 'su_formula', {'city': '=HYPERLINK("http://bad")'}, created=int(time.time()) - 60)
        self.waitlist('2026-12-01T10:00:00+00:00')
        self.conn.commit(); self.login()
        r = self.client.get('/api/export/marketing?days=7')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_data(as_text=True)
        self.assertIn("'=HYPERLINK", body)                                       # a formula is neutralised
        for private in ('asha', 'example.com', '+91', '9000000001'):
            self.assertNotIn(private, body.lower())
        self.assertTrue(any(a.startswith('export_marketing') for a in self.actions()))
        self.conn.execute('UPDATE "AdminIdentity" SET role=?', ('support',)); self.conn.commit()
        self.assertEqual(self.client.get('/api/export/marketing').status_code, 403)


class EndpointLabelTests(_Base):
    def test_labels(self):
        self.assertEqual(reports.endpoint_label('/api/v1/verification/summary'), 'Verification summary')
        self.assertEqual(reports.endpoint_label(None), 'App')
