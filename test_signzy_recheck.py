"""speed-verify add-on 5: an authentication_failed Signzy pause re-checks itself after a
back-off (5, 15, then every 60 minutes) with one lightweight provider call and resumes on
success; billing/credit pauses never auto-resume; members see the catalogue message; the
owner sees code, timing and re-check state; logs and Sentry get only the error code.
Never calls Signzy: the probe and urlopen are mocked."""
import io
import json
import logging
import sqlite3
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

import signzy_guard as guard
from signzy.client import Config
from signzy.errors import action, classify
import test_admin_dashboard

TOKEN = 'synthetic-token-NEVER-LOGGED'
T0 = 1_000_000


class RecheckTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        schema = Path('schema.sql').read_text(encoding='utf-8')
        start = schema.index('CREATE TABLE IF NOT EXISTS "SignzyGuard"')
        self.conn.executescript(schema[start:schema.index(');', start) + 2])
        self.cfg = Config(token=TOKEN)

    def tearDown(self):
        self.conn.close()

    def pause(self, status=401, body=None, at=T0):
        with mock.patch('signzy_guard.time.time', return_value=at):
            guard.record(self.conn, self.cfg, 'face_match', classify(status, {'message': 'Invalid authentication credentials'} if body is None else body))

    def recheck(self, at, result='auth'):
        probe = mock.Mock(return_value=result)
        with mock.patch.object(guard, 'PROBE', probe):
            out = guard.recheck_due(self.conn, self.cfg, now=at)
        return out, probe.call_count

    def test_backoff_is_5_15_then_60_minutes_with_one_probe_each(self):
        self.pause()
        self.assertTrue(guard.blocked(self.conn, self.cfg, 'face_match'))
        self.assertEqual(self.recheck(T0 + 299), (None, 0))                  # not yet
        self.assertEqual(self.recheck(T0 + 300), ('auth', 1))                # 5 min
        self.assertEqual(self.recheck(T0 + 300 + 899), (None, 0))
        self.assertEqual(self.recheck(T0 + 300 + 900), ('auth', 1))          # +15 min
        t = T0 + 1200
        for _ in range(3):                                                  # then hourly
            self.assertEqual(self.recheck(t + 3599), (None, 0))
            t += 3600
            self.assertEqual(self.recheck(t), ('auth', 1))
        row = self.conn.execute('SELECT recheck_count, last_recheck_at, active FROM "SignzyGuard"').fetchone()
        self.assertEqual(tuple(row), (5, t, 1))
        self.assertTrue(guard.blocked(self.conn, self.cfg, 'face_match'))    # still paused

    def test_success_resumes_and_a_new_failure_restarts_the_backoff(self):
        self.pause()
        self.assertEqual(self.recheck(T0 + 300, 'ok'), ('ok', 1))
        self.assertIsNone(guard.blocked(self.conn, self.cfg, 'face_match'))
        self.assertEqual(self.recheck(T0 + 5000), (None, 0))                 # nothing left to re-check
        self.pause(at=T0 + 6000)
        self.assertEqual(tuple(self.conn.execute('SELECT recheck_count, last_recheck_at FROM "SignzyGuard"').fetchone()), (0, None))
        self.assertEqual(self.recheck(T0 + 6299), (None, 0))
        self.assertEqual(self.recheck(T0 + 6300, 'ok'), ('ok', 1))

    def test_unreachable_provider_counts_as_a_recheck_and_stays_paused(self):
        self.pause()
        self.assertEqual(self.recheck(T0 + 300, 'unreachable'), ('unreachable', 1))
        self.assertTrue(guard.blocked(self.conn, self.cfg, 'face_match'))

    def test_billing_and_credit_pauses_now_resume_automatically_on_ok_only(self):
        # dec3 phone fixes (owner, 3 Dec; deliberately changed): billing/credit pauses were manual-only. Every
        # pause now re-checks itself; only a probe 'ok' ends it, 'credits' / 'auth' / 'unreachable' keep it.
        for status, body in [(402, {}), (200, {'error': {'reason': 'Insufficient wallet balance', 'status': 400}}),
                             (403, {'message': 'No remaining API credits. Contact support for assistance.'})]:
            self.conn.execute('DELETE FROM "SignzyGuard"'); self.conn.commit()
            self.pause(status, body)
            self.assertEqual(self.recheck(T0 + 299, 'ok'), (None, 0))                # back-off first
            self.assertEqual(self.recheck(T0 + 300, 'credits'), ('credits', 1))     # still no credits
            self.assertTrue(guard.blocked(self.conn, self.cfg, 'face_match'))
            self.assertEqual(self.recheck(T0 + 1200, 'ok'), ('ok', 1))
            self.assertIsNone(guard.blocked(self.conn, self.cfg, 'face_match'))
            self.pause(status, body, at=T0 + 2000)
            guard.resume(self.conn, self.cfg, '*', 'Top up confirmed')       # manual resume still works
            self.assertIsNone(guard.blocked(self.conn, self.cfg, 'face_match'))

    def test_the_claim_is_atomic_so_two_callers_probe_once(self):
        self.pause()
        first = self.recheck(T0 + 300)
        second = self.recheck(T0 + 300)                                     # same moment, second worker
        self.assertEqual((first[1], second[1]), (1, 0))

    def test_other_credentials_and_environments_are_untouched(self):
        self.pause()
        other = Config(token='a-different-key')
        probe = mock.Mock(return_value='ok')
        with mock.patch.object(guard, 'PROBE', probe):
            self.assertIsNone(guard.recheck_due(self.conn, other, now=T0 + 300))
            self.assertIsNone(guard.recheck_due(self.conn, Config(token=''), now=T0 + 300))
        probe.assert_not_called()

    def test_members_see_the_temporary_message(self):
        self.pause()
        # dec3 phone fixes (owner, 3 Dec; deliberately changed): one calm line for every pause (they all end by themselves).
        message = "Verification is paused for a short while. We'll continue automatically."
        self.assertEqual(action('authentication_failed')['user_message'], message)
        self.assertEqual(guard.public_pause(self.conn, self.cfg, 'face_match')['user_message'], message)
        with self.assertRaises(Exception) as caught:
            guard.require_available(self.conn, self.cfg, 'face_match')
        self.assertEqual((caught.exception.code, caught.exception.status), ('provider_paused', 503))
        catalogue = json.loads(Path('mobile/src/errorCatalogue.json').read_text(encoding='utf-8'))
        self.assertEqual(catalogue['codes']['provider_paused']['message'], message)

    def test_logs_and_sentry_get_only_the_code(self):
        sent = []
        fake_sentry = mock.Mock(capture_message=lambda text, **kw: sent.append(text))
        with self.assertLogs('dhashu.signzy_guard', level='WARNING') as logs, \
                mock.patch.dict('sys.modules', {'sentry_sdk': fake_sentry}):
            self.pause(401, {'message': 'Invalid authentication credentials for partners@example.com'})
            self.recheck(T0 + 300, 'auth')
            self.recheck(T0 + 1200, 'ok')
        joined = '\n'.join(logs.output + sent)
        self.assertIn('authentication_failed', joined)
        for secret in (TOKEN, 'partners@example.com', 'Invalid authentication', guard.prefix(self.cfg)):
            self.assertNotIn(secret, joined)
        self.assertEqual(sent, ['Signzy guard paused: authentication_failed', 'Signzy guard resumed after re-check: authentication_failed'])

    def test_owner_status_shows_code_timing_and_recheck_without_the_credential(self):
        self.pause()
        self.recheck(T0 + 300)
        with mock.patch('signzy_guard.time.time', return_value=T0 + 400):
            [row] = guard.status(self.conn)
        self.assertEqual({k: row[k] for k in ('error_code', 'active', 'resume', 'recheck_count', 'last_recheck_at', 'next_recheck_at', 'paused_at')},
                         {'error_code': 'authentication_failed', 'active': True, 'resume': 'automatic', 'recheck_count': 1,
                          'last_recheck_at': T0 + 300, 'next_recheck_at': T0 + 1200, 'paused_at': T0})
        self.assertNotIn(guard.prefix(self.cfg), json.dumps(row))


class ProbeTests(unittest.TestCase):
    """dec3 phone fixes (owner, 3 Dec; deliberately changed): the probe is no longer a GET on the API base
    (which could never see "No remaining API credits"). It POSTs an EMPTY body ({}) to the DigiLocker create
    URL: a validation error proves key + credits; it can never create a session or use a credit. Mocked transport."""
    cfg = Config(token=TOKEN)
    URL = 'https://api-preproduction.signzy.app/api/v3/digilocker-v2/createUrl'

    @staticmethod
    def http(code, body):
        return HTTPError('u', code, 'x', {}, io.BytesIO(json.dumps(body).encode()))

    def test_outcomes(self):
        cases = [
            (mock.MagicMock(**{'__enter__.return_value': mock.Mock(status=200, **{'read.return_value': b'{}'})}), 'ok'),
            (self.http(400, {'error': {'message': 'callbackUrl is required'}}), 'ok'),        # validation error: key + credits fine
            (self.http(422, {'message': 'Invalid request'}), 'ok'),
            (self.http(404, {}), 'ok'),
            (self.http(403, {'message': 'No remaining API credits. Contact support for assistance.'}), 'credits'),
            (self.http(402, {'error': {'reason': 'Insufficient wallet balance'}}), 'credits'),
            (self.http(401, {'message': 'Unauthorized'}), 'auth'),
            (self.http(403, {'message': 'Invalid API key'}), 'auth'),
            (self.http(503, {}), 'unreachable'),
            (OSError('down'), 'unreachable'),
        ]
        for answer, expected in cases:
            kw = {'side_effect': answer} if isinstance(answer, BaseException) else {'return_value': answer}
            with self.subTest(expected=expected), mock.patch('signzy_guard.urllib.request.urlopen', **kw) as opener:
                self.assertEqual(guard.probe(self.cfg), expected)
            request = opener.call_args[0][0]
            self.assertEqual((request.get_method(), request.full_url), ('POST', self.URL))

    def test_the_body_sent_is_empty_so_nothing_can_be_created_or_billed(self):
        with mock.patch('signzy_guard.urllib.request.urlopen', side_effect=self.http(400, {})) as opener:
            guard.probe(self.cfg)
        request = opener.call_args[0][0]
        self.assertEqual(request.data, b'{}')
        self.assertEqual(json.loads(request.data), {})
        for field in ('callbackUrl', 'docType', 'purpose', 'internalId', 'serviceName'):
            self.assertNotIn(field, request.data.decode())
        self.assertEqual(request.get_header('Authorization'), TOKEN)                   # an authenticated request
        self.assertEqual(guard.PROBE_OPERATION, 'digilocker_create_url')

    def test_a_credits_probe_keeps_the_pause(self):
        conn = sqlite3.connect(':memory:'); conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        schema = Path('schema.sql').read_text(encoding='utf-8')
        start = schema.index('CREATE TABLE IF NOT EXISTS "SignzyGuard"')
        conn.executescript(schema[start:schema.index(');', start) + 2])
        self.addCleanup(setattr, guard, 'PROBE', guard.PROBE)
        guard.PROBE = guard.probe                                   # the real probe, over a mocked urlopen
        with mock.patch('signzy_guard.time.time', return_value=T0):
            guard.record(conn, self.cfg, 'digilocker_create_url', classify(403, {'message': 'No remaining API credits. Contact support for assistance.'}))
        row = guard.blocked(conn, self.cfg, 'liveness_secure_create')
        self.assertEqual((row['error_code'], row['operation']), ('credits_exhausted', '*'))   # every Signzy check
        with mock.patch('signzy_guard.urllib.request.urlopen', side_effect=self.http(403, {'message': 'No remaining API credits.'})):
            self.assertEqual(guard.recheck_due(conn, self.cfg, now=T0 + 300), 'credits')
        self.assertTrue(guard.blocked(conn, self.cfg, 'face_match'))
        with mock.patch('signzy_guard.urllib.request.urlopen', side_effect=self.http(400, {'message': 'callbackUrl is required'})):
            self.assertEqual(guard.recheck_due(conn, self.cfg, now=T0 + 1200), 'ok')
        self.assertIsNone(guard.blocked(conn, self.cfg, 'face_match'))


_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})


class SignzyAdminTests(_Admin):
    def test_owner_sees_pauses_audited_and_support_is_refused(self):
        cfg = Config(token=TOKEN)
        guard.record(self.conn, cfg, 'face_match', classify(401, {}))
        self.login()
        r = self.client.get('/api/reports/signzy')
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data['backoff_minutes'], [5, 15, 60])
        self.assertEqual([(x['error_code'], x['resume'], x['active']) for x in data['rows']], [('authentication_failed', 'automatic', True)])
        self.assertNotIn(TOKEN, r.get_data(as_text=True))
        self.assertNotIn(guard.prefix(cfg), r.get_data(as_text=True))
        self.assertIn('signzy', self.client.get('/api/session').get_json()['sections'])
        actions = {row['action'] for row in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()}
        self.assertIn('report_view', actions)
        self.conn.execute('UPDATE "AdminIdentity" SET role = ?', ('support',)); self.conn.commit()
        self.assertEqual(self.client.get('/api/reports/signzy').status_code, 403)


class WorkerTests(unittest.TestCase):
    def test_worker_step_runs_the_recheck_and_survives_its_failure(self):
        import bgv_worker
        conn = mock.Mock()
        with mock.patch.object(bgv_worker.signzy_guard if hasattr(bgv_worker, 'signzy_guard') else guard, 'recheck_due', side_effect=RuntimeError('x')) as due, \
                mock.patch('bgv_worker.bgv_app.config', return_value=Config(token=TOKEN)), \
                self.assertLogs(level='ERROR') as logs:
            bgv_worker._signzy_recheck(conn)
        due.assert_called_once()
        self.assertNotIn(TOKEN, '\n'.join(logs.output))


if __name__ == '__main__':
    unittest.main()
