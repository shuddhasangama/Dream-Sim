"""bgv-results "Verification page" + "Resets merged" (owner, 2 Dec): Admin › Verification & errors shows
members (not provider operations) in plain words, buttons only where they apply, and a Reset only
where verification_reset allows it. Mock Signzy only: nothing here calls a provider."""
import json
import os
import re
import time
import uuid
from unittest.mock import patch

import bgv_app
import bgv_repair
import db
from test_bgv_repair import ENV, REASON, Base, Member

RAW = re.compile(r'individual_|fir_result|fir_search|current_employer|digilocker_details|outcome_unknown|needs_review|not_confirmed')


class BoardTests(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.m = Member(self.conn); self.m.as_on_production()           # results not collected + employment no record
        now = bgv_app.stamp()
        # Member's turn: paid nothing, no DigiLocker yet but submitted sign-up.
        db.insert_row(self.conn, 'User', {'id': 'su_turn', 'journey_state': 'onboarding', 'bgv_status': 'pending', 'stats_json': json.dumps({'signup_submitted': True, 'city': 'Bangalore'})})
        # Working: DigiLocker retrieving right now.
        db.insert_row(self.conn, 'User', {'id': 'su_work', 'journey_state': 'onboarding', 'bgv_status': 'pending', 'stats_json': json.dumps({'signup_submitted': True})})
        self.conn.execute('INSERT INTO "DigiLockerSession" (id,user_id,environment,state,consent_version,created_at,updated_at,expires_at,attempts) VALUES (?,?,?,?,?,?,?,?,?)',
                          (str(uuid.uuid4()), 'su_work', 'preproduction', 'retrieving', 'v3', now, now, now, 1))
        # Stalled DigiLocker (resettable under verification_reset rules).
        db.insert_row(self.conn, 'User', {'id': 'su_stall', 'journey_state': 'onboarding', 'bgv_status': 'pending', 'stats_json': json.dumps({'signup_submitted': True})})
        old = '2026-12-01T00:00:00+00:00'
        self.conn.execute('INSERT INTO "DigiLockerSession" (id,user_id,environment,state,consent_version,created_at,updated_at,expires_at,attempts) VALUES (?,?,?,?,?,?,?,?,?)',
                          (str(uuid.uuid4()), 'su_stall', 'preproduction', 'retrieving', 'v3', old, old, old, 1))
        self.conn.commit()

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def board(self):
        r = self.client.get('/api/verification/board')
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def card(self, data, uid):
        return next((c for group in ('needs_action', 'in_progress') for c in data[group] if c['user_id'] == uid), None)

    def test_a_member_behind_an_active_credits_pause_is_waiting_for_signzy_not_stuck(self):
        """4 Dec: su_stall's DigiLocker is resettable today; with Signzy out of credits (an active pause) the
        same member is "Waiting for Signzy credits": no Reset, not the team's turn, the exact code kept."""
        self.login()
        self.assertEqual([r['step'] for r in self.card(self.board(), 'su_stall')['resets']], ['digilocker'])
        self.conn.execute('INSERT INTO "SignzyGuard" (id,environment,operation,error_code,paused_until,active,updated_at) VALUES (?,?,?,?,?,?,?)',
                          ('preproduction:synthetic:*', 'preproduction', '*', 'credits_exhausted', 0, 1, int(time.time())))
        self.conn.commit()
        data = self.board()
        self.assertNotIn('su_stall', {c['user_id'] for c in data['needs_action']})
        card = self.card(data, 'su_stall')
        self.assertEqual((card['turn'], card['signzy_wait'], card['pause_code'], card['resets']),
                         ('signzy', 'Waiting for Signzy credits', 'credits_exhausted', []))
        self.assertFalse([b for c in data['needs_action'] for b in c['blockers'] if 'stuck: can be reset' in b])
        self.assertEqual(data['counts']['waiting_for_signzy'], 1)
        self.assertEqual(self.card(data, 'su_work')['turn'], 'working')      # not stuck: unchanged by the pause

    def test_members_in_each_situation_and_buttons_only_where_they_apply(self):
        self.login()
        data = self.board()
        needs = {c['user_id'] for c in data['needs_action']}
        self.assertEqual(needs, {self.m.uid, 'su_stall'})
        card = self.card(data, self.m.uid)
        rows = {r['check']: r for r in card['checks']}
        self.assertEqual((rows['court']['words'], rows['court']['actions']), ('Result not collected', ['recheck']))
        self.assertEqual((rows['fir']['words'], rows['fir']['actions']), ('Result not collected', ['recheck']))
        self.assertEqual((rows['employment']['words'], rows['employment']['actions']), ('No employment record found', ['satisfied', 'not_satisfied', 'waived']))
        self.assertEqual(card['stage'], 'Background checks')
        self.assertIn('Court result not collected', card['blockers'])
        self.assertEqual(card['resets'], [])                               # never a Reset on a background-check result
        self.assertIn('paid search', rows['court']['no_reset'])
        self.assertRegex(card['waiting'], r'^(\d+ min|\d+ h|\d+ days? ?(\d+ h)?)$')
        self.assertNotIn('0 days', card['waiting'])
        stall = self.card(data, 'su_stall')
        self.assertEqual([r['step'] for r in stall['resets']], ['digilocker'])
        self.assertEqual(self.card(data, 'su_work')['turn'], 'working')
        self.assertEqual(self.card(data, 'su_turn')['turn'], 'member')
        self.assertEqual(data['counts']['waiting_for_team'], 2)
        self.assertEqual(data['counts']['working'], 1)
        self.assertEqual(data['counts']['members_turn'], 1)
        visible = json.dumps([{k: v for k, v in c.items() if k not in ('user_id', 'checks')} for c in data['needs_action'] + data['in_progress']])
        visible += json.dumps([{k: r[k] for k in ('label', 'words', 'next_step', 'no_reset')} for c in data['needs_action'] for r in c['checks']])
        self.assertIsNone(RAW.search(visible), RAW.search(visible))

    def test_action_from_the_board_then_verified_today(self):
        self.login()
        for op in ('individual_result', 'fir_result'):
            r = self.client.post('/api/verification/recheck', json={'user_id': self.m.uid, 'request_id': self.m.row(op)['id'], 'reason': REASON}, headers=self.headers())
            self.assertEqual(r.status_code, 200)
        self.m.worker()
        self.client.post('/api/verification/review', json={'user_id': self.m.uid, 'check': 'employment', 'decision': 'satisfied', 'reason': 'Payslip seen on video call.'}, headers=self.headers())
        data = self.board()
        self.assertIsNone(self.card(data, self.m.uid))
        self.assertEqual(data['counts']['verified_today'], 1)
        self.assertEqual(sorted(self.m.calls), ['fir_result', 'individual_result'])

    def test_non_owner_sees_the_cards_without_buttons_or_resets(self):
        self.login(role='support')
        data = self.board()
        self.assertFalse(data['can_act'])
        for card in data['needs_action']:
            self.assertEqual(card['resets'], [])
            self.assertTrue(all(r['actions'] == [] for r in card['checks']))
        self.conn.execute('UPDATE "AdminIdentity" SET role=?', ('marketing',)); self.conn.commit()
        self.assertEqual(self.client.get('/api/verification/board').status_code, 403)

    def test_reset_from_the_card_keeps_every_existing_rule(self):
        self.login()
        body = {'user_id': 'su_stall', 'step': 'digilocker', 'reason': 'Signzy confirmed nothing ran.', 'provider_checked': True}
        self.assertEqual(self.client.post('/api/verification/reset', json={**body, 'provider_checked': False}, headers=self.headers()).status_code, 400)
        with patch('signzy.client.Client.execute', side_effect=AssertionError('no provider call')):
            r = self.client.post('/api/verification/reset', json=body, headers=self.headers())
        self.assertEqual(r.status_code, 200, r.get_json())
        after = self.card(self.board(), 'su_stall')
        self.assertTrue(after is None or after['resets'] == [])           # reset once: no second Reset offered
        # A background-check result can never be reset through this route.
        r = self.client.post('/api/verification/reset', json={**body, 'user_id': self.m.uid, 'step': 'individual_result'}, headers=self.headers())
        self.assertEqual(r.status_code, 400)
        self.assertTrue(self.client.get('/api/reports/resets').get_json()['history'])
        actions = [row['action'] for row in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()]
        self.assertIn('verification_reset_digilocker', actions)

    def test_waited_words(self):
        self.assertEqual(bgv_repair.waited(30), '1 min')
        self.assertEqual(bgv_repair.waited(2 * 3600 + 60), '2 h')
        self.assertEqual(bgv_repair.waited(86400 + 4 * 3600), '1 day 4 h')
        self.assertEqual(bgv_repair.waited(3 * 86400), '3 days')
        self.assertIsNone(bgv_repair.waited(None))
        self.assertTrue(time.time())
