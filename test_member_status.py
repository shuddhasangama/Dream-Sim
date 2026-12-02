"""quick-fixes bugs 5 + 6 (owner, 2 Dec): a VERIFIED member saw "Final approval: waiting for our team" and
"Background checks: Working…". bgv_repair.member_status() is now the one source of truth the app reads (and
it is built on the same member_checks() the admin uses). Mock Signzy only: Client.execute is replaced."""
import json
import os
from unittest.mock import patch

import bgv_repair
import db
from test_bgv_repair import ENV, REASON, Base, Member


class MemberStatusTests(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.m = Member(self.conn); self.m.as_on_production()

    def collect_results(self):
        for op in ('individual_result', 'fir_result'):
            bgv_repair.recheck_result(self.conn, self.m.uid, self.m.row(op)['id'], REASON)
        self.m.worker()

    def test_verified_member_with_leftover_rows_sees_every_check_done(self):
        self.collect_results()
        bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'satisfied', 'Payslip seen on video call.', 'admin1')
        # A leftover "needs review" row that did not block verification (DigiLocker details).
        self.m.employment('needs_review')
        self.conn.execute('INSERT INTO "BgvRequest" (id,user_id,operation,environment,state,protected_input,summary_json,created_at,updated_at,case_check_id) VALUES (?,?,?,?,?,?,?,?,?,?)',
                          ('dd1', self.m.uid, 'digilocker_details', 'preproduction', 'needs_review', 'x', '{}', '2026-12-02T06:00:00+00:00', '2026-12-02T06:00:00+00:00', self.m.check('identity_details')))
        self.conn.commit()
        user = db.fetch_one(self.conn, 'User', id=self.m.uid)
        self.assertEqual((user['bgv_status'], user['journey_state']), ('verified', 'dating'))
        self.assertTrue(json.loads(user['stats_json']).get('verified_at'))                # recorded at approval
        status = bgv_repair.member_status(self.conn, self.m.uid)
        self.assertTrue(status['verified']); self.assertTrue(status['verified_at'])
        self.assertTrue(status['checks_done']); self.assertFalse(status['checks_running'])
        self.assertEqual({c['check']: c['state'] for c in status['checks']}, {'court': 'done', 'fir': 'done', 'employment': 'done', 'documents': 'done'})
        # Admin agrees: a verified member is never listed under "Needs your action" because of a leftover row.
        board = bgv_repair.board(self.conn, can_act=True)
        self.assertNotIn(self.m.uid, [c['user_id'] for c in board['needs_action'] + board['in_progress']])
        self.assertEqual(bgv_repair.member_checks(self.conn, self.m.uid)['overall_label'], 'Verified')

    def test_court_and_fir_verified_employment_waived_is_done(self):
        self.collect_results()
        bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'waived', 'Self-employed; owner exception.', 'admin1')
        status = bgv_repair.member_status(self.conn, self.m.uid)
        employment = next(c for c in status['checks'] if c['check'] == 'employment')
        self.assertEqual((employment['state'], employment['reviewed']), ('done', True))
        self.assertTrue(status['checks_done'])
        self.assertFalse(status['checks_running'])

    def test_a_result_really_in_flight_is_working_and_a_finished_search_is_not(self):
        # Production state: searches finished ("result_available"), results not collected: NOT running.
        status = bgv_repair.member_status(self.conn, self.m.uid)
        self.assertFalse(status['verified']); self.assertFalse(status['checks_running'])
        self.assertEqual(next(c for c in status['checks'] if c['check'] == 'court')['state'], 'team')
        # The owner re-checks: the court result lookup is queued, i.e. really in flight -> Working.
        bgv_repair.recheck_result(self.conn, self.m.uid, self.m.row('individual_result')['id'], REASON)
        status = bgv_repair.member_status(self.conn, self.m.uid)
        self.assertEqual(next(c for c in status['checks'] if c['check'] == 'court')['state'], 'running')
        self.assertTrue(status['checks_running'])
        self.assertFalse(status['checks_done'])

    def test_member_status_exposes_states_only(self):
        text = json.dumps(bgv_repair.member_status(self.conn, self.m.uid))
        for forbidden in ('actions', 'next_step', 'request_id', 'recheck', 'SYNTHETIC', 'synthetic_case'):
            self.assertNotIn(forbidden, text)
