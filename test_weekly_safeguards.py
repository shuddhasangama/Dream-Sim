"""Weekly matching regressions. Synthetic accounts and an isolated local DB."""
import json
from unittest import mock

import chemistry_audit
import clock
import dating_deadlines
import db
import member_lock
import test_week_api
import week_service
from test_segment_efg_routes import app_module


class WeeklySafeguards(test_week_api.WeekApiTests):
    # Reuse the authenticated API fixture without re-running its own tests.
    locals().update({k: None for k in dir(test_week_api.WeekApiTests) if k.startswith('test_')})

    def setUp(self):
        super().setUp()
        self.profile('owner', gender='female')
        self.profile('partner', gender='male')
        self.profile('stranger', gender='female')

    def profile(self, uid, prefs=None, **stats):
        row = db.fetch_one(self.conn, 'User', id=uid)
        row['stats_json'] = json.dumps({**json.loads(row['stats_json']), 'age':30,
                                       'neighbourhoods':['jayanagar'], **stats})
        row['vision_json'] = json.dumps([{'key':'Intimacy','stance':['Emotional']}])
        if prefs:
            row['preferences_json'] = json.dumps({**json.loads(row['preferences_json']), **prefs})
        db.insert_row(self.conn, 'User', row)

    def prepare_week(self, week=1, uid='owner'):
        self.set_clock(week=week)
        response = self.request('/week/prepare', uid=uid, method='POST', body={})
        self.assertEqual(response.status_code, 200, response.json)
        return [m['candidate_id'] for m in db.fetch_all(self.conn, 'Match', user_id=uid, week=week)]

    def test_old_and_new_same_religion_allocate_reciprocally(self):
        self.profile('owner', religion=['Hindu'], prefs={'adjustable':{'religion':['Hindu']}})
        self.profile('partner', religion='Hindu')
        self.assertEqual(self.prepare_week(), ['partner'])
        self.assertEqual(self.prepare_week(uid='partner'), ['owner'])
        self.assertEqual(len(db.fetch_all(self.conn,'WeeklyIntroduction')), 1)

    def test_explicit_and_ignored_choices_win(self):
        self.profile('owner', religion=['Hindu'], prefs={'partner_choices':{'religion':['Muslim']}})
        self.profile('partner', religion=['Hindu'])
        self.assertEqual(self.prepare_week(), [])
        self.profile('owner', religion=['Muslim'], prefs={'partner_choices':{},'ignored':['religion']})
        self.profile('partner', prefs={'ignored':['religion']})
        self.assertEqual(self.prepare_week(2), ['partner'])

    def test_marital_filter_is_voluntary_mutual_and_persists_without_changing_stats(self):
        self.profile('owner',marital_history='Never married')
        self.profile('partner',marital_history='Divorced')
        def choice(response):
            self.assertEqual(response.status_code,200,response.json)
            return next(c for c in response.json['data']['partner_choices'] if c['field']=='marital_history')
        def select(uid,values):
            return self.request('/reach/set-choices',uid=uid,method='POST',
                                body={'field':'marital_history','selected_values':values})
        field = choice(self.request('/reach'))
        self.assertTrue(field['ignored'])
        self.assertEqual(field['options'],['Never married','Divorced','Widowed'])
        self.assertEqual(select('owner',['invalid']).status_code,400)
        allowed = ['Divorced','Widowed']
        self.assertEqual(choice(select('owner',allowed))['selected'],allowed)
        self.assertEqual(choice(self.request('/reach'))['selected'],allowed)
        self.assertEqual(json.loads(db.fetch_one(self.conn,'User',id='owner')['stats_json'])['marital_history'],'Never married')
        choice(select('partner',['Widowed']))
        self.assertEqual(self.prepare_week(),[])
        self.assertTrue(choice(select('partner',[]))['ignored'])
        self.assertEqual(self.prepare_week(2),['partner'])

    def test_saved_marital_preference_rechecked_before_reveal_and_acceptance(self):
        self.profile('owner', prefs={'partner_choices':{'marital_history':['Divorced']}})
        self.profile('partner', marital_history='Divorced')
        self.assertEqual(self.prepare_week(), ['partner'])
        self.profile('partner', marital_history='Never married')
        self.assertEqual(self.request('/week').json['data']['matches'], [])
        self.assertEqual(self.action('owner','owner:1:1','interest').status_code,409)

    def test_disabled_before_matching(self):
        self.conn.execute("UPDATE Account SET auth_enabled=0 WHERE user_id='partner'")
        self.conn.commit()
        self.assertEqual(self.prepare_week(), [])
        self.assertNotIn('partner', self.reach())

    def test_lock_after_interest_blocks_card_and_contact(self):
        self.prepare_week()
        self.assertEqual(self.action('partner','partner:1:1','interest').status_code,200)
        member_lock.lock(self.conn,'partner','admin','test')
        self.assertEqual(self.request('/week').json['data']['matches'], [])
        self.assertEqual(self.request('/matches/owner:1:1').status_code,404)
        self.assertEqual(self.action('owner','owner:1:1','interest').status_code,409)
        self.assertFalse(db.fetch_all(self.conn,'LockIn'))
        self.assertEqual(self.request('/reach').status_code,200)
        self.assertNotIn('partner', self.reach())

    def reach(self, status='verified'):
        with app_module.app.test_request_context():
            user = app_module.load_user('owner')
            pool, unverified = app_module.reach_pool({**user,'bgv_status':status})
            self.assertEqual(unverified, status != 'verified')
            return {p['user_id'] for p in pool if p['user_id'] != 'owner'}

    def test_reach_visibility_even_with_a_stale_cache(self):
        with app_module.app.test_request_context():
            cached = app_module.load_pool()
        with mock.patch.object(app_module, '_reach_candidates', return_value=cached):
            self.assertEqual(self.reach(), {'partner','stranger'})
            for status in ('pending','skipped','declared'):
                self.conn.execute("UPDATE User SET bgv_status=? WHERE id='partner'",(status,))
                self.conn.commit()
                self.assertEqual(self.reach(), {'stranger'})
                self.assertEqual(self.reach('pending'), {'partner','stranger'})

    def test_hidden_unopened_card_stays_excluded_for_eight_following_weeks(self):
        self.prepare_week()
        self.assertEqual(self.prepare_week(uid='stranger'), ['partner'])
        self.assertEqual(self.action('owner','owner:1:1','interest').status_code,200)
        self.assertEqual(self.action('partner','partner:1:1','interest').status_code,200)
        self.set_clock(day='Tue')
        for uid in ('owner','partner','stranger'):
            week = self.request('/week',uid=uid).json['data']
            self.assertEqual(week['matches'],[])
            self.assertFalse([m for row in week['schedule']['grid']['rows'] for day in row['days']
                              for m in day['moments'] if m['key'].startswith('match_')])
        self.assertEqual(self.action('stranger','stranger:1:2','interest').status_code,409)
        self.assertEqual(dating_deadlines.expire(self.conn,clock.SimulationClock.at(1,'Fri',0)),1)
        self.assertEqual(self.request('/week',uid='stranger').json['data']['matches'],[])
        self.assertIn('stranger',week_service.recent_partners(self.conn,'partner',9))
        self.assertEqual(self.prepare_week(9,'stranger'), [])
        self.assertEqual(self.prepare_week(10,'stranger'), ['partner'])

    def test_legacy_one_sided_decline_and_released_pair(self):
        self.match('partner','owner')
        self.assertEqual(self.action('partner','partner:1:1','pass').status_code,200)
        self.assertEqual(self.prepare_week(2), [])
        self.make_lockin('stranger','partner')
        self.conn.execute("UPDATE LockIn SET status='released'")
        self.conn.commit()
        self.assertEqual(self.prepare_week(9,'stranger'), [])

    def test_no_plan_released_on_next_week_even_if_both_people_were_offline(self):
        self.make_lockin('owner','partner')
        self.assertEqual(self.prepare_week(2,'stranger'), ['partner'])
        self.assertEqual(db.fetch_one(self.conn,'LockIn',id='lock-1')['release_reason'],'agreement_expired')

    def test_confirmed_and_continuing_exceptions(self):
        self.make_lockin('owner','partner')
        friday = clock.SimulationClock.at(1,'Fri',0)
        self.assertEqual(dating_deadlines.expire(self.conn,clock.SimulationClock.at(1,'Thu',23)),0)
        self.conn.execute("UPDATE LockIn SET dates_completed=1")
        self.conn.commit()
        self.assertEqual(dating_deadlines.expire(self.conn,friday),0)
        self.conn.execute("UPDATE LockIn SET dates_completed=0")
        self.conn.commit()
        self.make_plan('lock-1',status='confirmed')
        self.assertEqual(dating_deadlines.expire(self.conn,friday),0)
        self.assertEqual(db.fetch_one(self.conn,'LockIn',id='lock-1')['status'],'active')

    def test_deadline_closes_unsigned_plan_once_and_blocks_late_signing(self):
        self.make_lockin('owner','partner')
        self.make_plan('lock-1')
        self.set_clock(day='Fri',hour=0)
        response = self.request('/date-plans/plan-1/agreement/steps',method='POST',body={'step':'playbook'})
        self.assertEqual(response.status_code,409,response.json)
        self.assertEqual(db.fetch_one(self.conn,'LockIn',id='lock-1')['release_reason'],'agreement_expired')
        self.assertEqual(db.fetch_one(self.conn,'DatePlan',id='plan-1')['status'],'cancelled')
        self.assertEqual(self.request('/reach',uid='partner').status_code,200)
        self.assertEqual(len(db.fetch_all(self.conn,'DateResolution')),1)

    def test_audit_counts_only_active_verified_members_and_preserves_answers(self):
        self.profile('owner',chemistry_saved_at='test')
        self.conn.execute("UPDATE User SET skills_json='{}' WHERE id='partner'")
        self.conn.execute("UPDATE Account SET auth_enabled=0 WHERE user_id='stranger'")
        self.conn.commit()
        before = self.domain_snapshot()
        self.assertEqual(chemistry_audit.counts(self.conn),(2,1))
        self.assertEqual(before,self.domain_snapshot())
