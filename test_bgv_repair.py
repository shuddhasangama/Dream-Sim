"""bgv-results (2 Dec): the owner's Re-check result and Satisfied / Not satisfied / Waive.

The member is built like su_907ff5744d19 on production: paid, DigiLocker complete, face matched,
policy case assigned, both searches result_available, both result lookups outcome_unknown with the
2 Dec bug signature (no stored answer: the lookup never reached Signzy), salaried employment
not_confirmed. Mock Signzy only: Client.execute is replaced and records every operation.
"""
import json
import os
import uuid
from unittest.mock import patch

from cryptography.fernet import Fernet

import bgv_app
import bgv_bundle
import bgv_policy
import bgv_repair
import db
import digilocker_signup as identity
import test_admin_dashboard
from api_contract import ApiError
from test_bgv_results_fix import SHAPES

KEY = Fernet.generate_key().decode()
# These fixtures model the production member with employment screening switched ON (an employment row exists);
# tests of the default (switched off) patch DHASHU_EMPLOYMENT_CHECK_ENABLED to '0' themselves.
ENV = {'DHASHU_BGV_APP_ENABLED': '1', 'DHASHU_BGV_POLICY_ENABLED': '1', 'SIGNZY_ENV': 'preproduction',
       'SIGNZY_TEST_API_KEY': 'synthetic', 'SIGNZY_RECEIPT_ENCRYPTION_KEY': KEY, 'DHASHU_BILLING_MODE': 'disabled',
       'DHASHU_EMPLOYMENT_CHECK_ENABLED': '1'}
REASON = 'Checked the worker log: lookup never sent.'


class Member:
    """Builds the production member and drives the mocked worker."""

    def __init__(self, conn, uid='su_907ff5744d19'):
        self.conn, self.uid, self.calls = conn, uid, []
        self.protection = bgv_app.Protection()
        bgv_policy.seed(conn)
        db.insert_row(conn, 'User', {'id': uid, 'journey_state': 'onboarding', 'bgv_status': 'pending', 'stats_json': '{}'})
        conn.commit()
        bgv_policy.assign(conn, uid, 'IN', 'BLR', 'Synthetic pilot member')
        check = lambda key: db.fetch_one(conn, 'BgvCaseCheck', case_id=db.fetch_one(conn, 'User', id=uid)['active_bgv_case_id'], check_definition_id=key)['id']
        self.check = check
        self.sid = str(uuid.uuid4()); now = bgv_app.stamp()
        value = {'name': 'SYNTHETIC PERSON', 'dob': '1990-01-01', 'age': 36, 'age_as_of': '2026-12-02', 'document_address': 'SYNTHETIC ADDRESS', 'adult': True,
                 '_bundle': {'version': identity.BUNDLE_VERSION, 'accepted_at': now, 'pan_scope': False, 'employer': ''}}
        conn.execute('INSERT INTO "DigiLockerSession" (id,user_id,environment,state,protected_session,protected_result,consent_version,created_at,updated_at,expires_at,attempts,case_check_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                     (self.sid, uid, 'preproduction', 'complete', self.protection.seal({'requestId': 'synthetic_request_123'}), self.protection.seal(value),
                      identity.BUNDLE_VERSION, now, now, now, 1, check('identity_details')))
        conn.execute('INSERT INTO "LivenessSession" (id,flow_id,state,digilocker_session_id,next_fetch_at,consent_version,consent_at,created_at,updated_at,capture_until,expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                     (uid, uuid.uuid4().hex, 'matched', self.sid, now, 'v1', now, now, now, now, now))
        stats = {'signup_version': 3, 'signup_submitted': True, 'identity_session_id': self.sid, 'identity_environment': 'preproduction',
                 'employment_category': 'Salaried', 'age': 36, 'gender': 'female', 'city': 'Bangalore'}
        conn.execute('UPDATE "User" SET stats_json=? WHERE id=?', (json.dumps(stats), uid)); conn.commit()

    def execute(self, operation, values, **kwargs):
        from signzy.client import OPERATIONS
        self.calls.append(operation)
        body = SHAPES['flat'][operation]
        kwargs['evidence_sink']({'receipt_id': uuid.uuid4().hex, 'operation': operation, 'provider_response': {'http_status': 200, 'json': body}})
        return {'http_status': 200, **OPERATIONS[operation].summarize(200, body)}

    def worker(self, rounds=8):
        with patch('bgv_app.Client.execute', side_effect=self.execute):
            for _ in range(rounds):
                bgv_bundle.schedule(self.conn)
                bgv_app.work_one(self.conn)

    def row(self, operation):
        rows = db.fetch_all(self.conn, 'BgvRequest', user_id=self.uid, operation=operation)
        return max(rows, key=lambda r: r['created_at']) if rows else None

    def as_on_production(self):
        """Searches done, result lookups stuck exactly as the 2 Dec bug left them."""
        with patch('bgv_app.Client.execute', side_effect=self.execute):
            for _ in range(2):                        # the two paid searches, nothing else
                bgv_bundle.schedule(self.conn)
                bgv_app.work_one(self.conn)
            bgv_bundle.schedule(self.conn)            # queues the two result lookups
        assert sorted(self.calls) == ['fir_search', 'individual_search'], self.calls
        for operation, search in bgv_repair.SEARCH_OF.items():
            row = self.row(operation)
            snapshot = self.protection.open(row['protected_input']); snapshot['provider_operation'] = search
            self.conn.execute('UPDATE "BgvRequest" SET state=?,protected_input=?,summary_json=? WHERE id=?',
                              ('outcome_unknown', self.protection.seal(snapshot), json.dumps({'message': 'Support review needed. Please do not resubmit.'}), row['id']))
        self.conn.commit()
        self.employment('not_confirmed')
        self.calls.clear()

    def employment(self, state):
        rid, now = str(uuid.uuid4()), bgv_app.stamp()
        self.conn.execute('INSERT INTO "BgvRequest" (id,user_id,operation,environment,state,protected_input,protected_result,summary_json,created_at,updated_at,case_check_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                          (rid, self.uid, 'current_employer', 'preproduction', state, self.protection.seal({'inputs': {}, 'declared': {}}),
                           self.protection.seal({'provider_response': {'http_status': 200, 'json': {'result': []}}}), '{}', now, now, self.check('current_employer')))
        self.conn.execute('INSERT INTO "BgvAttempt" (id,request_id,protected_evidence,created_at) VALUES (?,?,?,?)', (uuid.uuid4().hex, rid, 'sealed', now))
        self.conn.commit()
        return rid


class Base(test_admin_dashboard.AdminDashboardTests):
    pass


for name in [n for n in dir(test_admin_dashboard.AdminDashboardTests) if n.startswith('test_')]:
    setattr(Base, name, None)


class RepairTests(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.m = Member(self.conn); self.m.as_on_production()

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def test_production_state_is_reproduced(self):
        self.assertEqual(self.m.row('individual_result')['state'], 'outcome_unknown')
        self.assertEqual(self.m.row('fir_result')['state'], 'outcome_unknown')
        self.assertFalse(db.fetch_all(self.conn, 'BgvAttempt', request_id=self.m.row('fir_result')['id']))
        checks = {c['check']: c for c in bgv_repair.member_checks(self.conn, self.m.uid)['checks']}
        self.assertEqual(checks['court']['actions'], ['recheck'])
        self.assertEqual(checks['fir']['plain'], 'Result not received')
        self.assertEqual(checks['employment']['actions'], ['satisfied', 'not_satisfied', 'waived'])

    def test_first_lookup_runs_only_the_result_endpoints_never_the_paid_searches(self):
        for op in ('individual_result', 'fir_result'):
            out = bgv_repair.recheck_result(self.conn, self.m.uid, self.m.row(op)['id'], REASON)
            self.assertEqual((out['mode'], out['state']), ('first_lookup', 'queued'))
        self.m.worker()
        self.assertEqual(sorted(self.m.calls), ['fir_result', 'individual_result'])
        self.assertEqual(self.m.row('individual_result')['state'], 'verified')
        self.assertEqual(self.m.row('fir_result')['state'], 'verified')
        # Idempotent: a second click is refused, nothing more is sent.
        with self.assertRaises(ApiError) as ctx:
            bgv_repair.recheck_result(self.conn, self.m.uid, self.m.row('fir_result')['id'], REASON)
        self.assertEqual(ctx.exception.code, 'state_conflict')
        self.m.worker(); self.assertEqual(sorted(self.m.calls), ['fir_result', 'individual_result'])

    def test_stored_answer_is_reevaluated_without_any_provider_call(self):
        row = self.m.row('fir_result')
        sealed = self.m.protection.seal({'provider_response': {'http_status': 200, 'json': SHAPES['nested']['fir_result']}})
        self.conn.execute('UPDATE "BgvRequest" SET protected_result=? WHERE id=?', (sealed, row['id']))
        self.conn.execute('INSERT INTO "BgvAttempt" (id,request_id,protected_evidence,created_at) VALUES (?,?,?,?)', (uuid.uuid4().hex, row['id'], sealed, bgv_app.stamp()))
        self.conn.commit()
        with patch('signzy.client.Client.execute', side_effect=AssertionError('no provider call')):
            out = bgv_repair.recheck_result(self.conn, self.m.uid, row['id'], REASON)
        self.assertEqual((out['mode'], out['state']), ('reevaluate', 'verified'))
        self.assertEqual(self.m.calls, [])

    def test_unknown_without_proof_stays_manual(self):
        row = self.m.row('individual_result')
        snapshot = self.m.protection.open(row['protected_input']); snapshot['provider_operation'] = 'individual_result'
        self.conn.execute('UPDATE "BgvRequest" SET protected_input=? WHERE id=?', (self.m.protection.seal(snapshot), row['id'])); self.conn.commit()
        with self.assertRaises(ApiError) as ctx:
            bgv_repair.recheck_result(self.conn, self.m.uid, row['id'], REASON)
        self.assertEqual(ctx.exception.code, 'manual_check_required')
        self.assertEqual(self.m.row('individual_result')['state'], 'outcome_unknown')

    def test_employment_satisfied_unlocks_reconcile_to_verified(self):
        for op in ('individual_result', 'fir_result'):
            bgv_repair.recheck_result(self.conn, self.m.uid, self.m.row(op)['id'], REASON)
        self.m.worker()
        self.assertEqual(db.fetch_one(self.conn, 'User', id=self.m.uid)['bgv_status'], 'pending')   # employment still open
        out = bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'satisfied', 'Payslip seen on video call.', 'admin1')
        self.assertEqual((out['overall'], out['overall_label']), ('verified', 'Verified'))
        user = db.fetch_one(self.conn, 'User', id=self.m.uid)
        self.assertEqual((user['bgv_status'], user['journey_state']), ('verified', 'dating'))

    def test_waive_settles_employment_but_court_and_fir_cannot_be_waived(self):
        out = bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'waived', 'Self-employed; owner exception.', 'admin1')
        self.assertEqual(out['overall'], 'in_progress')                     # court + FIR still unknown
        self.assertIn('Court record check', out['overall_label'])
        for check in ('court', 'fir'):
            with self.assertRaises(ApiError):
                bgv_repair.review_check(self.conn, self.m.uid, check, 'waived', 'Not allowed for legal checks.', 'admin1')

    def test_not_satisfied_keeps_member_unverified(self):
        for op in ('individual_result', 'fir_result'):
            bgv_repair.recheck_result(self.conn, self.m.uid, self.m.row(op)['id'], REASON)
        self.m.worker()
        out = bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'not_satisfied', 'Employer could not be confirmed.', 'admin1')
        self.assertEqual(out['overall'], 'in_progress')
        self.assertEqual(db.fetch_one(self.conn, 'User', id=self.m.uid)['bgv_status'], 'pending')

    # ---- admin routes ----
    def test_admin_owner_flow_with_csrf_audit_and_reason_length(self):
        self.login()
        view = self.client.get('/api/verification/member/' + self.m.uid).get_json()
        self.assertTrue(view['can_act'])
        text = json.dumps(view)
        for secret in ('SYNTHETIC', 'synthetic_case', 'synthetic_fir', 'cases'):
            self.assertNotIn(secret, text)
        court = next(c for c in view['checks'] if c['check'] == 'court')
        body = {'user_id': self.m.uid, 'request_id': court['request_id'], 'reason': REASON}
        # CSRF: no token -> refused, nothing changed.
        self.assertEqual(self.client.post('/api/verification/recheck', json=body, headers={'Origin': 'http://localhost'}).status_code, 403)
        # quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): a reason is optional with no minimum; only more than 1,000 characters is refused.
        for reason in ('x' * 1001,):
            r = self.client.post('/api/verification/recheck', json={**body, 'reason': reason}, headers=self.headers())
            self.assertEqual(r.status_code, 400, reason)
        self.assertEqual(self.m.row('individual_result')['state'], 'outcome_unknown')
        r = self.client.post('/api/verification/recheck', json=body, headers=self.headers())
        self.assertEqual(r.status_code, 200, r.get_json()); self.assertEqual(r.get_json()['mode'], 'first_lookup')
        again = self.client.post('/api/verification/recheck', json=body, headers=self.headers())
        self.assertEqual(again.status_code, 409)
        fir = next(c for c in view['checks'] if c['check'] == 'fir')
        self.client.post('/api/verification/recheck', json={**body, 'request_id': fir['request_id']}, headers=self.headers())
        self.m.worker()
        r = self.client.post('/api/verification/review', json={'user_id': self.m.uid, 'check': 'employment', 'decision': 'satisfied', 'reason': 'Payslip seen on video call.'}, headers=self.headers())
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()['overall_label'], 'Verified')
        actions = [row['action'] for row in self.conn.execute('SELECT action FROM "AdminAudit" WHERE section=?', ('checks',)).fetchall()]
        for expected in ('bgv_member_view', 'bgv_result_recheck', 'bgv_result_recheck_refused', 'bgv_review_satisfied'):
            self.assertIn(expected, actions)
        # The reason itself is never in the audit log (it is sealed with the review).
        self.assertNotIn('Payslip', json.dumps([dict(r) for r in self.conn.execute('SELECT * FROM "AdminAudit"').fetchall()]))

    def test_support_may_view_but_never_act_and_marketing_cannot_view(self):
        self.login(role='support')
        view = self.client.get('/api/verification/member/' + self.m.uid)
        self.assertEqual(view.status_code, 200); self.assertFalse(view.get_json()['can_act'])
        court = next(c for c in view.get_json()['checks'] if c['check'] == 'court')
        r = self.client.post('/api/verification/recheck', json={'user_id': self.m.uid, 'request_id': court['request_id'], 'reason': REASON}, headers=self.headers())
        self.assertEqual(r.status_code, 403)
        r = self.client.post('/api/verification/review', json={'user_id': self.m.uid, 'check': 'employment', 'decision': 'waived', 'reason': REASON}, headers=self.headers())
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.m.row('individual_result')['state'], 'outcome_unknown')
        self.conn.execute('UPDATE "AdminIdentity" SET role=?', ('marketing',)); self.conn.commit()   # role is read per request
        self.assertEqual(self.client.get('/api/verification/member/' + self.m.uid).status_code, 403)

    def test_bad_input_and_missing_key_are_plain_errors(self):
        self.login()
        self.assertEqual(self.client.get('/api/verification/member/bad%20id!').status_code, 400)
        r = self.client.post('/api/verification/review', json={'user_id': self.m.uid, 'check': 'employment', 'decision': 'approve_all', 'reason': REASON}, headers=self.headers())
        self.assertEqual(r.status_code, 400)
        with patch.dict(os.environ, {'SIGNZY_RECEIPT_ENCRYPTION_KEY': ''}):
            os.environ.pop('SIGNZY_RECEIPT_ENCRYPTION_KEY')
            r = self.client.post('/api/verification/recheck', json={'user_id': self.m.uid, 'request_id': self.m.row('fir_result')['id'], 'reason': REASON}, headers=self.headers())
        self.assertEqual(r.status_code, 503)
        self.assertIn('SIGNZY_RECEIPT_ENCRYPTION_KEY', r.get_json()['error'])


class AttackerTests(Base):
    """bgv-results security pass: every new admin route refuses no sign-in, a wrong role, tampered ids,
    oversized and garbage input; nothing changes and no provider is called."""
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.m = Member(self.conn); self.m.as_on_production()
        self.other = Member(self.conn, uid='su_other'); self.other.as_on_production()

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def unchanged(self):
        for member in (self.m, self.other):
            self.assertEqual(member.row('individual_result')['state'], 'outcome_unknown')
            self.assertEqual(member.row('fir_result')['state'], 'outcome_unknown')
        self.assertFalse(self.conn.execute('SELECT 1 FROM "BgvReview"').fetchall())

    def test_no_sign_in(self):
        for path in ('/api/verification/board', '/api/verification/member/' + self.m.uid):
            self.assertEqual(self.client.get(path).status_code, 401)
        for path in ('/api/verification/recheck', '/api/verification/review'):
            self.assertIn(self.client.post(path, json={'user_id': self.m.uid}, headers={'Origin': 'http://localhost'}).status_code, (401, 403))
        self.unchanged()

    def test_foreign_origin_is_refused(self):
        self.login()
        r = self.client.post('/api/verification/recheck', json={'user_id': self.m.uid, 'request_id': self.m.row('fir_result')['id'], 'reason': REASON},
                             headers={'Origin': 'https://evil.example', 'X-CSRF-Token': self.csrf()})
        self.assertEqual(r.status_code, 403)
        self.unchanged()

    def test_tampered_ids(self):
        self.login()
        # Another member's request id under this member: not found, nothing changes.
        r = self.client.post('/api/verification/recheck', json={'user_id': self.m.uid, 'request_id': self.other.row('fir_result')['id'], 'reason': REASON}, headers=self.headers())
        self.assertEqual(r.status_code, 404)
        # A paid SEARCH id can never be "re-checked" (no paid search is ever re-sent).
        search = self.m.row('fir_search')['id']
        r = self.client.post('/api/verification/recheck', json={'user_id': self.m.uid, 'request_id': search, 'reason': REASON}, headers=self.headers())
        self.assertEqual(r.status_code, 404)
        for bad in ("' OR 1=1 --", '../../etc/passwd', 'x' * 129):
            r = self.client.post('/api/verification/recheck', json={'user_id': bad, 'request_id': 'r', 'reason': REASON}, headers=self.headers())
            self.assertEqual(r.status_code, 400, bad)
        self.assertEqual(self.client.get('/api/verification/member/' + 'x' * 200).status_code, 400)
        self.assertEqual(self.client.get('/api/verification/member/nobody_here').status_code, 404)
        self.unchanged()

    def test_garbage_and_oversized_input(self):
        self.login()
        for body in (None, [], 'text', {'user_id': self.m.uid}, {'user_id': self.m.uid, 'request_id': 1, 'reason': REASON},
                     {'user_id': self.m.uid, 'request_id': 'r', 'reason': REASON, 'extra': True},
                     {'user_id': self.m.uid, 'check': 'employment', 'decision': 'satisfied', 'reason': 'y' * 100000},
                     {'user_id': self.m.uid, 'check': 'court', 'decision': 'satisfied', 'reason': REASON},
                     {'user_id': self.m.uid, 'check': 'employment', 'decision': 'approve', 'reason': REASON}):
            for path in ('/api/verification/recheck', '/api/verification/review'):
                r = self.client.post(path, json=body, headers=self.headers())
                self.assertIn(r.status_code, (400, 404, 409, 413), (path, str(body)[:80], r.status_code))   # 413: the body limit refuses it first
        self.unchanged()

    def test_marketing_role_cannot_view_or_act(self):
        self.login(role='marketing')
        self.assertEqual(self.client.get('/api/verification/board').status_code, 403)
        r = self.client.post('/api/verification/review', json={'user_id': self.m.uid, 'check': 'employment', 'decision': 'waived', 'reason': REASON}, headers=self.headers())
        self.assertEqual(r.status_code, 403)
        self.unchanged()

    def test_review_actions_are_rate_limited(self):
        self.login()
        with patch('auth_sessions.throttle', return_value=False):
            r = self.client.post('/api/verification/recheck', json={'user_id': self.m.uid, 'request_id': self.m.row('fir_result')['id'], 'reason': REASON}, headers=self.headers())
        self.assertEqual((r.status_code, r.get_json()['code']), (429, 'rate_limited'))
        self.unchanged()
