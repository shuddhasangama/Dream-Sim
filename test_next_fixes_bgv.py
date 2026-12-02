"""next-fixes items 1 + 3 (owner, 2 Dec evening phone test). Mock Signzy only: Client.execute is replaced.

Item 1: court and FIR stayed "processing" until the member tapped "Retrieve â€¦ result". Root cause: a result lookup
Signzy answered "still processing" (state pending) was re-asked only by that tap (check_again) or when
DHASHU_BGV_AUTO_RESULT_RECHECKS was set, which defaulted to 0. Now the worker re-asks by itself with growing gaps for
30 minutes, then the owner sees "Court result not ready after 30 min" under Needs your action. The paid search is
never repeated, and a clean result verifies the member through reconcile() with no member or admin tap.

Item 3: DigiLocker details match never auto-passed: the details row always ended needs_review. A clean listing (name
and DOB present and equal to the Aadhaar identity of the same session) is now 'verified'; Auto-pass decides the rest.
"""
import json
import os
import uuid
from unittest.mock import patch

import bgv_app
import bgv_bundle
import bgv_repair
import db
import verification_rules as vr
from test_bgv_repair import ENV, REASON, Base, Member
from test_bgv_results_fix import SHAPES

PENDING = {'individual_result': {'status': 0, 'message': 'Processing'},
           'fir_result': {'status': 0, 'message': 'Processing pending'}}


def listing(name='SYNTHETIC PERSON', dob='01-01-1990'):
    """A DigiLocker getDetails answer with Aadhaar only (no PAN), like the 2 Dec member."""
    user = {'name': name, 'mobile': '9876543210'}
    if dob is not None:
        user['dob'] = dob
    return {'result': {'userDetails': user, 'files': [{'doctype': 'ADHAR', 'issuerid': 'in.gov.uidai', 'id': 'in.gov.uidai-ADHAR-x'}]}}


class Scripted(Member):
    """A fresh member (searches not run yet) whose provider answers follow a script per operation."""

    def __init__(self, conn, script=None, details=None, uid='su_907ff5744d19'):
        super().__init__(conn, uid)
        self.script = {op: list(answers) for op, answers in (script or {}).items()}
        self.details = details
        stats = json.loads(db.fetch_one(conn, 'User', id=self.uid)['stats_json'])
        stats['employment_category'] = 'Self-employed'           # employment optional: court + FIR decide
        conn.execute('UPDATE "User" SET stats_json=? WHERE id=?', (json.dumps(stats), self.uid)); conn.commit()

    def execute(self, operation, values, **kwargs):
        from signzy.client import OPERATIONS
        self.calls.append(operation)
        queue = self.script.get(operation)
        body = queue.pop(0) if queue else (self.details if operation == 'digilocker_details' else SHAPES['flat'][operation])
        kwargs['evidence_sink']({'receipt_id': uuid.uuid4().hex, 'operation': operation, 'provider_response': {'http_status': 200, 'json': body}})
        return {'http_status': 200, **OPERATIONS[operation].summarize(200, body)}

    def later(self, seconds):
        """Move every request of this member `seconds` into the past (the worker's clock moves on)."""
        from datetime import datetime, timedelta
        for row in db.fetch_all(self.conn, 'BgvRequest', user_id=self.uid):
            shift = lambda v: (datetime.fromisoformat(v) - timedelta(seconds=seconds)).isoformat()
            self.conn.execute('UPDATE "BgvRequest" SET created_at=?,updated_at=? WHERE id=?', (shift(row['created_at']), shift(row['updated_at']), row['id']))
        self.conn.commit()

    def run(self, rounds=6, step=600):
        """Worker rounds; between rounds the clock moves on by `step` seconds."""
        with patch('bgv_app.Client.execute', side_effect=self.execute), patch('push_service.notify'):
            for _ in range(rounds):
                bgv_bundle.schedule(self.conn)
                while bgv_app.work_one(self.conn):
                    pass
                self.later(step)

    def status(self):
        return db.fetch_one(self.conn, 'User', id=self.uid)['bgv_status']


class AutomaticResultTests(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        os.environ.pop('DHASHU_BGV_AUTO_RESULT_RECHECKS', None)
        vr._cache.clear(); self.addCleanup(vr._cache.clear)

    def test_pending_pending_then_clean_verifies_with_zero_taps(self):
        for op in ('individual_result', 'fir_result'):
            with self.subTest(op=op):
                other = 'fir_result' if op == 'individual_result' else 'individual_result'
                m = Scripted(self.conn, {op: [PENDING[op], PENDING[op]]}, uid='su_' + op)
                m.run(rounds=2, step=45)                           # search accepted -> result pending -> pending
                self.assertEqual(m.row(op)['state'], 'pending')
                self.assertEqual(m.status(), 'pending')
                m.run(rounds=4, step=300)                          # the worker asks again by itself: 0 cases
                self.assertEqual(m.row(op)['state'], 'verified')
                self.assertEqual(m.row(other)['state'], 'verified')
                self.assertEqual(m.status(), 'verified')           # no member tap, no admin tap
                self.assertEqual(m.calls.count(op), 3)             # pending, pending, clean
                self.assertEqual(m.calls.count('individual_search'), 1)   # the paid searches never repeat
                self.assertEqual(m.calls.count('fir_search'), 1)
                self.assertFalse(db.fetch_all(self.conn, 'BgvReview'))   # no person decided anything

    def test_growing_gaps_never_hammer_the_partner(self):
        m = Scripted(self.conn, {'individual_result': [PENDING['individual_result']] * 50})
        m.run(rounds=2, step=0)                                    # searches, then the first result lookup
        first = m.calls.count('individual_result')
        self.assertEqual(first, 1)
        with patch('bgv_app.Client.execute', side_effect=m.execute):
            for _ in range(5):                                     # many quick worker passes, no time passing
                bgv_bundle.schedule(self.conn); bgv_app.work_one(self.conn)
        self.assertEqual(m.calls.count('individual_result'), first)
        self.assertEqual([bgv_app.poll_gap(n) for n in range(7)], [30, 60, 120, 240, 480, 480, 480])

    def test_result_never_arrives_goes_to_needs_your_action_after_30_minutes(self):
        for op, key, words in (('individual_result', 'court', 'Court result not ready after 30 min'),
                               ('fir_result', 'fir', 'FIR result not ready after 30 min')):
            with self.subTest(op=op):
                m = Scripted(self.conn, {op: [PENDING[op]] * 50}, uid='su_' + op)
                m.run(rounds=8, step=300)                          # 40 minutes of automatic polling
                asked = m.calls.count(op)
                self.assertTrue(bgv_app.result_overdue(m.row(op)))
                m.run(rounds=3, step=300)                          # after the window: no more automatic calls
                self.assertEqual(m.calls.count(op), asked)
                self.assertLessEqual(asked, 1 + bgv_bundle.AUTO_RESULT_RECHECKS)
                self.assertEqual(m.status(), 'pending')
                card = next(c for c in bgv_repair.board(self.conn, can_act=True)['needs_action'] if c['user_id'] == m.uid)
                self.assertIn(words, card['blockers'])
                row = next(r for r in card['checks'] if r['check'] == key)
                self.assertEqual((row['words'], row['actions']), ('Result not ready after 30 min', ['recheck']))
                member = next(c for c in bgv_repair.member_status(self.conn, m.uid)['checks'] if c['check'] == key)
                self.assertEqual(member['state'], 'team')          # the member: calm "waiting for our team"
                # The owner's Re-check asks for the SAME result once more: no new search.
                out = bgv_repair.recheck_result(self.conn, m.uid, m.row(op)['id'], REASON)
                self.assertEqual((out['mode'], out['state']), ('poll_again', 'queued'))
                m.script[op] = []                                  # Signzy has it now: 0 cases
                with patch('bgv_app.Client.execute', side_effect=m.execute), patch('push_service.notify'):
                    bgv_app.work_one(self.conn)
                self.assertEqual(m.row(op)['state'], 'verified')
                self.assertEqual(m.status(), 'verified')
                self.assertEqual(m.calls.count('individual_search') + m.calls.count('fir_search'), 2)

    def test_owner_can_switch_automatic_polling_off(self):
        with patch.dict(os.environ, {'DHASHU_BGV_AUTO_RESULT_RECHECKS': '0'}):
            self.assertEqual(bgv_bundle.automatic_rechecks(), 0)
            m = Scripted(self.conn, {'fir_result': [PENDING['fir_result']] * 5})
            m.run(rounds=4, step=300)
            self.assertEqual(m.calls.count('fir_result'), 1)
        self.assertEqual(bgv_bundle.automatic_rechecks(), bgv_bundle.AUTO_RESULT_RECHECKS)


class DetailsMatchTests(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        vr._cache.clear(); self.addCleanup(vr._cache.clear)

    def member(self, details, uid='su_907ff5744d19'):
        m = Scripted(self.conn, details=details, uid=uid)
        row = db.fetch_one(self.conn, 'DigiLockerSession', id=m.sid)
        value = m.protection.open(row['protected_result']); value['_bundle']['pan_scope'] = True
        self.conn.execute('UPDATE "DigiLockerSession" SET protected_result=? WHERE id=?', (m.protection.seal(value), m.sid)); self.conn.commit()
        return m

    def required(self, review='auto'):
        vr.save(self.conn, vr.validate({'documents': {'requirement': 'required', 'review': review}}), 'admin1', 'test')

    def test_required_auto_pass_clean_listing_passes(self):
        self.required()
        m = self.member(listing())
        m.run(rounds=3)
        self.assertEqual(m.row('digilocker_details')['state'], 'verified')
        self.assertEqual(m.status(), 'verified')
        self.assertIn('digilocker_details', m.calls)

    def test_other_date_formats_still_match(self):
        self.required()
        for i, dob in enumerate(('01/01/1990', '01011990', '1990-01-01')):
            with self.subTest(dob=dob):
                m = self.member(listing(dob=dob), uid=f'su_dob{i}'); m.run(rounds=3)
                self.assertEqual(m.row('digilocker_details')['state'], 'verified')

    def test_required_auto_pass_mismatch_goes_to_review(self):
        self.required()
        for i, details in enumerate((listing(dob='02-01-1990'), listing(name='ANOTHER PERSON'), listing(dob=None), listing(name=''))):
            with self.subTest(details=details['result']['userDetails']):
                m = self.member(details, uid=f'su_mismatch{i}'); m.run(rounds=3)
                self.assertEqual(m.row('digilocker_details')['state'], 'needs_review')
                self.assertEqual(m.status(), 'pending')
                card = next(c for c in bgv_repair.board(self.conn, can_act=True)['needs_action'] if c['user_id'] == m.uid)
                self.assertIn('DigiLocker details need review', card['blockers'])

    def test_required_always_review_still_waits_for_a_person(self):
        self.required(review='manual')
        m = self.member(listing()); m.run(rounds=3)
        self.assertEqual(m.row('digilocker_details')['state'], 'verified')
        self.assertEqual(m.status(), 'pending')                    # "Always review" is the owner's choice

    def test_optional_needs_review_member_still_verified_and_information_only(self):
        m = self.member(listing(dob='02-01-1990'))                  # default rules: DigiLocker details optional
        m.run(rounds=3)
        self.assertEqual(m.row('digilocker_details')['state'], 'needs_review')
        self.assertEqual(m.status(), 'verified')
        docs = next(c for c in bgv_repair.member_status(self.conn, m.uid)['checks'] if c['check'] == 'documents')
        self.assertTrue(docs['optional'])
        self.assertNotIn(m.uid, [c['user_id'] for c in bgv_repair.board(self.conn, can_act=True)['needs_action']])

    def test_optional_needs_review_before_verified_is_information_not_blocked_by(self):
        m = self.member(listing(dob='02-01-1990'))
        m.script = {'fir_result': [PENDING['fir_result']] * 50}       # FIR still running: not verified yet
        m.run(rounds=2, step=30)
        card = next(c for c in bgv_repair.board(self.conn, can_act=True)['needs_action'] if c['user_id'] == m.uid)
        self.assertEqual(card['blockers'], [])
        self.assertIn('Extra check: DigiLocker details need review (not blocking)', card['info'])

    def test_listing_is_compared_with_the_same_session_only(self):
        snapshot = {'bundle_session_id': 'not-a-session'}
        self.assertEqual(bgv_app.details_state(self.conn, snapshot, listing(), bgv_app.Protection()), 'needs_review')
        self.assertEqual(bgv_app.details_state(self.conn, {}, {'result': {}}, bgv_app.Protection()), 'needs_review')
