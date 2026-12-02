"""bgv-results (2 Dec): court + FIR results always ended "outcome unknown".

Root cause (proven by test_sandbox_shapes_end_verified, which failed before the fix): the
automatic result lookup copied the search's private snapshot, including
provider_operation='individual_search' / 'fir_search'. work_one() then refused the mismatch
('Unsupported provider operation mapping') BEFORE any provider call, and its bare except turned
that into outcome_unknown with no log. Mock Signzy only: Client.execute is replaced throughout.
"""
import json
import logging
import os
import sqlite3
import unittest
import uuid
from unittest.mock import patch

from cryptography.fernet import Fernet

import bgv_app
import bgv_bundle
import db
import digilocker_signup as identity

# Shapes recorded from the Signzy preproduction sandbox (flat and the nested "result" envelope).
SHAPES = {
    'flat': {'individual_search': {'caseId': 'synthetic_case_123'},
             'fir_search': {'result': {'status': 1, 'verifyId': 'synthetic_fir_123'}},
             'individual_result': {'status': 1, 'cases': [], 'total': 0},
             'fir_result': {'status': 1, 'message': 'Processing done', 'cases': []}},
    'nested': {'individual_search': {'caseId': 'synthetic_case_456'},
               'fir_search': {'result': {'status': 1, 'verifyId': 'synthetic_fir_456'}},
               'individual_result': {'result': {'status': 1, 'cases': [], 'total': 0}},
               'fir_result': {'result': {'status': 1, 'message': 'Process complete', 'cases': [], 'numResults': 0}}},
}


class Harness(unittest.TestCase):
    shape = 'flat'

    def setUp(self):
        self.env = patch.dict(os.environ, {'DHASHU_BGV_APP_ENABLED': '1', 'DHASHU_BGV_POLICY_ENABLED': '0', 'SIGNZY_ENV': 'preproduction',
                                           'SIGNZY_TEST_API_KEY': 'synthetic', 'SIGNZY_RECEIPT_ENCRYPTION_KEY': Fernet.generate_key().decode()})
        self.env.start(); self.addCleanup(self.env.stop)
        self.conn = sqlite3.connect(':memory:'); self.conn.row_factory = sqlite3.Row; db.init_db(self.conn); self.addCleanup(self.conn.close)
        self.conn.execute('INSERT INTO "User" (id,journey_state) VALUES (?,?)', ('u1', 'onboarding')); self.conn.commit()
        self.sid = str(uuid.uuid4()); self.protection = bgv_app.Protection(); self.calls = []
        value = {'name': 'SYNTHETIC PERSON', 'dob': '1990-01-01', 'age': 36, 'document_address': 'SYNTHETIC ADDRESS', 'adult': True,
                 '_bundle': {'version': identity.BUNDLE_VERSION, 'accepted_at': bgv_app.stamp(), 'pan_scope': False, 'employer': ''}}
        now = bgv_app.stamp()
        self.conn.execute('INSERT INTO "DigiLockerSession" (id,user_id,environment,state,protected_session,protected_result,consent_version,created_at,updated_at,expires_at,attempts) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                          (self.sid, 'u1', 'preproduction', 'complete', self.protection.seal({'requestId': 'synthetic_request_123'}),
                           self.protection.seal(value), identity.BUNDLE_VERSION, now, now, now, 1)); self.conn.commit()

    def execute(self, operation, values, **kwargs):
        from signzy.client import OPERATIONS
        self.calls.append(operation)
        body = SHAPES[self.shape][operation]
        kwargs['evidence_sink']({'receipt_id': uuid.uuid4().hex, 'operation': operation, 'finished_at_utc': '2026-12-02T06:05:31+00:00',
                                 'provider_response': {'http_status': 200, 'json': body}})
        return {'http_status': 200, **OPERATIONS[operation].summarize(200, body)}

    def run_chain(self, rounds=8):
        with patch('bgv_app.Client.execute', side_effect=self.execute):
            for _ in range(rounds):
                bgv_bundle.schedule(self.conn)
                bgv_app.work_one(self.conn)

    def state(self, operation):
        rows = db.fetch_all(self.conn, 'BgvRequest', operation=operation)
        self.assertEqual(len(rows), 1, operation)
        return rows[0]


class RootCauseTests(Harness):
    def test_sandbox_shapes_end_verified(self):
        for shape in SHAPES:
            with self.subTest(shape=shape):
                self.setUp(); self.shape = shape
                self.run_chain()
                self.assertEqual(self.state('individual_result')['state'], 'verified')
                self.assertEqual(self.state('fir_result')['state'], 'verified')
                # Each paid search ran exactly once; each result lookup ran exactly once.
                self.assertEqual(sorted(self.calls), ['fir_result', 'fir_search', 'individual_result', 'individual_search'])

    def test_result_lookup_snapshot_names_its_own_operation(self):
        self.run_chain(rounds=3)
        for operation in ('individual_result', 'fir_result'):
            snapshot = self.protection.open(self.state(operation)['protected_input'])
            self.assertEqual(snapshot['provider_operation'], operation)
            self.assertIn('source_request_id', snapshot)

    def test_candidates_still_need_review_not_verified(self):
        SHAPES['flat_candidates'] = {**SHAPES['flat'], 'individual_result': {'status': 1, 'cases': [{'caseNo': 'X'}], 'total': 1}}
        self.addCleanup(SHAPES.pop, 'flat_candidates')
        self.shape = 'flat_candidates'
        self.run_chain()
        self.assertEqual(self.state('individual_result')['state'], 'needs_review')
        self.assertEqual(self.state('fir_result')['state'], 'verified')


class NeverSilentTests(Harness):
    def test_local_failure_logs_and_captures_and_keeps_outcome_unknown(self):
        captured = []
        with patch('bgv_result_policy.legal', side_effect=KeyError('outcome')), \
             patch('provider_failure._sentry', side_effect=lambda tags, exc=None, message=None: captured.append((tags, exc))), \
             self.assertLogs('dhashu.provider', level='ERROR') as logs:
            self.run_chain()
        row = self.state('individual_result')
        self.assertEqual(row['state'], 'outcome_unknown')
        line = next(json.loads(r.getMessage()) for r in logs.records if 'individual_result' in r.getMessage())
        self.assertEqual(line, {'event': 'provider_step_failed', 'area': 'bgv', 'operation': 'individual_result',
                                'request_id': row['id'], 'error_class': 'KeyError', 'state': 'outcome_unknown'})
        self.assertTrue(any(t['operation'] == 'individual_result' and t['error_class'] == 'KeyError' for t, _ in captured))
        # The paid evidence was sealed before the comparison failed, so it can be re-evaluated later.
        self.assertTrue(row['protected_result'])
        self.assertTrue(db.fetch_all(self.conn, 'BgvAttempt', request_id=row['id']))

    def test_log_line_and_event_carry_no_personal_data_or_provider_text(self):
        captured = []
        with patch('bgv_result_policy.legal', side_effect=ValueError('SYNTHETIC PERSON lives at SYNTHETIC ADDRESS')), \
             patch('provider_failure._sentry', side_effect=lambda tags, exc=None, message=None: captured.append((tags, exc))), \
             self.assertLogs('dhashu.provider', level='ERROR') as logs:
            self.run_chain()
        text = ' '.join(r.getMessage() for r in logs.records) + json.dumps([t for t, _ in captured])
        for secret in ('SYNTHETIC PERSON', 'SYNTHETIC ADDRESS', 'synthetic_case', 'synthetic_fir', 'cases'):
            self.assertNotIn(secret, text)

    def test_sentry_receives_only_the_exception_class(self):
        import provider_failure
        sent = []

        class Scope:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def set_tag(self, k, v): sent.append(('tag', k, v))
        fake = type('S', (), {'new_scope': staticmethod(lambda: Scope()),
                              'capture_exception': staticmethod(lambda e: sent.append(('exc', type(e).__name__, str(e)))),
                              'capture_message': staticmethod(lambda m, level=None: sent.append(('msg', m)))})
        with patch.dict('sys.modules', {'sentry_sdk': fake}):
            provider_failure.step_failed('bgv', 'fir_result', ValueError('SYNTHETIC PERSON'), 'r1')
        exc = next(s for s in sent if s[0] == 'exc')
        self.assertEqual(exc[1], 'ProviderStepFailed_ValueError')
        self.assertNotIn('SYNTHETIC', exc[2])
        self.assertIn(('tag', 'request_id', 'r1'), sent)

    def test_transport_error_is_logged_with_host_operation_class_and_timeout(self):
        import urllib.error
        from signzy.client import Client, Config
        client = Client(Config('preproduction', 'synthetic', 'partners@dhashu.com'), timeout=45)
        with patch('resilience.call', side_effect=urllib.error.URLError('timed out')), \
             patch('provider_failure._sentry'), self.assertLogs('dhashu.provider', level='ERROR') as logs:
            summary = client.execute('fir_result', {'verifyId': 'synthetic_fir_123'}, consent_confirmed=True)
        self.assertEqual(summary['outcome'], 'transport_error_outcome_unknown')
        line = json.loads(logs.records[0].getMessage())
        self.assertEqual(line, {'event': 'provider_transport_error', 'host': 'api-preproduction.signzy.app', 'operation': 'fir_result',
                                'error_class': 'URLError', 'timeout_seconds': 45, 'outcome': 'transport_error_outcome_unknown'})


if __name__ == '__main__':
    logging.basicConfig()
    unittest.main()
