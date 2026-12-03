"""digilocker-stuck (2 Dec): a DigiLocker session that ended 'unavailable' because Signzy REFUSED
the call for an operator-side reason (key, wallet, billing, entitlement, rate) is restartable once
the Signzy pause is resolved and the cooldown has passed, and never while the pause is active.
The daily link limit, the payment rule and the consent version still apply; outcome_unknown is
never restartable. Signzy is mocked (urllib is patched); nothing leaves the machine."""
import uuid
from datetime import timedelta
from unittest.mock import patch

import db
import digilocker_signup as service
import signzy_guard
import verification_payment
import verification_reset
from api_contract import ApiError
from test_digilocker_signup import DigiLockerSignupTests

_Base = type('_Base', (DigiLockerSignupTests,), {k: None for k in dir(DigiLockerSignupTests) if k.startswith('test_')})

# Mocked Signzy refusals, one per operator-side code (classified by signzy/errors.py).
REFUSALS = {
    'authentication_failed': {'error': {'statusCode': 401, 'message': 'No API key found in request'}},
    'credits_exhausted': {'error': {'status': 402, 'reason': 'Insufficient wallet balance'}},  # dec3 phone fixes (owner, 3 Dec; deliberately changed): all credit wording is now credits_exhausted
    'payment_required': {'error': {'statusCode': 402, 'message': 'Payment required'}},
    'access_denied': {'error': {'statusCode': 403, 'message': 'Forbidden'}},
    'rate_limited': {'error': {'statusCode': 429, 'message': 'Too many requests'}},
}
PAUSED_TEXT = {code: __import__('signzy.errors', fromlist=['action']).action(code)['user_message'] for code in REFUSALS}
LINK = {'result': {'requestId': 'request_12345678', 'url': 'https://api.digitallocker.gov.in/public/oauth2/1/authorize?state=request_12345678'}}


class DigiLockerStuckTests(_Base):
    def cfg(self):
        return service.configuration('u1')

    def refused_link(self, code):
        """The 30 Nov case: creating the consent link is refused by Signzy (pause recorded)."""
        call = self.provider(REFUSALS[code])
        service.create(self.conn, 'u1', self.body)
        self.assertEqual(call.call_count, 1)
        # Windows clocks can give two rows the same created_at: keep "latest" unambiguous.
        earlier = (service.now() - timedelta(minutes=1)).isoformat()
        self.conn.execute('UPDATE "DigiLockerSession" SET created_at=? WHERE id=?', (earlier, self.body['request_id'])); self.conn.commit()
        return self.body['request_id']

    def resolve_pause(self):
        for scope in ('*', 'digilocker_create_url', 'digilocker_eaadhaar'):
            signzy_guard.resume(self.conn, self.cfg(), scope, 'Key re-tested: HTTP 200')
        self.assertIsNone(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_create_url'))

    def try_new_link(self):
        self.body['request_id'] = str(uuid.uuid4())
        call = self.provider(LINK)
        service.create(self.conn, 'u1', self.body)
        return call

    def test_authentication_failed_restarts_after_the_pause_is_resolved(self):
        sid = self.refused_link('authentication_failed')
        s = service.view(self.conn, 'u1')['session']
        self.assertEqual((s['state'], s['error_code']), ('unavailable', 'authentication_failed'))
        self.assertIsNotNone(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_create_url'))
        # While paused: today's behaviour and message, and no new link (nothing sent to Signzy).
        self.assertFalse(s['can_restart']); self.assertFalse(s['service_restored'])
        self.assertEqual(s['message'], PAUSED_TEXT['authentication_failed'])
        with self.assertRaises(ApiError):
            call = self.try_new_link()
        self.assertEqual(len(db.fetch_all(self.conn, 'DigiLockerSession', user_id='u1')), 1)
        # Pause resolved (the owner re-tested the key): Try again is offered with a plain line.
        self.resolve_pause()
        s = service.view(self.conn, 'u1')['session']
        self.assertTrue(s['can_restart']); self.assertTrue(s['service_restored'])
        self.assertEqual(s['message'], service.SERVICE_RESTORED_MESSAGE)
        self.assertNotIn('error_code', s)
        call = self.try_new_link()
        self.assertEqual(call.call_count, 1)                                        # exactly one new provider call
        self.assertEqual(service.view(self.conn, 'u1')['session']['state'], 'awaiting_consent')
        self.assertEqual(db.fetch_one(self.conn, 'DigiLockerSession', id=sid)['state'], 'unavailable')   # old row untouched

    def test_every_operator_refusal_waits_for_the_pause_then_restarts(self):
        for code in REFUSALS:
            with self.subTest(code=code):
                self.conn.execute('DELETE FROM "DigiLockerSession"'); self.conn.execute('DELETE FROM "SignzyGuard"'); self.conn.commit()
                self.body['request_id'] = str(uuid.uuid4())
                self.refused_link(code)
                s = service.view(self.conn, 'u1')['session']
                self.assertEqual((s['state'], s['error_code']), ('unavailable', code))
                self.assertFalse(s['can_restart'])                                 # pause active
                with self.assertRaises(ApiError):
                    self.try_new_link()
                self.resolve_pause()
                s = service.view(self.conn, 'u1')['session']
                self.assertTrue(s['can_restart']); self.assertTrue(s['service_restored'])
                self.try_new_link()
                self.assertEqual(service.view(self.conn, 'u1')['session']['state'], 'awaiting_consent')

    def test_timed_rate_limit_pause_expires_by_itself(self):
        self.refused_link('rate_limited')
        self.assertFalse(service.view(self.conn, 'u1')['session']['can_restart'])
        with patch('signzy_guard.time.time', return_value=signzy_guard.time.time() + signzy_guard.TIMED['rate_limited'] + 1):
            self.assertTrue(service.view(self.conn, 'u1')['session']['can_restart'])

    def test_a_retrieval_refusal_still_respects_the_cooldown(self):
        self.provider(LINK); service.create(self.conn, 'u1', self.body)
        self.provider(REFUSALS['authentication_failed'])
        service.complete(self.conn, 'u1', self.body['request_id'], {'consent_completed': True})
        self.resolve_pause()
        s = service.view(self.conn, 'u1')['session']
        self.assertEqual((s['state'], s['cooling_down']), ('unavailable', True))
        self.assertFalse(s['can_restart'])                                         # cooldown not over yet
        with patch.object(service, 'now', return_value=service.now() + timedelta(minutes=31)):
            self.assertTrue(service.view(self.conn, 'u1')['session']['can_restart'])

    def test_a_retrieval_api_pause_also_blocks_the_restart(self):
        self.refused_link('authentication_failed')
        self.resolve_pause()
        # dec3 (P0, owner rule): a 403 on the member's own retrieval request is member-scoped and
        # pauses nobody; a real per-API retrieval pause (here: rate limited) still blocks the restart.
        signzy_guard.record(self.conn, self.cfg(), 'digilocker_eaadhaar', {'error_code': 'access_denied'})
        self.assertIsNone(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_eaadhaar'))
        signzy_guard.record(self.conn, self.cfg(), 'digilocker_eaadhaar', {'error_code': 'rate_limited'})
        self.assertTrue(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_eaadhaar'))
        self.assertFalse(service.view(self.conn, 'u1')['session']['can_restart'])

    def test_outcome_unknown_is_never_restartable(self):
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect = TimeoutError()
            service.create(self.conn, 'u1', self.body)
        sid = self.body['request_id']
        row = db.fetch_one(self.conn, 'DigiLockerSession', id=sid)
        self.assertEqual(row['state'], 'outcome_unknown')
        self.resolve_pause()
        for state in ('outcome_unknown', 'creating', 'retrieving'):
            with self.subTest(state=state):
                self.conn.execute('UPDATE "DigiLockerSession" SET state=?', (state,)); self.conn.commit()
                row = db.fetch_one(self.conn, 'DigiLockerSession', id=sid)
                with patch.object(service, 'now', return_value=service.now() + timedelta(hours=2)):
                    self.assertFalse(service.retry_after_cooldown(row, self.conn, self.cfg()))
                    self.assertFalse(service.view(self.conn, 'u1')['session']['can_restart'])
                    with self.assertRaises(ApiError) as refused:
                        self.try_new_link()
                    self.assertEqual(refused.exception.code, 'session_exists')

    def test_daily_link_limit_still_applies(self):
        for _ in range(service.DAILY_LINK_LIMIT - 1):
            self.try_new_link()
            self.conn.execute('UPDATE "DigiLockerSession" SET expires_at=?', ((service.now() - timedelta(seconds=1)).isoformat(),)); self.conn.commit()
        self.body['request_id'] = str(uuid.uuid4())
        self.refused_link('authentication_failed')
        self.resolve_pause()
        view = service.view(self.conn, 'u1')
        self.assertEqual(view['attempts_left'], 0)
        self.assertFalse(view['session']['can_restart']); self.assertFalse(view['session']['service_restored'])
        with self.assertRaises(ApiError) as limit:
            self.try_new_link()
        self.assertEqual(limit.exception.code, 'rate_limited')

    def test_payment_rule_still_applies(self):
        self.refused_link('authentication_failed')
        self.resolve_pause()
        unpaid = {'required': True, 'enabled': True, 'can_begin': False, 'state': 'not_started'}
        with patch.object(verification_payment, 'view', return_value=unpaid):
            self.assertFalse(service.view(self.conn, 'u1')['session']['can_restart'])
            with self.assertRaises(ApiError) as refused:
                self.try_new_link()
            self.assertEqual(refused.exception.code, 'verification_payment_required')

    def test_consent_version_still_applies(self):
        self.refused_link('authentication_failed')
        self.resolve_pause()
        self.body.update(request_id=str(uuid.uuid4()), consent_version=service.VERSION)
        with self.assertRaises(ApiError) as refused:
            service.create(self.conn, 'u1', self.body)
        self.assertEqual(refused.exception.code, 'agreement_changed')

    def admin_tables(self):
        import re
        from pathlib import Path
        schema = Path('schema.sql').read_text(encoding='utf-8')
        for name in ('LivenessSession', 'BgvRequest', 'VerificationReset'):
            if not self.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone():
                self.conn.executescript(re.search(r'CREATE TABLE IF NOT EXISTS "' + name + r'".*?\);', schema, re.S).group(0))

    def test_admin_resets_page_lists_unavailable_sessions_with_the_reason(self):
        self.admin_tables()
        self.refused_link('authentication_failed')
        found = [c for c in verification_reset.candidates(self.conn) if c['step'] == 'digilocker']
        self.assertEqual([(c['user_id'], c['state'], c['error_code'], c['pause_active']) for c in found],
                         [('u1', 'unavailable', 'authentication_failed', True)])
        self.assertIn('authentication_failed', found[0]['reason'])
        self.assertIn('pause still active', found[0]['next_action'])
        self.resolve_pause()
        found = [c for c in verification_reset.candidates(self.conn) if c['step'] == 'digilocker']
        self.assertFalse(found[0]['pause_active'])
        self.assertIn('pause resolved', found[0]['next_action'])
        # Owner reset: reasoned, audited, and nothing is sent to the provider.
        with patch('urllib.request.build_opener') as opener:
            result = verification_reset.reset(self.conn, 'admin-1', 'u1', 'digilocker', 'Signzy key failure on 30 Nov, nothing charged', True)
            self.assertEqual(opener.call_count, 0)
        self.assertEqual((result['previous_state'], result['state']), ('unavailable', 'reset'))
        audit = db.fetch_all(self.conn, 'VerificationReset', user_id='u1')
        self.assertEqual((audit[0]['actor'], audit[0]['previous_state']), ('admin-1', 'unavailable'))


if __name__ == '__main__':
    import unittest
    unittest.main()
