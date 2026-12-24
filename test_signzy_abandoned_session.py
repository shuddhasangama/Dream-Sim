"""dec3 (P0, 3 Dec): a member who leaves DigiLocker halfway must never pause Signzy for everyone.

Production symptom: "preproduction · all checks · authentication_failed · resume: automatic" after a
member came back to the app without finishing DigiLocker; every member was blocked until an admin
reset. Root cause: the retrieval call (digilocker_eaadhaar) is made with THAT member's own Signzy
requestId; for an unfinished / cancelled / expired consent Signzy answers 401 (or 403), which
classify() maps to authentication_failed, and signzy_guard.record() turned it into a GLOBAL pause
without checking the credentials.

Now: a global authentication pause needs the guard's own probe to confirm the key is refused.
Everything else is member-scoped (after the setup window, state not_confirmed, "Try again", no
cooldown). Signzy is mocked (urllib patched, PROBE patched); nothing leaves the machine."""
import uuid
from datetime import timedelta
from unittest.mock import patch

import db
from api_contract import ApiError
import digilocker_signup as service
import signzy_guard
from signzy.client import Config
from test_digilocker_signup import DigiLockerSignupTests

_Base = type('_Base', (DigiLockerSignupTests,), {k: None for k in dir(DigiLockerSignupTests) if k.startswith('test_')})
LINK = {'result': {'requestId': 'request_12345678', 'url': 'https://api.digitallocker.gov.in/public/oauth2/1/authorize?state=request_12345678'}}
# What Signzy answers when the member's DigiLocker consent was never finished (per-request refusal).
UNFINISHED_401 = {'error': {'statusCode': 401, 'message': 'Authentication credentials were not provided for this request'}}
UNFINISHED_403 = {'error': {'statusCode': 403, 'message': 'Forbidden'}}


class AbandonedDigiLockerTests(_Base):
    def cfg(self):
        return service.configuration('u1')

    def start(self, uid='u1'):
        self.body['request_id'] = str(uuid.uuid4())
        call = self.provider(LINK)
        service.create(self.conn, uid, self.body)
        self.assertEqual(call.call_count, 1)
        return self.body['request_id']

    def come_back_unfinished(self, sid, refusal=UNFINISHED_401, probe='ok', uid='u1'):
        self.provider(refusal, status=refusal['error']['statusCode'])
        # These tests exercise the terminal, abandoned-link path. A still-valid
        # first-time setup now gets a bounded grace window (covered below).
        with patch.object(service, 'SETUP_CHECKS', 0), patch.object(signzy_guard, 'PROBE', return_value=probe) as probed:
            service.complete(self.conn, uid, sid, {'consent_completed': True})
        return probed

    def test_first_incomplete_consent_keeps_the_same_link_without_a_global_pause(self):
        sid = self.start()
        self.provider(UNFINISHED_401, status=401)
        with patch.object(signzy_guard, 'PROBE', return_value='ok'), self.assertRaises(ApiError) as error:
            service.complete(self.conn, 'u1', sid, {'consent_completed': True})
        self.assertEqual(error.exception.code, 'digilocker_not_finished')
        session = service.view(self.conn, 'u1')['session']
        self.assertEqual(session['id'], sid)
        self.assertTrue(session['setup_pending'])
        self.assertEqual(signzy_guard.status(self.conn), [])

    def test_an_abandoned_session_never_creates_a_global_pause(self):
        sid = self.start()
        probed = self.come_back_unfinished(sid)
        probed.assert_called_once()                                        # the key was checked, not assumed
        for op in ('digilocker_create_url', 'digilocker_eaadhaar', 'fir_search', 'face_match'):
            self.assertIsNone(signzy_guard.blocked(self.conn, self.cfg(), op), op)
        self.assertEqual(signzy_guard.status(self.conn), [])               # nothing for admin to reset
        s = service.view(self.conn, 'u1')['session']
        self.assertEqual(s['state'], 'not_confirmed')
        self.assertTrue(s['unfinished'])
        self.assertTrue(s['can_restart'])
        self.assertFalse(s['cooling_down'])
        self.assertEqual(s['message'], "DigiLocker wasn't finished. Try again.")
        self.assertEqual(s['error_code'], 'session_incomplete')

    def test_a_per_request_403_is_member_scoped_too(self):
        sid = self.start()
        self.come_back_unfinished(sid, refusal=UNFINISHED_403)
        self.assertIsNone(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_eaadhaar'))
        self.assertEqual(service.view(self.conn, 'u1')['session']['state'], 'not_confirmed')

    def test_probe_unreachable_is_not_a_confirmation(self):
        sid = self.start()
        self.come_back_unfinished(sid, probe='unreachable')
        self.assertIsNone(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_create_url'))

    def test_try_again_starts_a_fresh_session_at_once(self):
        sid = self.start()
        self.come_back_unfinished(sid)
        fresh = self.start()                                              # no cooldown, no session_exists
        self.assertNotEqual(fresh, sid)
        self.assertEqual(service.view(self.conn, 'u1')['session']['state'], 'awaiting_consent')

    def test_a_link_left_open_can_be_replaced_without_waiting_for_expiry(self):
        sid = self.start()                                                # opened DigiLocker, never came back
        s = service.view(self.conn, 'u1')['session']
        self.assertEqual(s['state'], 'awaiting_consent')
        self.assertTrue(s['unfinished']); self.assertTrue(s['can_restart'])
        fresh = self.start()
        self.assertEqual(db.fetch_one(self.conn, 'DigiLockerSession', id=sid)['state'], 'not_confirmed')
        self.assertEqual(service.view(self.conn, 'u1')['session']['id'], fresh)

    def test_another_member_can_start_while_one_session_is_abandoned(self):
        sid = self.start('u1')
        self.come_back_unfinished(sid)
        other = self.start('u2')
        self.assertEqual(service.view(self.conn, 'u2')['session']['id'], other)
        self.assertEqual(service.view(self.conn, 'u2')['session']['state'], 'awaiting_consent')

    def test_a_real_credential_failure_confirmed_by_the_probe_pauses_everyone(self):
        sid = self.start()
        self.come_back_unfinished(sid, probe='auth')
        pause = signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_create_url')
        self.assertIsNotNone(pause)
        self.assertEqual(pause['error_code'], 'authentication_failed')
        self.assertEqual(pause['operation'], '*')
        self.assertTrue(signzy_guard.blocked(self.conn, self.cfg(), 'fir_search'))

    def test_a_wrong_global_pause_clears_itself_from_the_member_status_read(self):
        # A pause left by the old code at deploy time: the next status read after the back-off
        # runs the existing automatic re-check once; the probe accepts the key; the pause ends.
        with patch.object(signzy_guard, 'PROBE', return_value='auth'):
            signzy_guard.record(self.conn, self.cfg(), 'digilocker_eaadhaar', {'error_code': 'authentication_failed'})
        self.assertTrue(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_create_url'))
        later = signzy_guard.time.time() + signzy_guard.BACKOFF[0] + 1
        with patch.object(signzy_guard, 'PROBE', return_value='ok') as probed, patch.object(signzy_guard.time, 'time', return_value=later):
            view = service.view(self.conn, 'u1')
            service.view(self.conn, 'u1')                                  # a second read never probes again
        probed.assert_called_once()
        self.assertEqual(view['provider_issue'], {})
        self.assertIsNone(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_create_url'))


class GuardScopeTests(_Base):
    def test_unconfirmed_401_on_a_shared_call_is_temporary_not_a_pause(self):
        cfg = Config(token='synthetic')
        with patch.object(signzy_guard, 'PROBE', return_value='ok'):
            out = signzy_guard.record(self.conn, cfg, 'digilocker_create_url', {'error_code': 'authentication_failed', 'http_status': 401})
        self.assertEqual(out['error_code'], 'provider_unavailable')
        self.assertIsNone(signzy_guard.blocked(self.conn, cfg, 'digilocker_create_url'))

    def test_liveness_request_refusal_has_its_own_words(self):
        cfg = Config(token='synthetic')
        with patch.object(signzy_guard, 'PROBE', return_value='ok'):
            out = signzy_guard.record(self.conn, cfg, 'liveness_secure_data', {'error_code': 'authentication_failed'})
        self.assertEqual(out['error_code'], 'session_incomplete')
        self.assertEqual(out['user_message'], "The face check wasn't finished. Try again.")
        self.assertIsNone(signzy_guard.blocked(self.conn, cfg, 'liveness_secure_data'))

    def test_no_provider_text_or_token_in_the_rewritten_summary(self):
        cfg = Config(token='synthetic-secret-token')
        with patch.object(signzy_guard, 'PROBE', return_value='ok'):
            out = signzy_guard.record(self.conn, cfg, 'digilocker_eaadhaar', {'error_code': 'authentication_failed'})
        self.assertNotIn('synthetic-secret-token', repr(out))
        self.assertEqual(out['scope'], 'request')

    def test_admin_pause_card_names_the_real_reason(self):
        cfg = Config(token='synthetic')
        signzy_guard.record(self.conn, cfg, 'digilocker_create_url', {'error_code': 'authentication_failed'})   # probe stub: 'auth'
        row = signzy_guard.status(self.conn)[0]
        self.assertIn('confirmed by the guard', row['reason'])
        self.assertIn('never causes this pause', row['reason'])
        self.assertEqual(row['resume'], 'automatic')
