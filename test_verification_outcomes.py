"""speed-verify Part B: every DigiLocker outcome, driven by mocked Signzy answers only
(urllib is patched; nothing leaves the machine). Pass, UIDAI failure, provider down,
cancelled consent, timeout, expired link, daily limit, cooldown; the admin "where members
are" view; and that raw provider text never reaches the member or the database."""
import json
import uuid
from datetime import timedelta
from unittest.mock import patch

import digilocker_signup as service
import verification_stuck
from api_contract import ApiError
from signzy.errors import classify
from test_digilocker_signup import DigiLockerSignupTests

UIDAI_MESSAGE = 'Aadhaar could not be verified right now. This can happen in test mode or when UIDAI is busy. Please try again later.'
_Base = type('_Base', (DigiLockerSignupTests,), {k: None for k in dir(DigiLockerSignupTests) if k.startswith('test_')})


class OutcomeTests(_Base):
    def retrieve(self, body, status=200):
        sid = self.create()
        call = self.provider(body, status)
        service.complete(self.conn, 'u1', sid, {'consent_completed': True})
        return sid, call, service.view(self.conn, 'u1')['session']

    def new_link(self):
        self.body['request_id'] = str(uuid.uuid4())
        return self.create()

    def test_uidai_failure_has_its_own_message_and_a_retry_after_the_cooldown(self):
        sid, call, s = self.retrieve({'error': {'status': 400, 'reason': 'Transaction failed at UIDAI', 'message': 'ERROR'}}, 400)
        self.assertEqual((s['state'], s['error_code'], s['message']), ('unavailable', 'uidai_unavailable', UIDAI_MESSAGE))
        self.assertTrue(s['cooling_down'])
        self.assertFalse(s['can_restart'])                                         # the cooldown is respected
        with self.assertRaises(ApiError) as refused:
            service.create(self.conn, 'u1', {**self.body, 'request_id': str(uuid.uuid4())})
        self.assertEqual(refused.exception.code, 'cooldown_active')
        stored = json.dumps(dict(self.conn.execute('SELECT * FROM "DigiLockerSession"').fetchone()))
        self.assertNotIn('Transaction failed at UIDAI', stored)                   # provider text only inside encrypted evidence
        with patch.object(service, 'now', return_value=service.now() + timedelta(minutes=31)):
            self.assertTrue(service.view(self.conn, 'u1')['session']['can_restart'])
            self.new_link()                                                       # a fresh link after the cooldown
            self.assertEqual(service.view(self.conn, 'u1')['session']['state'], 'awaiting_consent')

    def test_provider_down_is_temporary_too(self):
        _, _, s = self.retrieve({'error': {'status': 503, 'reason': 'Service unavailable'}}, 503)
        self.assertEqual((s['state'], s['error_code']), ('unavailable', 'provider_unavailable'))
        with patch.object(service, 'now', return_value=service.now() + timedelta(minutes=31)):
            self.assertTrue(service.view(self.conn, 'u1')['session']['can_restart'])

    def test_202_waits_for_setup_then_allows_restart_without_cooldown(self):
        # A 202 first preserves the same link for DigiLocker account setup.
        sid = self.create()
        with patch.object(service, 'SETUP_CHECKS', 1):
            self.provider({}, 202)
            with self.assertRaises(ApiError) as waiting:
                service.complete(self.conn, 'u1', sid, {'consent_completed': True})
            self.assertEqual(waiting.exception.code, 'digilocker_not_finished')
            with patch.object(service, 'now', return_value=service.now()+timedelta(seconds=service.SETUP_GAP_SECONDS+1)):
                self.provider({}, 202)
                service.complete(self.conn, 'u1', sid, {'consent_completed': True})
        s = service.view(self.conn, 'u1')['session']
        self.assertEqual(s['state'], 'not_confirmed')
        self.assertTrue(s['can_restart'])
        self.assertFalse(s['cooling_down'])

    def test_billing_trouble_is_never_member_retryable(self):
        _, _, s = self.retrieve({'error': {'status': 402, 'reason': 'Insufficient wallet balance'}}, 200)
        self.assertEqual(s['error_code'], 'credits_exhausted')  # dec3 phone fixes (owner, 3 Dec; deliberately changed): all credit wording is now credits_exhausted
        with patch.object(service, 'now', return_value=service.now() + timedelta(minutes=31)):
            self.assertFalse(service.view(self.conn, 'u1')['session']['can_restart'])

    def test_timeout_stays_outcome_unknown_and_flags_recovery(self):
        sid = self.create()
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect = TimeoutError()
            service.complete(self.conn, 'u1', sid, {'consent_completed': True})
        s = service.view(self.conn, 'u1')['session']
        self.assertEqual(s['state'], 'outcome_unknown')
        self.assertTrue(s['recovery_required'])
        self.assertFalse(s['can_restart'])                                      # never retried blind: may have been charged

    def test_daily_link_limit_says_so(self):
        # payments-verify B4: the owner's limit is 5 links a day (was 3), and the view says how many are left.
        for used in range(service.DAILY_LINK_LIMIT):
            self.assertEqual(service.view(self.conn, 'u1')['attempts_left'], service.DAILY_LINK_LIMIT - used)
            self.new_link()
            self.conn.execute('UPDATE "DigiLockerSession" SET expires_at=?', ((service.now() - timedelta(seconds=1)).isoformat(),)); self.conn.commit()
        self.assertEqual(service.view(self.conn, 'u1')['attempts_left'], 0)
        with self.assertRaises(ApiError) as limit:
            self.new_link()
        self.assertEqual(limit.exception.code, 'rate_limited')
        self.assertIn('Daily', str(limit.exception))
        self.assertEqual(service.DAILY_LINK_LIMIT, 5)

    def test_pass_still_works(self):
        _, _, s = self.retrieve({'result': {'name': 'SYNTHETIC PERSON', 'dob': '01/01/1995', 'address': 'Synthetic address'}})
        self.assertEqual(s['state'], 'complete')
        self.assertFalse(s['can_restart'])

    def test_classifier(self):
        self.assertEqual(classify(200, {'error': {'reason': 'Transaction failed at UIDAI'}})['error_code'], 'uidai_unavailable')
        self.assertEqual(classify(400, {'message': 'uidai server busy'})['user_message'], UIDAI_MESSAGE)
        self.assertEqual(classify(401, {})['error_code'], 'authentication_failed')     # auth still wins on 401 without UIDAI text


class StuckTests(_Base):
    NOW = 2_000_000_000

    def user(self, stats=None):
        return {'id': 'u1', 'stats_json': json.dumps(stats or {}), 'bgv_status': 'pending', 'journey_state': 'onboarding'}

    def iso(self, seconds_ago):
        from datetime import datetime, timezone
        return datetime.fromtimestamp(self.NOW - seconds_ago, timezone.utc).isoformat()

    def test_each_step_and_blocker(self):
        p = verification_stuck.place
        self.assertEqual(p(self.user(), None, None, [], self.NOW)['state'], 'not started')
        stalled = p(self.user(), {'state': 'retrieving', 'updated_at': self.iso(900), 'expires_at': self.iso(-600)}, None, [], self.NOW)
        self.assertIn('stalled', stalled['blocker'])
        expired = p(self.user(), {'state': 'awaiting_consent', 'updated_at': self.iso(4000), 'expires_at': self.iso(10)}, None, [], self.NOW)
        self.assertEqual(expired['state'], 'expired')
        cooling = p(self.user(), {'state': 'unavailable', 'updated_at': self.iso(60), 'expires_at': self.iso(-60), 'cooldown_until': self.iso(-600)}, None, [], self.NOW)
        self.assertIn('cooldown until', cooling['blocker'])
        done = {'state': 'complete', 'updated_at': self.iso(100)}
        face = p(self.user(), done, {'state': 'not_matched', 'updated_at': self.iso(50)}, [], self.NOW)
        self.assertEqual((face['step'], face['blocker']), ('Live face check', 'did not match: support review'))
        matched = {'state': 'matched', 'updated_at': self.iso(50)}
        self.assertEqual(p(self.user(), done, matched, [], self.NOW)['step'], 'Submit signup')
        checks = p(self.user({'signup_submitted': True}), done, matched, [{'operation': 'fir_result', 'state': 'pending', 'updated_at': self.iso(10)}], self.NOW)
        self.assertEqual((checks['step'], checks['state']), ('Background checks', 'fir_result: pending'))
        final = p(self.user({'signup_submitted': True}), done, matched, [{'operation': 'fir_result', 'state': 'verified', 'updated_at': self.iso(10)}], self.NOW)
        self.assertEqual(final['step'], 'Final approval')

    def test_summary_lists_ids_only(self):
        self.conn.execute('UPDATE User SET stats_json=?', (json.dumps(self.basics),))
        self.conn.execute('ALTER TABLE "User" ADD COLUMN journey_state TEXT')
        self.conn.execute("UPDATE \"User\" SET journey_state='onboarding', bgv_status='pending'")
        from pathlib import Path
        schema = Path('schema.sql').read_text(encoding='utf-8')
        if not self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='BgvRequest'").fetchone():
            start = schema.index('CREATE TABLE IF NOT EXISTS "BgvRequest"')
            self.conn.executescript(schema[start:schema.index(');', start) + 2])
        self.conn.commit()
        sid = self.create()
        self.provider({'error': {'status': 400, 'reason': 'Transaction failed at UIDAI'}}, 400)
        service.complete(self.conn, 'u1', sid, {'consent_completed': True})
        out = verification_stuck.summary(self.conn)
        rows = {m['user_id']: m for m in out['members']}
        self.assertEqual(rows['u1']['state'], 'unavailable')
        self.assertIn('cooldown until', rows['u1']['blocker'])
        self.assertEqual(rows['u2']['state'], 'not started')
        self.assertEqual(sum(s['members'] for s in out['by_step']), 2)
        self.assertNotIn('UIDAI', json.dumps(out))


if __name__ == '__main__':
    import unittest
    unittest.main()
