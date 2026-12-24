"""dec3 phone fixes (owner, 3 Dec): the real phone test against production Railway with Signzy PREPRODUCTION.

Root cause of the global pause: Signzy preproduction answered HTTP 403 {"message":"No remaining API credits.
Contact support for assistance."} on every API. classify() read any 403 as access_denied ("product not
enabled", manual resume). Now:
  A1  credits wording -> credits_exhausted, a global pause that clears itself (credit-free probe), and an
      owner "Resume now" (reasoned, audited);
  A2  every request that left for Signzy is counted per operation ("Signzy calls today");
  A3  a reset keeps the last attempt's status / code / provider line / trace id (nothing personal);
  A4  an ordinary failed / abandoned / expired session is member-scoped (Try again = a FRESH session);
  A5  the face match runs at once, re-fetches by itself and carries started_at / timed_out.
Signzy is never called: urllib, PROBE and the provider client are mocked."""
import io
import json
import sqlite3
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

import auth_sessions
import db
import digilocker_signup as dl
import liveness_secure_service as face
import signzy_guard as guard
import verification_reset
from api_contract import ApiError
from bgv_app import Protection
from signzy.client import Client, Config
from signzy.errors import PAUSE_MESSAGE, action, classify
import test_admin_dashboard
import test_liveness_secure_service as tls
import test_digilocker_signup as tds

NO_CREDITS = {'message': 'No remaining API credits. Contact support for assistance.'}
LINK = {'result': {'requestId': 'request_12345678', 'url': 'https://api.digitallocker.gov.in/public/oauth2/1/authorize?state=request_12345678'}}
T0 = 1_000_000


def guard_db():
    conn = sqlite3.connect(':memory:'); conn.row_factory = sqlite3.Row
    schema = Path('schema.sql').read_text(encoding='utf-8')
    for name in ('SignzyGuard', 'AppSetting'):
        start = schema.index('CREATE TABLE IF NOT EXISTS "%s"' % name)
        conn.executescript(schema[start:schema.index(');', start) + 2])
    return conn


class CreditsClassificationTests(unittest.TestCase):     # plain unittest.TestCase
    def setUp(self):
        self.conn = guard_db(); self.cfg = Config(token='synthetic')

    def tearDown(self):
        self.conn.close()

    def test_signzy_credit_wording_is_credits_exhausted_whatever_the_status(self):
        for status, body in [(403, NO_CREDITS), (402, {'message': 'Insufficient credits'}), (200, {'error': {'reason': 'Insufficient wallet balance'}}),
                             (401, {'error': {'message': 'No remaining API credits'}}), (403, {'error': {'statusCode': 403, 'message': 'Credits exhausted'}})]:
            with self.subTest(status=status, body=body):
                self.assertEqual(classify(status, body)['error_code'], 'credits_exhausted')
        self.assertEqual(classify(403, {'message': 'Forbidden'})['error_code'], 'access_denied')   # a plain 403 is still access_denied

    def test_a_credits_answer_pauses_every_signzy_check_and_never_asks_the_probe_about_the_key(self):
        probe = mock.Mock(return_value='ok')
        with mock.patch.object(guard, 'PROBE', probe):
            guard.record(self.conn, self.cfg, 'digilocker_eaadhaar', classify(403, NO_CREDITS))   # even a request-scoped call
        probe.assert_not_called()
        for op in ('digilocker_create_url', 'digilocker_eaadhaar', 'liveness_secure_create', 'liveness_secure_data', 'face_match', 'fir_search'):
            self.assertEqual(guard.blocked(self.conn, self.cfg, op)['operation'], '*', op)
        [row] = guard.status(self.conn)
        self.assertEqual(row['reason'], 'Signzy credits are used up. Ask Signzy to add credits; checks resume automatically.')
        self.assertEqual((row['resume'], row['scope']), ('automatic', 'all'))
        self.assertEqual(guard.public_pause(self.conn, self.cfg, 'face_match'),
                         {'error_code': 'credits_exhausted', 'user_message': "Verification is paused for a short while. We'll continue automatically.",
                          'provider_paused': True, 'resumes_automatically': True})

    def test_a_summary_mislabelled_access_denied_with_credit_text_is_still_credits(self):
        out = guard.record(self.conn, self.cfg, 'digilocker_create_url', {'error_code': 'access_denied', 'http_status': 403, 'provider_message': 'No remaining API credits.'})
        self.assertEqual(out['error_code'], 'credits_exhausted')
        self.assertEqual(guard.blocked(self.conn, self.cfg, 'face_match')['error_code'], 'credits_exhausted')

    def test_every_pause_that_is_not_timed_clears_itself(self):
        self.assertEqual(guard.AUTO_RECHECK, guard.GLOBAL | {'access_denied'})
        for code in sorted(guard.AUTO_RECHECK):
            self.assertIn(code, guard.REASONS)
            self.assertEqual(action(code)['user_message'], PAUSE_MESSAGE)
        # a per-API access_denied pause re-checks too (it was manual-only)
        with mock.patch('signzy_guard.time.time', return_value=T0):
            guard.record(self.conn, self.cfg, 'fir_search', classify(403, {}))
        self.assertEqual(guard.status(self.conn)[0]['resume'], 'automatic')
        with mock.patch.object(guard, 'PROBE', return_value='ok'):
            self.assertEqual(guard.recheck_due(self.conn, self.cfg, now=T0 + 300), 'ok')
        self.assertIsNone(guard.blocked(self.conn, self.cfg, 'fir_search'))

    def test_one_probe_for_several_due_pauses_and_only_ok_resumes(self):
        with mock.patch('signzy_guard.time.time', return_value=T0):
            guard.record(self.conn, self.cfg, 'fir_search', classify(403, {}))
            guard.record(self.conn, self.cfg, 'face_match', classify(403, NO_CREDITS))
        probe = mock.Mock(return_value='credits')
        with mock.patch.object(guard, 'PROBE', probe):
            self.assertEqual(guard.recheck_due(self.conn, self.cfg, now=T0 + 300), 'credits')
        self.assertEqual(probe.call_count, 1)
        self.assertTrue(guard.blocked(self.conn, self.cfg, 'face_match'))
        with mock.patch.object(guard, 'PROBE', return_value='ok'):
            guard.recheck_due(self.conn, self.cfg, now=T0 + 1200)
        self.assertEqual(guard.status(self.conn) and [r['active'] for r in guard.status(self.conn)], [False, False])


class CallCountTests(unittest.TestCase):
    def setUp(self):
        self.conn = guard_db(); self.cfg = Config(token='synthetic')

    def tearDown(self):
        self.conn.close()

    def test_sent_calls_and_probes_are_counted_by_operation_blocked_ones_are_not(self):
        client = mock.Mock(); client.execute.return_value = {'http_status': 200}
        with mock.patch('signzy_guard.time.time', return_value=T0):
            guard.execute(self.conn, self.cfg, client, 'fir_search', {})
            guard.execute(self.conn, self.cfg, client, 'fir_search', {})
            guard.execute(self.conn, self.cfg, client, 'liveness_secure_data', {})
            guard.record(self.conn, self.cfg, 'face_match', classify(403, NO_CREDITS))
            guard.execute(self.conn, self.cfg, client, 'face_match', {})                  # blocked: nothing sent
        with mock.patch.object(guard, 'PROBE', return_value='credits'):
            guard.recheck_due(self.conn, self.cfg, now=T0 + 300)
        today = guard.calls_today(self.conn, now=T0 + 300)
        self.assertEqual({(r['operation'], r['count']) for r in today['rows']}, {('fir_search', 2), ('liveness_secure_data', 1), ('probe', 1)})
        self.assertEqual(today['total'], 4)
        self.assertEqual(client.execute.call_count, 3)
        kinds = {r['operation']: r['kind'] for r in today['rows']}
        self.assertEqual(kinds['probe'], 'probe (no credit)')
        self.assertEqual(guard.calls_today(self.conn, now=T0 + 86400 * 2)['total'], 0)    # another day

    def test_a_counter_failure_never_breaks_a_provider_call(self):
        conn = sqlite3.connect(':memory:'); conn.row_factory = sqlite3.Row; self.addCleanup(conn.close)
        schema = Path('schema.sql').read_text(encoding='utf-8'); start = schema.index('CREATE TABLE IF NOT EXISTS "SignzyGuard"')
        conn.executescript(schema[start:schema.index(');', start) + 2])                   # no AppSetting table
        client = mock.Mock(); client.execute.return_value = {'http_status': 200}
        self.assertEqual(guard.execute(conn, self.cfg, client, 'fir_search', {}), {'http_status': 200})
        self.assertEqual(guard.calls_today(conn)['total'], 0)


class ReceiptDetailTests(unittest.TestCase):
    def test_receipt_keeps_the_trace_id_but_never_provider_text(self):
        body = {'error': {'statusCode': 400, 'message': 'Aadhaar 1234 5678 9012 of x@y.in is invalid'}}
        response = io.BytesIO(json.dumps(body).encode()); response.code = 400
        response.headers = {'Content-Type': 'application/json', 'x-request-id': 'req-abc-123'}
        with mock.patch('urllib.request.build_opener') as opener:
            opener.return_value.open.return_value = response
            out = Client(Config(token='synthetic')).execute('face_match', {'firstImage': 'https://example.com/a.jpg', 'secondImage': 'https://example.com/b.jpg', 'threshold': 0.5}, consent_confirmed=True)
        self.assertEqual(out['trace_id'], 'req-abc-123')
        self.assertNotIn('provider_message', out)                                   # provider text stays in encrypted evidence
        from signzy.errors import provider_message
        self.assertEqual(provider_message(body), 'Aadhaar [number] of [email] is invalid')   # what the owner's card shows

    def test_digilocker_refusal_keeps_a_redacted_line_sealed_with_the_session(self):
        import digilocker_signup
        evidence = [{'provider_response': {'json': {'message': 'No remaining API credits. Call 9876543210'}}}]
        self.assertEqual(digilocker_signup.provider_detail(evidence), {'provider_detail': {'message': 'No remaining API credits. Call [number]'}})
        self.assertEqual(digilocker_signup.provider_detail([{}]), {})


class AdminThemeTests(unittest.TestCase):
    """dec3 phone fixes (owner, 3 Dec): one admin button system. Primary = charcoal pill with white text (hover /
    pressed #3A332F); terracotta only as an accent, never a button background; the login submit is a charcoal pill."""
    css = Path('admin_dashboard/static/dashboard.css').read_text(encoding='utf-8')

    @staticmethod
    def luminance(hex_colour):
        c = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    def contrast(self, a, b):
        x, y = sorted((self.luminance(a), self.luminance(b)), reverse=True)
        return (x + 0.05) / (y + 0.05)

    def test_primary_is_a_charcoal_pill_and_contrast_passes(self):
        self.assertIn("button{background:#25211F;border:1px solid #25211F;color:#FFFFFF;", self.css)
        self.assertIn('border-radius:999px;min-height:44px;padding:0 18px', self.css)
        self.assertIn('button:focus-visible{outline:2px solid #9E4F35;outline-offset:3px}', self.css)
        self.assertRegex(self.css, r'\.login-submit\{[^}]*border-radius:999px;background:#25211F!important;[^}]*color:#FFFFFF!important')
        for bg in ('#25211F', '#3A332F', '#287A4C'):
            self.assertGreaterEqual(self.contrast('#FFFFFF', bg), 4.5, bg)

    def test_no_terracotta_or_brown_button_background_remains(self):
        import re
        last = {}
        for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}', self.css):
            if 'button' in selector or 'login-submit' in selector:
                for sel in selector.split(','):
                    if '::' in sel:
                        continue                      # the coral accent bar / spinner pseudo-elements are accents, not backgrounds
                    m = re.search(r'background(?:-color)?:\s*([^;!}]+)', body)
                    if m:
                        last[sel.strip()] = m.group(1).strip().lower()
        brown = {k: v for k, v in last.items() if any(t in v for t in ('terracotta', '#9e4f35', '#86412c', '#703624', '#b25c3f', '#ed7658', '#e0603f'))}
        self.assertEqual(brown, {})


_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})


class AdminResumeTests(_Admin):
    def pause(self):
        guard.record(self.conn, Config(token='synthetic'), 'digilocker_create_url', classify(403, NO_CREDITS))

    def post(self, body, csrf=True):
        headers = {'Origin': 'http://localhost', **({'X-CSRF-Token': self.csrf()} if csrf else {})}
        return self.client.post('/api/signzy/resume', json=body, headers=headers)

    def test_owner_resumes_an_active_pause_with_a_reason_and_it_is_audited(self):
        self.pause(); self.login()
        report = self.client.get('/api/reports/signzy').get_json()
        self.assertTrue(report['can_resume'])
        self.assertIn('calls_today', report)
        self.assertEqual([(r['error_code'], r['active']) for r in report['rows']], [('credits_exhausted', True)])
        body = {'environment': 'preproduction', 'operation': '*', 'reason': 'Signzy added credits (ticket confirmed)'}
        self.assertEqual(self.post(body, csrf=False).status_code, 403)                                    # CSRF
        for bad in ('', 'x' * 201, 'call me on 9876543210', 'mail a@b.com'):
            self.assertEqual(self.post({**body, 'reason': bad}).status_code, 400, bad)
        r = self.post(body)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIsNone(guard.blocked(self.conn, Config(token='synthetic'), 'face_match'))
        row = self.conn.execute('SELECT resume_reason, active FROM "SignzyGuard"').fetchone()
        self.assertEqual(tuple(row), ('Resumed by the owner: Signzy added credits (ticket confirmed)', 0))
        actions = [a[0] for a in self.conn.execute('SELECT action FROM "AdminAudit" WHERE section=?', ('signzy',)).fetchall()]
        self.assertIn('signzy_resume', actions)
        self.assertEqual(self.post(body).status_code, 409)                                                # nothing active now

    def test_support_and_marketing_cannot_resume(self):
        self.pause()
        for role in ('support', 'marketing'):
            self.login(role=role)
            self.assertEqual(self.post({'environment': 'preproduction', 'operation': '*', 'reason': 'try'}).status_code, 403)
        self.assertTrue(guard.blocked(self.conn, Config(token='synthetic'), 'face_match'))


_DL = type('_DL', (tds.DigiLockerSignupTests,), {k: None for k in dir(tds.DigiLockerSignupTests) if k.startswith('test_')})


class DigiLockerMemberStateTests(_DL):
    def cfg(self):
        return dl.configuration('u1')

    def new_link(self, body=LINK, status=200):
        call = self.provider(body, status=status)
        dl.create(self.conn, 'u1', self.body)
        return call

    def test_global_credits_pause_is_paused_not_the_members_fault(self):
        self.new_link({'error': {'statusCode': 403, 'message': NO_CREDITS['message']}}, 403)
        v = dl.view(self.conn, 'u1')
        self.assertEqual((v['member_state'], v['provider_paused'], v['can_restart']), ('paused', True, False))
        self.assertEqual(v['user_message'], PAUSE_MESSAGE)
        self.assertEqual(guard.blocked(self.conn, self.cfg(), 'liveness_secure_create')['error_code'], 'credits_exhausted')

    def test_an_unfinished_session_is_retry_and_try_again_is_a_fresh_signzy_session(self):
        self.new_link()
        first = self.body['request_id']
        self.provider({'error': {'statusCode': 401, 'message': 'Authentication credentials were not provided'}}, 401)
        with mock.patch.object(guard, 'PROBE', return_value='ok'), mock.patch.object(dl, 'SETUP_CHECKS', 1):
            with self.assertRaises(ApiError) as waiting:
                dl.complete(self.conn, 'u1', first, {'consent_completed': True})
            self.assertEqual(waiting.exception.code,'digilocker_not_finished')
            self.assertTrue(dl.view(self.conn,'u1')['session']['setup_pending'])
            with mock.patch.object(dl,'now',return_value=dl.now()+timedelta(seconds=dl.SETUP_GAP_SECONDS+1)):
                self.provider({'error': {'statusCode': 401, 'message': 'Authentication credentials were not provided'}}, 401)
                dl.complete(self.conn, 'u1', first, {'consent_completed': True})
        v = dl.view(self.conn, 'u1')
        self.assertEqual((v['member_state'], v['provider_paused'], v['can_restart']), ('retry', False, True))
        self.assertEqual(v['user_message'], "DigiLocker wasn't finished. Try again.")
        self.assertEqual(guard.status(self.conn), [])                                    # nobody else paused
        call = self.new_link()                                                           # the app re-sends the OLD request id
        self.assertEqual(call.call_count, 1)
        latest = dl.view(self.conn, 'u1')['session']
        self.assertNotEqual(latest['id'], first)                                         # a fresh session, never the old one
        self.assertEqual(latest['state'], 'awaiting_consent')

    def test_after_an_owner_reset_the_old_id_is_never_reused(self):
        self.new_link({'error': {'statusCode': 400, 'message': 'Invalid request'}}, 400)   # refused, no pause
        sid = self.body['request_id']
        self.conn.execute('UPDATE "DigiLockerSession" SET state=? WHERE id=?', ('reset', sid)); self.conn.commit()
        self.assertEqual(dl.view(self.conn, 'u1')['member_state'], 'retry')
        self.new_link()
        self.assertNotEqual(dl.view(self.conn, 'u1')['session']['id'], sid)

    def test_a_live_link_is_still_idempotent(self):
        self.new_link()
        call = self.new_link()
        self.assertEqual(call.call_count, 0)
        self.assertEqual(dl.view(self.conn, 'u1')['member_state'], 'action')


class LivenessDec3Tests(tls.HostedLivenessTests):
    test_full_flow_snapshot_once_and_selfie_reuse_without_generation = None
    test_pending_cooldown_and_three_get_cap = None
    test_mismatched_session_and_failed_match_do_not_pass_or_download = None
    test_failed_match_not_marked_live_identity_verified = None
    test_unknown_create_is_not_replayed = None
    test_owner_routes_and_no_other_account_token_access = None
    test_delete_preserves_paid_ledger_and_removes_original = None
    test_expiry_removes_image_but_retains_check_summary = None

    def refusing(self, operation, status, body):
        class Refusing(tls.FakeClient):
            def execute(inner, op, values, **kwargs):
                if op != operation:
                    return tls.FakeClient.execute(inner, op, values, **kwargs)
                inner.calls.append(op)
                summary = {'http_status': status, **classify(status, body)}
                kwargs['evidence_sink']({'provider_response': {'http_status': status, 'json': body, 'headers': {'x-request-id': 'trace-77'}}})
                return summary
        return Refusing

    def test_an_abandoned_capture_is_member_retry_with_a_fresh_session(self):
        flow = self.create()
        with mock.patch.object(guard, 'PROBE', return_value='ok'):
            face.queue_get(self.conn, 'owner', flow)
            face.work_one(self.conn, self.refusing('liveness_secure_data', 401, {'message': 'Unauthorized'}))
        v = face.view(self.conn, 'owner')
        self.assertEqual((v['state'], v['member_state'], v['can_restart'], v['provider_paused']), ('abandoned', 'retry', True, False))
        self.assertEqual(v['user_message'], "The face check wasn't finished. Try again.")
        self.assertEqual(verification_reset.candidates(self.conn), [])                    # never "stuck: can be reset"
        self.assertEqual(guard.status(self.conn), [])
        face.queue_create(self.conn, 'owner', {'consent': True, 'consent_version': face.VERSION})
        r = face.row(self.conn, 'owner')
        self.assertEqual(r['state'], 'queued_create'); self.assertNotEqual(r['flow_id'], flow)
        self.assertIsNone(r['protected_session'])
        self.assertEqual(r['retry_count'], 1)

    def test_expired_and_failed_are_member_scoped_and_limited(self):
        self.create()
        for state in ('expired', 'failed'):
            self.conn.execute('UPDATE "LivenessSession" SET state=?, retry_count=0, retry_window_start=NULL', (state,)); self.conn.commit()
            self.assertEqual(face.view(self.conn, 'owner')['member_state'], 'retry')
            self.assertEqual(verification_reset.candidates(self.conn), [])
        self.conn.execute('UPDATE "LivenessSession" SET retry_count=?, retry_window_start=?', (face.RETRY_LIMIT, face.stamp())); self.conn.commit()
        v = face.view(self.conn, 'owner')
        self.assertFalse(v['can_restart']); self.assertIsNotNone(v['restart_after'])
        with self.assertRaises(ApiError) as limit:
            face.queue_create(self.conn, 'owner', {'consent': True, 'consent_version': face.VERSION})
        self.assertEqual(limit.exception.code, 'face_retry_limit')

    def test_a_credits_pause_on_create_waits_and_continues_by_itself(self):
        face.queue_create(self.conn, 'owner', {'consent': True, 'consent_version': face.VERSION})
        face.work_one(self.conn, self.refusing('liveness_secure_create', 403, NO_CREDITS))
        v = face.view(self.conn, 'owner')
        self.assertEqual((v['state'], v['member_state'], v['provider_paused']), ('queued_create', 'paused', True))
        self.assertEqual(v['user_message'], PAUSE_MESSAGE)
        self.assertFalse(face.work_one(self.conn, tls.FakeClient))                       # held while paused: nothing sent
        guard.resume(self.conn, Config.from_env(), '*', 'Credits added')
        self.assertTrue(face.work_one(self.conn, tls.FakeClient))
        self.assertEqual(face.view(self.conn, 'owner')['state'], 'awaiting_capture')

    def test_not_completed_yet_is_fetched_again_by_itself_quickly(self):
        flow = self.create(); tls.FakeClient.pending = True
        face.queue_get(self.conn, 'owner', flow)
        face.work_one(self.conn, tls.FakeClient)
        r = face.row(self.conn, 'owner')
        self.assertEqual(r['state'], 'pending')
        gap = (datetime.fromisoformat(r['next_fetch_at']) - datetime.now(timezone.utc)).total_seconds()
        self.assertLessEqual(gap, face.POLL_GAP)
        tls.FakeClient.pending = False
        self.conn.execute('UPDATE "LivenessSession" SET next_fetch_at=?', ('2000',)); self.conn.commit()
        self.assertTrue(face.work_one(self.conn, tls.FakeClient, lambda url: self.photo))   # no member tap
        self.assertEqual(face.view(self.conn, 'owner')['state'], 'matched')
        self.assertEqual(tls.FakeClient.calls.count('liveness_secure_data'), 2)

    def test_started_at_expected_time_and_timeout(self):
        flow = self.create()
        face.queue_get(self.conn, 'owner', flow)
        v = face.view(self.conn, 'owner')
        self.assertEqual((v['member_state'], v['expected_seconds'], v['timed_out']), ('working', 60, False))
        self.assertEqual(v['user_message'], 'Matching your face with Aadhaar. Usually under a minute.')
        self.assertIsNotNone(v['started_at'])
        later = datetime.now(timezone.utc) + timedelta(seconds=face.CHECK_TIMEOUT_SECONDS + 1)
        with mock.patch.object(face, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = later
            v = face.view(self.conn, 'owner')
            self.assertEqual((v['timed_out'], v['member_state'], v['can_restart']), (True, 'retry', True))
            face.queue_create(self.conn, 'owner', {'consent': True, 'consent_version': face.VERSION})
        self.assertNotEqual(face.row(self.conn, 'owner')['flow_id'], flow)

    def test_the_route_runs_the_match_at_once(self):
        flow = self.create()
        with mock.patch.dict('os.environ', {'DHASHU_LIVENESS_INLINE': '1'}), \
                mock.patch.object(face, 'inline_client', tls.FakeClient), \
                mock.patch('digilocker_photo_cache.download', return_value=self.photo):
            self.assertTrue(face.run_inline(self.conn, 'owner') is False)                   # nothing queued yet
            face.queue_get(self.conn, 'owner', flow)
            self.assertTrue(face.run_inline(self.conn, 'owner'))
        self.assertEqual(face.view(self.conn, 'owner')['state'], 'matched')

    def test_reset_keeps_the_last_attempt_without_personal_data(self):
        face.queue_create(self.conn, 'owner', {'consent': True, 'consent_version': face.VERSION})
        def boom(config):
            raise TimeoutError()
        face.work_one(self.conn, boom)                                                    # unknown: a real stuck step
        result = {'summary': {'http_status': 403, 'error_code': 'provider_error', 'trace_id': 'trace-77'},
                  'evidence': {'provider_response': {'json': {'error': {'message': 'Session 1234567890 for a@b.in refused'}, 'result': {'name': 'PRIVATE NAME'}}}}}
        self.conn.execute('UPDATE "LivenessSession" SET protected_result=?', (Protection().seal(result),)); self.conn.commit()
        [item] = verification_reset.candidates(self.conn)
        self.assertEqual(item['last_attempt'], {'http_status': 403, 'error_code': 'provider_error', 'provider_message': 'Session [number] for [email] refused',
                                                'trace_id': 'trace-77', 'at': face.row(self.conn, 'owner')['updated_at']})
        self.assertNotIn('PRIVATE NAME', json.dumps(item))
        out = verification_reset.reset(self.conn, 'admin-1', 'owner', 'liveness', 'Checked with Signzy', True)
        self.assertEqual(out['last_attempt']['trace_id'], 'trace-77')
        [h] = verification_reset.history(self.conn)
        self.assertEqual(h['reason'], 'Checked with Signzy')
        self.assertEqual(h['last_attempt'], 'HTTP 403 · provider_error · "Session [number] for [email] refused" · trace trace-77')
        import bgv_repair
        self.assertTrue(hasattr(bgv_repair, 'board'))


if __name__ == '__main__':
    import unittest
    unittest.main()
