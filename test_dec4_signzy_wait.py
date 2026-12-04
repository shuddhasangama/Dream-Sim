"""4 Dec bug batch, items 2-4: a member held only by an active Signzy pause is "Waiting for Signzy"
("Waiting for Signzy credits" for a credits pause), never "stuck: can be reset"; the Provider status
card shows a pause on ANY Signzy operation with its exact code. Signzy is never called: the provider
answers are mocked (urllib) and the guard's probe is replaced."""
from unittest.mock import patch

import provider_status
import signzy_guard
import verification_reset
import verification_stuck
from admin_dashboard import features
import test_digilocker_stuck as tds   # the module, not the class: pytest would collect its tests twice

_Base = type('_Base', (tds.DigiLockerStuckTests,), {k: None for k in dir(tds.DigiLockerStuckTests) if k.startswith('test_')})


class SignzyWaitTests(_Base):
    def digilocker_items(self):
        return [c for c in verification_reset.candidates(self.conn) if c['step'] == 'digilocker' and c['user_id'] == 'u1']

    # ── 2 + 4: not stuck while a pause explains it ──
    def test_a_member_behind_an_active_credits_pause_is_waiting_not_stuck(self):
        self.admin_tables()
        self.refused_link('credits_exhausted')                        # Signzy: no credits -> global pause, session unavailable
        self.assertIsNotNone(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_create_url'))
        [item] = self.digilocker_items()
        self.assertFalse(item['resettable'])
        self.assertTrue(item['waiting_for_signzy'])
        self.assertEqual(item['waiting'], 'Waiting for Signzy credits')
        self.assertEqual(item['pause_code'], 'credits_exhausted')    # the exact code stays available
        self.assertIn('pause still active', item['next_action'])

        # The admin board with this member: test_bgv_board (it needs the full schema).
        # "Where members are" (verification_stuck.place, pure): the same pause, the same plain line.
        session = verification_reset._latest_digilocker(self.conn, 'u1')
        def held(step, state):
            return verification_reset.paused_step(self.conn, step, state, session['environment'])
        spot = verification_stuck.place({'stats_json': '{}'}, session, None, [], 0, held)
        self.assertEqual(spot['blocker'], 'waiting for signzy credits (credits_exhausted)')
        unknown = {**session, 'state': 'outcome_unknown'}
        self.assertEqual(verification_stuck.place({'stats_json': '{}'}, unknown, None, [], 0, held)['blocker'],
                         'outcome unknown: reconcile with Signzy before any retry')     # genuinely stuck: unchanged

    def test_once_the_pause_ends_the_step_is_resettable_again(self):
        self.admin_tables()
        self.refused_link('credits_exhausted')
        self.resolve_pause()
        [item] = self.digilocker_items()
        self.assertTrue(item['resettable'])
        self.assertNotIn('waiting_for_signzy', item)

    def test_another_pause_is_named_plainly_too(self):
        self.admin_tables()
        self.refused_link('authentication_failed')
        [item] = self.digilocker_items()
        self.assertEqual((item['resettable'], item['waiting'], item['pause_code']), (False, 'Waiting for Signzy', 'authentication_failed'))

    def test_genuinely_stuck_steps_are_unchanged_by_a_pause(self):
        """Outcome unknown (Signzy may have run it) and a stall with no pause are still stuck: can be reset."""
        self.admin_tables()
        self.refused_link('credits_exhausted')                         # an active pause...
        self.conn.execute('UPDATE "DigiLockerSession" SET state=? WHERE user_id=?', ('outcome_unknown', 'u1')); self.conn.commit()
        [item] = self.digilocker_items()
        self.assertTrue(item['resettable'])                            # ...does not explain an unknown outcome
        self.assertNotIn('waiting_for_signzy', item)
        self.resolve_pause()
        self.conn.execute('UPDATE "DigiLockerSession" SET state=?, updated_at=? WHERE user_id=?', ('creating', '2020-01-01T00:00:00+00:00', 'u1')); self.conn.commit()
        [item] = self.digilocker_items()
        self.assertTrue(item['resettable'])                            # stalled, no pause: stuck as before

    def test_funnel_stuck_cohort_leaves_out_members_the_pause_holds(self):
        sql, _ = features.stuck_condition(self.conn, 'digilocker')
        self.assertNotIn('outcome_unknown', sql)                       # no pause: the cohort is unchanged
        self.refused_link('credits_exhausted')
        sql, _ = features.stuck_condition(self.conn, 'digilocker')
        self.assertIn('''d.state='outcome_unknown''', sql)            # paused: only an unknown outcome stays stuck
        self.assertNotIn('outcome_unknown', features.stuck_condition(self.conn, 'paid')[0])

    # ── 3 + 4: Provider status ──
    def signzy_card(self, probe='ok'):
        with patch.object(signzy_guard, 'PROBE', return_value=probe):
            r = provider_status.signzy(self.conn)
        return {i['label']: i for i in r['items']}

    def test_a_pause_on_a_non_digilocker_operation_shows_on_provider_status(self):
        self.assertEqual(self.signzy_card()['Pause']['detail'], 'No active pause.')
        signzy_guard.record(self.conn, self.cfg(), 'liveness_secure_create', {'error_code': 'access_denied'})   # face check only
        self.assertIsNone(signzy_guard.blocked(self.conn, self.cfg(), 'digilocker_create_url'))                 # the old check saw nothing
        pause = self.signzy_card()['Pause']
        self.assertFalse(pause['ok'])
        self.assertEqual(pause['detail'], 'Paused: liveness_secure_create (access_denied)')

    def test_credits_pause_says_waiting_for_signzy_credits_once(self):
        self.refused_link('credits_exhausted')
        card = self.signzy_card(probe='ok')
        self.assertEqual(card['Pause']['detail'], 'Waiting for Signzy credits. Paused: all checks (credits_exhausted)')
        card = self.signzy_card(probe='credits')                         # the key line already says it: not twice
        self.assertTrue(card['API key accepted']['detail'].startswith('Waiting for Signzy credits'))
        self.assertEqual(card['Pause']['detail'], 'Paused: all checks (credits_exhausted)')
        text = ' '.join(i['detail'] for i in card.values())
        self.assertEqual(text.count('Waiting for Signzy credits'), 1)
