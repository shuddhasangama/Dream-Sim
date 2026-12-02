"""payments-verify Part B: face-mismatch retry (3 a day, tips first), the owner's "Reset this
step" (audited, never automatic), the DigiLocker return page, and that the app is never sent
the full date of birth. All provider calls are fakes; nothing leaves the machine."""
import json
import os
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import db
import liveness_secure_service as service
import verification_reset
from api_contract import ApiError
from bgv_app import Protection
import test_liveness_secure_service as base

_Hosted = type('_Hosted', (base.HostedLivenessTests,), {k: None for k in dir(base.HostedLivenessTests) if k.startswith('test_')})
FakeClient = base.FakeClient
RETRY = {'consent': True, 'consent_version': service.VERSION, 'tips_read': True}


class FaceRetryTests(_Hosted):
    def mismatch(self):
        FakeClient.fail_match = True
        self.finish()
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'not_matched')

    def test_mismatch_offers_tips_and_three_retries_a_day_then_try_tomorrow(self):
        self.mismatch()
        view = service.view(self.conn, 'owner')
        self.assertTrue(view['can_retry'])
        self.assertEqual((view['retries_left'], view['retry_limit']), (3, 3))
        self.assertTrue(any('glasses' in t for t in view['tips']))
        first_flow = service.row(self.conn, 'owner')['flow_id']
        with self.assertRaises(ApiError):
            service.retry(self.conn, 'owner', {**RETRY, 'tips_read': False})          # tips first
        for used in range(3):
            service.retry(self.conn, 'owner', RETRY)
            row = service.row(self.conn, 'owner')
            self.assertEqual(row['state'], 'queued_create')
            self.assertNotEqual(row['flow_id'], first_flow)                             # a NEW provider session, never replayed
            self.assertEqual(row['retry_count'], used + 1)
            service.retry(self.conn, 'owner', RETRY)                                   # double tap: idempotent, no extra count
            self.assertEqual(service.row(self.conn, 'owner')['retry_count'], used + 1)
            self.assertTrue(service.work_one(self.conn, FakeClient, lambda url: self.photo))
            service.queue_get(self.conn, 'owner', service.row(self.conn, 'owner')['flow_id'])
            service.work_one(self.conn, FakeClient, lambda url: self.photo)
            self.assertEqual(service.row(self.conn, 'owner')['state'], 'not_matched')
        view = service.view(self.conn, 'owner')
        self.assertFalse(view['can_retry'])
        self.assertEqual(view['retries_left'], 0)
        self.assertTrue(view['retry_after'])
        with self.assertRaises(ApiError) as limit:
            service.retry(self.conn, 'owner', RETRY)
        self.assertEqual((limit.exception.code, limit.exception.status), ('face_retry_limit', 429))
        history = Protection().open(service.row(self.conn, 'owner')['protected_history'])
        self.assertEqual(len(history), 3)                                               # every earlier result kept
        self.assertNotIn('selfie', json.dumps(history))                                 # without any image
        later = datetime.now(timezone.utc) + timedelta(hours=25)
        with patch.object(service, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = later
            self.assertEqual(service.retry_state(service.row(self.conn, 'owner'), later)[0], 3)

    def test_only_a_mismatch_can_be_retried_by_the_member(self):
        self.create()
        flow = service.row(self.conn, 'owner')['flow_id']
        service.retry(self.conn, 'owner', RETRY)                                       # a capture already open: no-op
        self.assertEqual((service.row(self.conn, 'owner')['flow_id'], service.row(self.conn, 'owner')['retry_count']), (flow, 0))
        self.conn.execute('UPDATE "LivenessSession" SET state=? WHERE id=?', ('unknown', 'owner')); self.conn.commit()
        with self.assertRaises(ApiError) as refused:
            service.retry(self.conn, 'owner', RETRY)
        self.assertEqual(refused.exception.code, 'retry_unavailable')                  # an unknown outcome goes to support


class ResetTests(_Hosted):
    def stuck_liveness(self):
        self.create()
        old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        self.conn.execute('UPDATE "LivenessSession" SET state=?, updated_at=? WHERE id=?', ('retrieving', old, 'owner')); self.conn.commit()

    def test_owner_reset_is_reasoned_audited_and_makes_the_step_retryable(self):
        self.stuck_liveness()
        found = verification_reset.candidates(self.conn)
        self.assertEqual([(c['user_id'], c['step'], c['state']) for c in found], [('owner', 'liveness', 'retrieving')])
        self.assertGreater(found[0]['age_hours'], 1)
        # quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): a reason is optional with no minimum; only more than 1,000 characters is refused.
        for bad in ({'reason': 'x' * 1001}, {'provider_checked': False}):
            with self.assertRaises(ApiError):
                verification_reset.reset(self.conn, 'admin-1', 'owner', 'liveness', bad.get('reason', 'Signzy confirmed no result was produced'), bad.get('provider_checked', True))
        calls_before = len(FakeClient.calls)
        result = verification_reset.reset(self.conn, 'admin-1', 'owner', 'liveness', 'Signzy confirmed no result and no charge', True)
        self.assertEqual(result['state'], 'reset')
        self.assertEqual(len(FakeClient.calls), calls_before)                          # nothing re-sent: no double charge
        audit = db.fetch_all(self.conn, 'VerificationReset', user_id='owner')
        self.assertEqual((audit[0]['actor'], audit[0]['previous_state'], audit[0]['step']), ('admin-1', 'retrieving', 'liveness'))
        self.assertTrue(service.view(self.conn, 'owner')['can_request'])
        service.queue_create(self.conn, 'owner', {'consent': True, 'consent_version': service.VERSION})
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'queued_create')
        with self.assertRaises(ApiError) as again:                                     # not stuck any more
            verification_reset.reset(self.conn, 'admin-1', 'owner', 'liveness', 'Signzy confirmed no result and no charge', True)
        self.assertEqual(again.exception.code, 'state_conflict')

    def test_digilocker_outcome_unknown_can_be_reset_and_a_new_link_allowed(self):
        db.insert_row(self.conn, 'DigiLockerSession', {'id': 'lost', 'user_id': 'other', 'environment': 'preproduction', 'state': 'outcome_unknown',
                      'consent_version': 'digilocker-screening-v3', 'created_at': service.stamp(), 'updated_at': service.stamp(),
                      'expires_at': '2099-01-01', 'attempts': 1})
        self.assertIn(('other', 'digilocker'), [(c['user_id'], c['step']) for c in verification_reset.candidates(self.conn)])
        verification_reset.reset(self.conn, 'admin-1', 'other', 'digilocker', 'Signzy confirmed no completed request', True)
        row = db.fetch_one(self.conn, 'DigiLockerSession', id='lost')
        self.assertEqual(row['state'], 'reset')
        import digilocker_signup
        self.assertTrue(digilocker_signup.retry_after_cooldown(row))

    def test_nothing_is_reset_automatically(self):
        self.stuck_liveness()
        service.work_one(self.conn, FakeClient, lambda url: self.photo)                # the worker marks it unknown, never reset
        self.assertNotEqual(service.row(self.conn, 'owner')['state'], 'reset')
        self.assertEqual(db.fetch_all(self.conn, 'VerificationReset'), [])


class ReturnPageTests(_Hosted):
    def test_digilocker_return_page_sends_the_member_back_and_reads_nothing(self):
        client = base.app_module.app.test_client()
        page = client.get('/public/signzy/digilocker/callback/' + 'a' * 32 + '?status=success&name=PRIVATE')
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn('dhashu://verify/digilocker', html)
        self.assertNotIn('PRIVATE', html)
        self.assertEqual(page.headers['Cache-Control'], 'no-store')
        self.assertEqual(client.get('/public/signzy/digilocker/callback/not-a-nonce').status_code, 404)
        self.assertEqual(client.post('/public/signzy/digilocker/callback/' + 'a' * 32).status_code, 404)   # POST unchanged: sandbox flag off
