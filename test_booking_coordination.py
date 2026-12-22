"""Pair ownership, overlap gates, repeat cycles and immutable booking inputs."""
import json
import os
from unittest import mock

import booking_coordination
import auth_sessions
import db
import test_planning_api
from test_segment_efg_routes import RouteTestCase, app_module


class BookingTests(RouteTestCase):
    request = test_planning_api.PlanningApiTests.request
    align = test_planning_api.PlanningApiTests.align

    def setUp(self):
        super().setUp()
        config = mock.patch.dict(app_module.app.config, {'AUTH_ENABLED': True})
        config.start()
        self.addCleanup(config.stop)
        self.headers = {}
        for who in ('owner', 'partner', 'stranger'):
            self.make_user(who)
            db.insert_row(self.conn, 'Account', {'id': who, 'user_id': who, 'email': who+'@test.example',
                'auth_enabled': 1, 'verification_required': 1, 'verified_email': 1, 'created_at': 'test'})
            token = auth_sessions.issue(self.conn, who)
            self.headers[who] = {'Authorization': 'Bearer '+token['access_token']}
        self.set_clock()
        self.make_lockin('owner', 'partner')
        self.base = '/lock-ins/lock-1'
        self.slot = {'day': 'Sat', 'meal_slot': 'dinner'}
        flag = mock.patch.dict(os.environ, {'DHASHU_BOOKING_COORDINATION_ENABLED': '1'})
        flag.start()
        self.addCleanup(flag.stop)

    def view(self, uid='owner'):
        return self.request(self.base+'/calendar', uid=uid).json['data']['booking']

    def choose(self, uid='owner', places=None, **extra):
        state = self.view(uid)
        body = {'scope': state.get('scope'), 'revision': state.get('revision'),
                'neighbourhoods': places or ['indiranagar'], **extra}
        return self.request(self.base+'/neighbourhoods', uid=uid, method='PUT', body=body)

    def test_date_planning_accepts_five_bookable_areas_but_not_six(self):
        places = ['indiranagar', 'koramangala', 'mg-road', 'whitefield', 'hsr-layout']
        self.assertEqual(self.choose(places=places).status_code, 200)
        self.assertEqual(self.choose(places=places + ['jayanagar']).status_code, 400)
        self.assertCountEqual(self.view()['mine'], places)
        self.assertEqual(self.choose('partner', ['hsr-layout']).status_code, 200)
        self.assertEqual(self.view()['shared_neighbourhoods'], ['hsr-layout'])

    def prepare(self):
        for who in ('owner', 'partner'):
            self.assertEqual(self.align(who).status_code, 200)
            self.assertEqual(self.choose(who).status_code, 200)
            self.assertEqual(self.request(self.base+'/availability', uid=who, method='PUT', body={'slots': [self.slot]}).status_code, 200)

    def confirm(self):
        response = self.request(self.base+'/date-plan', method='POST', body=self.slot)
        if response.status_code != 200 or not response.json['data'].get('time_proposal'):
            return response
        proposal = response.json['data']['time_proposal']
        return self.request(self.base+'/date-plan', uid='partner', method='POST',
                            body={**self.slot, 'proposal_id':proposal['id']})

    def test_shared_choices_and_frozen_snapshot_are_private_and_stable(self):
        self.prepare()
        self.choose('owner', ['indiranagar', 'koramangala'])
        self.assertEqual(self.view('partner')['shared_neighbourhoods'], ['indiranagar'])
        self.assertEqual(self.view('partner')['mine'], ['indiranagar'])
        self.assertTrue(self.view()['ready'])
        result = self.confirm()
        self.assertEqual(result.status_code, 200, result.json)
        pid = result.json['data']['id']
        self.assertEqual(result.json['data']['venue'], 'Restaurant booking pending')
        snapshot = self.view()['snapshot']
        self.assertEqual(snapshot['dateplan_id'], pid)
        self.assertEqual(snapshot['radius_steps_km'], [1, 2, 3])
        self.assertEqual(snapshot['reservation_status'], 'not_requested')
        self.assertEqual(snapshot['neighbourhoods'][0]['id'], 'indiranagar')
        self.assertEqual(self.confirm().json['data']['id'], pid)
        self.assertEqual(len(db.fetch_all(self.conn, 'BookingSnapshot')), 1)
        self.assertEqual(self.choose().status_code, 409)
        self.conn.execute('UPDATE User SET stats_json=? WHERE id=?', (json.dumps({'city':'Delhi'}), 'owner'))
        self.conn.commit()
        self.assertEqual(self.view()['snapshot'], snapshot)

    def test_no_overlap_never_generates_plan(self):
        self.prepare()
        self.choose('partner', ['jayanagar'])
        self.assertEqual(self.view()['state'], 'no_neighbourhood_overlap')
        self.assertEqual(self.confirm().status_code, 409)
        self.assertEqual(db.fetch_all(self.conn, 'DatePlan'), [])
        self.assertEqual(db.fetch_all(self.conn, 'BookingSnapshot'), [])

    def test_any_respects_the_other_members_choices_through_confirmation(self):
        self.prepare()
        choices = self.request(self.base+'/calendar').json['data']['alignment']['options']
        self.assertIn('Any', choices['budget'])
        self.assertIn('Any', choices['cuisine'])
        for member, budget, cuisine in [('owner', ['Any'], ['Any']),
                                        ('partner', choices['budget'][1:3], ['Thai'])]:
            payload = {'diet':choices['diet'][0], 'budget':budget, 'cuisine':cuisine}
            response = self.request(self.base+'/alignment', uid=member, method='PUT', body=payload)
            self.assertEqual(response.status_code, 200, response.json)
        for uid in ('owner','partner'):
            state = self.view(uid)
            self.assertEqual(state['shared_budgets'], choices['budget'][1:3])
            self.assertEqual(state['shared_cuisines'], ['Thai'])
        self.assertEqual(self.confirm().status_code, 200)
        snapshot = self.view()['snapshot']
        self.assertEqual(snapshot['budget_bands'], choices['budget'][1:3])
        self.assertEqual(snapshot['cuisines'], ['Thai'])

    def test_different_cuisine_and_budget_use_suggestions(self):
        self.prepare()
        stats = db.load_json_field(db.fetch_one(self.conn, 'User', id='partner')['stats_json'], {})
        stats['cuisine'] = ['unshared']
        self.conn.execute('UPDATE User SET stats_json=? WHERE id=?', (json.dumps(stats), 'partner'))
        self.conn.commit()
        self.assertTrue(self.view()['ready'])
        stats['budget'] = [self.request(self.base+'/calendar').json['data']['alignment']['options']['budget'][1]]
        self.conn.execute('UPDATE User SET stats_json=? WHERE id=?', (json.dumps(stats), 'partner'))
        self.conn.commit()
        self.assertTrue(self.view()['ready'])
        self.assertFalse(self.view()['shared_budgets'])
        plan = self.confirm().json['data']
        self.assertEqual(plan['cuisine'], 'Multi-cuisine')
        self.assertEqual(plan['budget_estimate'], self.request(self.base+'/calendar').json['data']['alignment']['options']['budget'][0])

    def test_repeating_week_flexible_offer_to_debrief(self):
        from datetime import datetime, timedelta, timezone
        import accelerated_clock
        import ceremony
        import guru_dating
        import identity_capture
        anchor = datetime(2026, 12, 18, tzinfo=timezone.utc)
        self.conn.execute('UPDATE "LockIn" SET week=52')
        self.conn.commit()

        def save(who, slot, week=52):
            return self.request(self.base+'/availability', uid=who, method='PUT',
                                body={'slots': [slot] if slot else [], 'week': week, 'share_offer': True})

        def accept(**changes):
            body = {**self.slot, 'cycle': 1, 'week': 52, 'accept_offer': True,
                    'neighbourhood': 'jayanagar', **changes}
            return self.request(self.base+'/date-plan', method='POST', body=body)

        def now(minutes):
            return anchor + timedelta(minutes=minutes)

        flags = {'DHASHU_TEST_START_UTC': anchor.isoformat(), 'DHASHU_TEST_START_WEEK':'52',
                 'DHASHU_TEST_REPEAT':'true', 'DHASHU_ACCELERATED_TEST':'true', 'DHASHU_SIMULATED_CLOCK':'true',
                 'DHASHU_ASYNC_TEST':'false', 'BETA_DATE_SIMULATION_ENABLED':'1',
                 'DHASHU_RESTAURANT_MODE':'simulation','DHASHU_RESTAURANT_SCENARIO':'success',
                 'DHASHU_IDENTITY_CAPTURE_ENABLED':'1','DHASHU_IDENTITY_TEST_AUTO_APPROVE':'0'}
        with mock.patch.dict(os.environ, flags), mock.patch.object(app_module, 'datetime', wraps=datetime) as timer:
            timer.now.return_value = now(9)
            for who, area in [('owner','indiranagar'),('partner','jayanagar')]:
                self.assertEqual(self.align(who).status_code,200)
                self.assertEqual(self.choose(who,[area]).status_code,200)
            sun = {'day':'Sun','meal_slot':'lunch'}
            self.assertEqual(save('owner', sun).status_code,409)
            timer.now.return_value = now(12)
            self.assertEqual(save('owner', sun).status_code,200)
            self.assertEqual(save('partner', self.slot).status_code,200)
            self.assertEqual(save('partner', None).status_code,400)
            self.assertNotIn('offered_slots', self.view())
            self.assertEqual(accept().status_code,409)
            timer.now.return_value = now(15)
            self.assertEqual(self.view()['offered_slots'], [self.slot])
            self.assertEqual(self.view('partner')['offered_slots'], [sun])
            self.assertEqual(self.confirm().status_code,409)
            self.assertEqual(accept(neighbourhood='indiranagar').status_code,409)
            self.assertEqual(accept(**sun).status_code,409)
            self.assertEqual(accept(week=51).status_code,409)
            self.assertEqual(save('partner', sun).status_code,200)
            self.assertEqual(accept().status_code,409)
            self.assertEqual(save('partner', self.slot).status_code,200)
            self.assertEqual(db.fetch_all(self.conn,'DatePlan'), [])
            response = accept()
            self.assertEqual(response.status_code,200,response.json)
            proposal = response.json['data']['time_proposal']
            response = self.request(self.base+'/date-plan', uid='partner', method='POST',
                body={**self.slot, 'cycle':1, 'week':52, 'neighbourhood':'jayanagar', 'proposal_id':proposal['id']})
            plan = response.json['data']
            self.assertEqual(plan['status'],'pending_signatures')
            self.assertEqual(plan['datetime'],app_module.slot_datetime(52,'Sat','dinner'))
            self.assertEqual(plan['booking']['neighbourhoods'][0]['id'],'jayanagar')
            self.assertEqual(accept().json['data']['id'],plan['id'])
            self.assertEqual(len(db.fetch_all(self.conn,'DatePlan')),1)
            path = '/date-plans/'+plan['id']
            timer.now.return_value = now(18)
            def blocked():
                res = self.request(path+'/agreement/steps', method='POST',body={'step':'playbook'})
                self.assertEqual(res.json['error']['code'], 'venue_required')
            blocked()
            def restaurant(who, action, **fields):
                res = self.request(path+'/restaurant/actions', uid=who, method='POST',body={'action':action,**fields})
                self.assertEqual(res.status_code,200,res.json)
                return res.json['data']
            menu = restaurant('owner','search',revision=0)
            quote = menu['options'][0]['quote_id']
            vote = restaurant('owner','approve',revision=menu['revision'],quote_id=quote)
            blocked()
            self.assertIn('Waiting for your match', self.request(path).json['data']['venue_step'])
            restaurant('partner','approve',revision=vote['revision'],quote_id=quote)
            self.assertIsNone(self.request(path).json['data']['venue_step'])
            with mock.patch.object(app_module.dateplan,'verify_face',side_effect=AssertionError('unexpected face simulation')):
                for who in ('owner','partner'):
                    for step in [{'step':'playbook'}, {'step':'sign','signed_name':who,
                                  'acks':list(ceremony.ack_keys(ceremony.DATE_AGREEMENT))}, {'step':'face'}]:
                        if step['step'] == 'face':
                            pending = self.request(path+'/agreement/steps', uid=who, method='POST',body=step)
                            self.assertEqual(pending.json['error']['code'],'identity_pending')
                            db.insert_row(self.conn, 'IdentityCapture', {'id':who, 'capture_id':'fixture-'+who,
                                'status':'submitted','account_binding_sha256':identity_capture.account_binding(self.conn,who),
                                'provider':'fixture','image_sha256':'test','captured_at':identity_capture.stamp(),
                                'image_expires_at':'2099-01-01','consent_version':'test','consent_text':'test'})
                            self.conn.commit()
                            identity_capture.provider_result(self.conn,who,'fixture-'+who,'fixture','test','verified')
                        response = self.request(path+'/agreement/steps', uid=who, method='POST',body=step)
                        self.assertEqual(response.status_code,200,response.json)
            self.assertEqual(self.request(path).json['data']['status'],'confirmed')
            for minute, hour in ((21,20),(24,21)):
                timer.now.return_value = now(minute)
                clock = accelerated_clock.read(db.fetch_all(self.conn,'DatePlan'),now(minute))
                self.assertEqual((clock.week,clock.day,clock.hour),(52,'Sat',hour))
                self.assertEqual(self.request(path+'/debrief').json['data']['feedback_open'],minute==24)
            for who in ('owner','partner'):
                self.assertEqual(self.request(path+'/feedback/flags',uid=who,method='PUT',
                    body={'green_flags':guru_dating.GREEN_FLAGS[:2],'red_flags':[],'share_feedback':True}).status_code,200)
                self.assertEqual(self.request(path+'/feedback/decision',uid=who,method='POST',
                    body={'decision':'continue'}).status_code,200)
            self.assertEqual(db.fetch_one(self.conn,'LockIn',id='lock-1')['status'],'active')

    def test_continuing_pair_unsigned_test_plan_can_be_retried_only_next_week(self):
        self.conn.execute('UPDATE "LockIn" SET dates_completed=1')
        self.conn.commit()
        self.prepare()
        pid = self.confirm().json['data']['id']
        path = '/date-plans/'+pid+'/retry-weekend'
        def retry():
            return self.request(path,method='POST',body={})
        self.assertEqual(retry().status_code,409)
        with mock.patch('planning_service.week_for',side_effect=lambda c: c.week):
            self.assertEqual(retry().status_code,409)
            self.set_clock(week=2,day='Wed',hour=18)
            self.assertEqual(self.request(path,method='POST',body={},uid='stranger').status_code,404)
            with mock.patch('billing_catalog.payment_bypass',return_value=False):
                self.assertEqual(retry().status_code,409)
            self.assertEqual(retry().status_code,200)
            self.assertEqual(db.fetch_one(self.conn,'LockIn',id='lock-1')['status'],'active')
            self.assertEqual(self.request(self.base+'/calendar').json['data']['cycle'],2)
            self.assertEqual(retry().status_code,409)

    def test_old_times_are_not_consent_for_a_new_week(self):
        self.conn.execute('UPDATE "LockIn" SET dates_completed=1')
        self.conn.commit()
        self.prepare()
        with mock.patch('planning_service.week_for',side_effect=lambda c: c.week):
            self.set_clock(week=52,day='Thu',hour=12)
            data = self.request(self.base+'/calendar').json['data']
            self.assertEqual(data['my_slots'],[])
            self.assertFalse(data['partner_submitted'])
            self.assertEqual(self.confirm().status_code,409)
            for who in ('owner','partner'):
                self.assertEqual(self.request(self.base+'/availability',uid=who,method='PUT',
                                 body={'slots':[self.slot]}).status_code,200)
            self.assertTrue(self.view()['ready'])
            self.assertNotIn('offered_slots',self.view())
            self.set_clock(week=53,day='Thu',hour=12)
            self.assertFalse(self.view()['ready'])
            self.assertEqual(self.confirm().status_code,409)

    def test_ownership_validation_and_stale_writes(self):
        self.assertEqual(self.request(self.base+'/calendar', uid='stranger').status_code, 404)
        state = self.view()
        self.assertEqual(self.choose(places=['not-a-place']).status_code, 400)
        self.assertEqual(self.choose(places=['indiranagar', 'indiranagar']).status_code, 400)
        self.assertEqual(self.choose().status_code, 200)
        self.assertEqual(self.choose(places=['jayanagar'], revision=state['revision']).status_code, 409)
        self.assertEqual(self.choose(scope='different-cycle').status_code, 409)
        self.assertEqual(self.request(self.base+'/neighbourhoods', uid='stranger', method='PUT', body={'scope':state['scope'],'revision':0,'neighbourhoods':['indiranagar']}).status_code, 404)

    def test_next_cycle_requires_new_choices_and_rollback_is_atomic(self):
        self.prepare()
        original = __import__('planning_service').save
        def fail_plan(conn, table, row):
            if table == 'DatePlan':
                raise RuntimeError('write failed')
            return original(conn, table, row)
        self.assertEqual(self.request(self.base+'/date-plan', method='POST', body=self.slot).status_code, 200)
        pending = db.fetch_one(self.conn, 'LockIn', id='lock-1')['time_proposal_json']
        with mock.patch('planning_service.save', side_effect=fail_plan):
            result = self.request(self.base+'/date-plan', uid='partner', method='POST',
                                  body={**self.slot, 'proposal_id':json.loads(pending)['id']})
            self.assertEqual(result.status_code, 500)
        self.assertEqual(db.fetch_all(self.conn, 'DatePlan'), [])
        self.assertEqual(db.fetch_one(self.conn, 'LockIn', id='lock-1')['time_proposal_json'], pending)
        self.assertEqual(db.fetch_all(self.conn, 'BookingSnapshot'), [])
        self.assertEqual(self.confirm().status_code, 200)
        self.conn.execute("UPDATE DatePlan SET status='completed'")
        self.conn.commit()
        self.assertEqual(self.view()['mine'], [])
        self.assertEqual(self.view()['state'], 'your_preferences')

    def test_disabled_and_unsupported_city(self):
        with mock.patch.dict(os.environ, {'DHASHU_BOOKING_COORDINATION_ENABLED':'0'}):
            self.assertIsNone(self.view())
        self.conn.execute('UPDATE User SET stats_json=? WHERE id=?', (json.dumps({'city':'Unknown'}), 'owner'))
        self.conn.commit()
        self.assertEqual(self.view()['state'], 'unsupported_market')
        self.assertEqual(self.choose().status_code, 409)

    def test_read_is_readonly_and_identical_save_does_not_bump_revision(self):
        before = list(self.conn.iterdump())
        self.view()
        self.assertEqual(before, list(self.conn.iterdump()))
        self.choose()
        revision = self.view()['revision']
        self.choose()
        self.assertEqual(self.view()['revision'], revision)

    def test_web_calendar_uses_same_preferences_and_reset_cascades(self):
        self.login('owner')
        with mock.patch.dict(app_module.app.config, {'AUTH_ENABLED': False}), mock.patch.object(app_module, 'unlocked_or_redirect', return_value=None):
            page = self.client.get('/calendar')
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'Save neighbourhoods', page.data)
        state = self.view()
        with mock.patch.dict(app_module.app.config, {'AUTH_ENABLED': False}):
            result = self.client.post('/calendar/neighbourhoods', data={
                'scope':state['scope'], 'revision':state['revision'], 'neighbourhood':['indiranagar']})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(self.view()['mine'], ['indiranagar'])
        self.prepare()
        self.assertEqual(self.confirm().status_code, 200)
        self.conn.execute('DELETE FROM DatePlan')
        self.conn.execute('DELETE FROM Availability')
        self.conn.execute('DELETE FROM LockIn')
        self.conn.commit()
        self.assertEqual(db.fetch_all(self.conn, 'BookingSnapshot'), [])
        self.assertEqual(db.fetch_all(self.conn, 'BookingPreference'), [])
