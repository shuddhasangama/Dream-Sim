"""Weekly allocation priority, eligibility, catch-up, timing and atomicity."""
import itertools
import json
import os
from unittest import TestCase, mock

import db
import weekly_allocation as policy
import weekly_schedule
import week_service
from clock import SimulationClock
from test_segment_efg_routes import RouteTestCase


class Priorities(TestCase):
    def test_competing_pairs_use_global_coverage_before_score(self):
        # The single best pair strands both people with only one choice.
        edges = {('a','x'):100, ('b','x'):1, ('a','y'):1}
        self.assertEqual(set(policy.best_pairs(edges,set(),{},1)), {('a','y'),('b','x')})
        # A first opportunity outranks an extra one even if the latter scores better.
        edges = {('a','x'):100, ('b','x'):1}
        self.assertEqual(policy.best_pairs(edges,{'a'}, {},1), [('b','x')])

    def test_compatibility_then_fewer_introductions_then_weekly_tie(self):
        edges = {('a','x'):60, ('b','x'):59}
        self.assertEqual(policy.best_pairs(edges,set(),{'a':24},1), [('a','x')])
        edges['b','x'] = 60
        self.assertEqual(policy.best_pairs(edges,set(),{'a':1},1), [('b','x')])
        winners = set()
        for week in range(1,10):
            result = policy.best_pairs(edges,set(),{},week)
            self.assertEqual(result, policy.best_pairs(dict(reversed(list(edges.items()))),set(),{},week))
            winners.update(result)
        self.assertEqual(len(winners),2)

    def test_scores_use_pillars_activities_and_explicit_stats(self):
        member = {'stats':{'languages':['Hindi','English'], 'cuisine':['Any'], 'religion':'Hindu'},
                  'visions':[{'key':'Cohabitate'}, {'key':'Intimacy','stance':['Emotional']}]}
        def profile(activities, any_for=()):
            return policy.signals(member, {'activities':activities, 'partner_any':any_for})
        a = profile({'Yoga':'good', 'Reading':'no', 'Travel':'good', 'Cooking':'maybe'})
        b = profile({'Yoga':'improve', 'Reading':'good', 'Travel':'good', 'Cooking':'good'}, ['Travel'])
        self.assertEqual(policy.compatibility(a,b), 20 + 15 + 4)
        self.assertEqual(policy.compatibility(b,a), policy.compatibility(a,b))
        self.assertEqual(policy.compatibility(a,policy.signals({'stats':{},'visions':[]},{})),0)

    def test_all_small_graphs_agree_with_exhaustive_search(self):
        keys = list(itertools.product('abc','xy'))
        for mask in range(1 << len(keys)):
            scores = {pair:idx % 3 for idx,pair in enumerate(keys) if mask & (1<<idx)}
            prior = {'a','x'}
            history = {'b':4,'y':3}
            def rank(pairs):
                ids = [uid for pair in pairs for uid in pair]
                return (len(set(ids)-prior), len(pairs), sum(scores[p] for p in pairs),
                        -sum(history.get(uid,0) for uid in ids))
            possibilities = [pairs for n in range(3) for pairs in itertools.combinations(scores,n)
                             if len({uid for pair in pairs for uid in pair}) == 2*n]
            self.assertEqual(rank(policy.best_pairs(scores, prior, history, 1)),
                             max(map(rank,possibilities)))


class WeeklyPool(RouteTestCase):
    def setUp(self):
        super().setUp()
        self.now = SimulationClock.at(10,'Mon',12)
        for uid,gender in [('a','female'),('b','female'),('x','male'),('y','male')]:
            self.make_user(uid)
            self.edit(uid, gender=gender)
            db.insert_row(self.conn,'Account',dict(id=uid,user_id=uid,created_at='test',
                          verified_phone=1,auth_enabled=1))

    def edit(self, uid, **changes):
        row = db.fetch_one(self.conn,'User',id=uid)
        row['stats_json'] = json.dumps({**json.loads(row['stats_json']), **changes})
        db.insert_row(self.conn,'User',row)

    def cards(self):
        return {(r['user_id'],r['candidate_id'],r['slot']) for r in db.fetch_all(self.conn,'Match',week=10)}

    def test_first_caller_never_controls_pool_or_can_strand_restricted_member(self):
        db.insert_row(self.conn,'DiscoveryBlock',dict(id='block',user_id='y',candidate_id='b'))
        expected = {('a','y',1),('y','a',1),('b','x',1),('x','b',1),('a','x',2),('x','a',2)}
        for first in 'abxy':
            for table in ('Match','MatchBatch','WeeklyIntroduction'):
                self.conn.execute(f'DELETE FROM "{table}"')
            self.conn.commit()
            week_service.prepare(self.conn,first,self.now)
            self.assertEqual(self.cards(), expected)
            self.assertEqual(len(db.fetch_all(self.conn,'WeeklyIntroduction')),3)
            week_service.prepare(self.conn,'x',self.now)
            self.assertEqual(self.cards(), expected)

    def test_history_is_counted_once_and_unopened_cards_survive(self):
        week_service.scheduled_round(self.conn,self.now)
        self.assertEqual(len(self.cards()),8)
        self.make_lockin('a','x')
        self.conn.execute("UPDATE LockIn SET week=10,status='released'")
        self.conn.commit()
        excluded, history = week_service._history(self.conn,18)
        self.assertEqual(history,{'a':2,'b':2,'x':2,'y':2})
        self.assertEqual(excluded['a'],{'x','y'})
        self.assertFalse(week_service._history(self.conn,19)[1])
        self.assertEqual(week_service.prepare(self.conn,'a',SimulationClock.at(18,'Mon',12)),[])

    def test_scheduler_respects_clock_and_only_notifies_open_cards(self):
        with mock.patch('push_service.notify') as notify:
            week_service.scheduled_round(self.conn,self.now.advance_hours(-1))
            self.assertFalse(self.cards())
            for _ in range(2):
                week_service.scheduled_round(self.conn,self.now)
            self.assertEqual(len(self.cards()),8)
            self.assertEqual(notify.call_count,4)
            self.assertTrue(all(c.args[-1].endswith(':1') for c in notify.call_args_list))
            week_service.scheduled_round(self.conn,self.now.advance_hours(24))
            week_service.scheduled_round(self.conn,self.now.advance_hours(25))
            self.assertEqual(notify.call_count,8)
            self.assertEqual(len(db.fetch_all(self.conn,'WeeklyIntroduction')),4)

    def test_real_web_tick_uses_manual_dating_clock_without_opening_week(self):
        with mock.patch.dict(os.environ,DHASHU_MANUAL_CLOCK_START='2026-03-09T12:00',
                            DHASHU_SIMULATED_CLOCK='false',DHASHU_DAILY_DISCOVERY='0'):
            weekly_schedule.tick()
            self.assertEqual(len(self.cards()),8)

    def test_no_partial_round_and_no_duplicate_on_retry(self):
        with mock.patch('week_service.remember',side_effect=[None, RuntimeError('injected')]):
            with self.assertRaises(RuntimeError):
                week_service.scheduled_round(self.conn,self.now)
        self.assertFalse(self.cards())
        self.assertFalse(db.fetch_all(self.conn,'MatchBatch'))
        self.assertFalse(db.fetch_one(self.conn,'AppSetting',key='weekly.allocation.last'))
        week_service.scheduled_round(self.conn,self.now)
        self.assertEqual(len(self.cards()),8)

    def test_late_arrivals_only_fill_free_slots(self):
        self.conn.execute("UPDATE Account SET auth_enabled=0 WHERE user_id='b'")
        self.conn.commit()
        week_service.scheduled_round(self.conn,self.now)
        before = self.cards()
        self.assertEqual(len(before),4)
        self.conn.execute("UPDATE Account SET auth_enabled=1 WHERE user_id='b'")
        self.conn.commit()
        week_service.scheduled_round(self.conn,self.now.advance_hours(25))
        self.assertTrue(before < self.cards())
        self.assertTrue(all(slot>1 for a,b,slot in self.cards()-before))

    def test_preference_and_chemistry_scoring_cannot_override_hard_filters(self):
        self.edit('a',languages=['English'])
        self.edit('x',languages=['English'],neighbourhoods=['whitefield'])
        for uid in ('a','x'):
            self.conn.execute("UPDATE User SET skills_json=? WHERE id=?",
                              (json.dumps({'activities':{'Yoga':'good'}}),uid))
        self.conn.commit()
        week_service.scheduled_round(self.conn,self.now)
        self.assertFalse(any('x' in pair for pair in self.cards()))
        self.assertTrue(any('y' in pair for pair in self.cards()))

    def test_real_profiles_rank_shared_chemistry_ahead_of_exposure(self):
        self.edit('x',city='Bangalore')
        for uid in ('a','x'):
            self.conn.execute('UPDATE User SET skills_json=?,preferences_json=? WHERE id=?',
                              (json.dumps({'activities':{'Reading':'improve'}}),
                               json.dumps({'adjustable':{'distance_km':[0,20]}}),uid))
        self.make_user('old',journey_state='relationship')
        week_service.remember(self.conn,'x','old',9)
        self.conn.commit()
        week_service.scheduled_round(self.conn,self.now)
        self.assertIn(('a','x',1),self.cards())
        self.assertIn(('b','y',1),self.cards())

    def test_history_decides_only_after_compatibility(self):
        self.make_user('old',journey_state='relationship')
        self.conn.execute("UPDATE Account SET locked_at=1 WHERE user_id='y'")
        week_service.remember(self.conn,'a','old',2)
        self.conn.commit()
        week_service.scheduled_round(self.conn,self.now)
        self.assertIn(('b','x',1),self.cards())
        self.assertIn(('a','x',2),self.cards())

    def test_scheduled_allocation_does_not_run_in_other_modes(self):
        with mock.patch('discovery.enabled',return_value=True):
            week_service.scheduled_round(self.conn,self.now)
        with mock.patch('async_rehearsal.enabled',return_value=True):
            week_service.scheduled_round(self.conn,self.now)
        self.assertFalse(self.cards())
