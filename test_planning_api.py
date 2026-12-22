"""Isolated bearer-only date planning, privacy, retries and web parity."""
import json
import os
from unittest import mock
import ceremony
import date_alignment
import db
import auth_sessions
import planning_service
from test_segment_efg_routes import RouteTestCase, app_module
import test_week_api


class PlanningApiTests(RouteTestCase):
    request = test_week_api.WeekApiTests.request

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

    def test_date_preferences_review_is_pair_scoped_and_persists_areas(self):
        row=db.fetch_one(self.conn,'User',id='owner')
        stats=db.load_json_field(row['stats_json'],{});stats['city']='Bangalore'
        row['stats_json']=json.dumps(stats);db.insert_row(self.conn,'User',row)
        before=self.request(self.base+'/calendar').json['data']
        self.assertFalse(before['preferences_reviewed'])
        self.assertEqual(len(before['date_neighbourhoods']['options']),10)
        options=before['alignment']['options']
        body={k:options[k][0] if k=='diet' else [options[k][0]] for k in options}
        body['neighbourhoods']=['indiranagar','koramangala','mg-road']
        after=self.request(self.base+'/alignment',method='PUT',body=body)
        self.assertEqual(after.status_code,200,after.json)
        self.assertTrue(after.json['data']['preferences_reviewed'])
        self.assertEqual(after.json['data']['date_neighbourhoods']['mine'],body['neighbourhoods'])
        self.assertFalse(planning_service.preferences_reviewed(self.conn,'owner','another-pair'))
        body['neighbourhoods']=['saket']
        self.assertEqual(self.request(self.base+'/alignment',method='PUT',body=body).status_code,400)
        self.assertEqual(self.request(self.base+'/calendar').json['data']['date_neighbourhoods']['mine'],['indiranagar','koramangala','mg-road'])

    def align(self, uid):
        options = self.request(self.base+'/calendar', uid=uid).json['data']['alignment']['options']
        return self.request(self.base+'/alignment', uid=uid, method='PUT', body={k: options[k][0] if k == 'diet' else [options[k][0]] for k in options})

    def prepare(self):
        for who in ('owner', 'partner'):
            self.assertEqual(self.align(who).status_code, 200)
            r = self.request(self.base+'/availability', uid=who, method='PUT', body={'slots': [self.slot]})
            self.assertEqual(r.status_code, 200, r.json)
        r = self.request(self.base+'/date-plan', method='POST', body=self.slot)
        self.assertEqual(r.status_code, 200, r.json)
        proposal = r.json['data']['time_proposal']
        self.assertTrue(proposal['mine'])
        self.assertIsNone(r.json['data']['current_plan_id'])
        r = self.request(self.base+'/date-plan',uid='partner',method='POST',body={**self.slot,'proposal_id':proposal['id']})
        self.assertEqual(r.status_code, 200, r.json)
        return '/date-plans/'+r.json['data']['id']

    def step(self, path, who, step, **body):
        return self.request(path+'/agreement/steps', uid=who, method='POST', body={'step': step, **body})

    def test_greeting_is_optional_private_and_changeable_after_signing(self):
        def profile(value):
            return self.request('/profile/stats',method='PATCH',body={'fields':{},'boundary':value})
        self.assertEqual(profile('unknown').status_code,400)
        self.assertEqual(profile('namaste').status_code,200)
        self.assertEqual(self.request('/profile/stats').json['data']['boundary'],'namaste')
        path = self.prepare()
        self.assertEqual(self.request(path,uid='partner').json['data']['boundaries']['partner'],'namaste')
        self.conn.execute("UPDATE DatePlan SET status='confirmed'")
        self.conn.commit()
        def change(value,who='owner'):
            return self.request(path+'/boundary',uid=who,method='PUT',body={'value':value})
        self.assertEqual(change('hug','stranger').status_code,404)
        self.assertEqual(change('arbitrary').status_code,400)
        self.assertEqual(change('bow').json['data']['boundaries']['mine'],'bow')
        self.assertEqual(self.request(path,uid='partner').json['data']['boundaries']['partner'],'bow')
        self.assertEqual(change('').json['data']['boundaries']['mine'],'')
        self.assertEqual(change(None).json['data']['boundaries']['mine'],'namaste')
        self.assertEqual(profile('').status_code,200)
        self.assertEqual(self.request(path).json['data']['boundaries']['mine'],'')
        self.assertEqual(self.request(path).json['data']['status'],'confirmed')

    def test_proposal_requires_partner_and_current_availability(self):
        self.set_clock(day='Thu',hour=12)
        second = {'day':'Sun','meal_slot':'lunch'}
        for who in ('owner','partner'):
            self.align(who)
            self.request(self.base+'/availability',uid=who,method='PUT',body={'slots':[self.slot,second],'share_offer':True,'share_dining':who=='owner'})
        def post(who, **extra):
            return self.request(self.base+'/date-plan',uid=who,method='POST',body={**self.slot,**extra})
        pending = post('owner').json['data']
        self.assertIsNone(pending['partner_preferences'])
        self.assertEqual(set(self.request(self.base+'/calendar',uid='partner').json['data']['partner_preferences']),
                         {'slots','diet','budget','cuisine'})
        token = pending['time_proposal']['id']
        self.assertEqual(post('owner',proposal_id=token).status_code,409)
        self.assertEqual(post('partner',proposal_id=token,**second).status_code,409)
        self.assertEqual(post('partner').status_code,409)
        self.request(self.base+'/availability',uid='partner',method='PUT',body={'slots':[self.slot]})
        self.assertEqual(post('partner',proposal_id=token).status_code,409)
        self.assertEqual(db.fetch_all(self.conn,'DatePlan'),[])
        pending = post('partner').json['data']
        self.assertEqual(post('owner',proposal_id=pending['time_proposal']['id']).status_code,200)
        self.assertEqual(len(db.fetch_all(self.conn,'DatePlan')),1)

    def test_existing_mobile_build_gets_readable_clauses_and_server_face_flag(self):
        path = self.prepare()
        before = self.domain_snapshot()
        with mock.patch.dict(os.environ, {'BETA_DATE_SIMULATION_ENABLED': '0'}):
            data = self.request(path+'/agreement').json['data']
            self.assertFalse(data['face_simulation_available'])
        self.assertTrue(data['clauses'])
        for clause in data['clauses']:
            self.assertEqual(clause['text'], f"{clause['n']}. {clause['title']} — {clause['body']}")
            self.assertFalse(clause['text'].startswith('{'))
        with mock.patch.dict(os.environ, {'BETA_DATE_SIMULATION_ENABLED': '1'}):
            self.assertTrue(self.request(path+'/agreement').json['data']['face_simulation_available'])
        self.assertEqual(before, self.domain_snapshot())

    def test_week_completion_uses_saved_state_and_boundary_has_profile_route(self):
        before = self.request('/week').json['data']['activity_status']
        self.assertNotIn('calendar_closes', before)
        path = self.prepare()
        data = self.request('/week').json['data']
        self.assertEqual(data['activity_status']['calendar_closes'], 'Completed')
        self.assertNotIn('sign', data['activity_status'])
        journey = self.request('/journey/status').json['data']
        surfaces = {s['key']: s for s in journey['surfaces']}
        self.assertFalse(surfaces['calendar']['eligible'])
        self.assertEqual(surfaces['boundaries']['request']['path'], '/api/v1/profile/chemistry')
        response = self.request('/profile/chemistry/entries/physical_boundary', method='PUT', body={'value':'namaste'})
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['data']['answers']['physical_boundary'],'namaste')
        self.conn.execute('UPDATE DatePlan SET status=? WHERE id=?', ('confirmed',path.split('/')[-1]))
        self.conn.commit()
        self.assertEqual(self.request('/week').json['data']['activity_status']['sign'],'Completed')

    def test_complete_two_actor_flow_and_exact_retries(self):
        path = self.prepare()
        self.assertEqual(self.request(self.base+'/date-plan', method='POST', body=self.slot).json['data']['id'], path.split('/')[-1])
        self.assertEqual(len(db.fetch_all(self.conn, 'DatePlan')), 1)
        with mock.patch.dict(os.environ, {'BETA_DATE_SIMULATION_ENABLED': '1'}), mock.patch.object(app_module.dateplan, 'verify_face', return_value=True):
            for who in ('owner', 'partner'):
                self.assertEqual(self.step(path, who, 'face').status_code, 409)
                self.assertEqual(self.step(path, who, 'playbook').status_code, 200)
                self.assertEqual(self.step(path, who, 'playbook').json['data']['step'], 'sign')
                self.assertEqual(self.step(path, who, 'sign', signed_name='Private '+who, acks=list(ceremony.ack_keys(ceremony.DATE_AGREEMENT))).status_code, 200)
                self.assertEqual(self.step(path, who, 'face').json['data']['step'], 'done')
                before = self.domain_snapshot()
                self.assertEqual(self.step(path, who, 'face').status_code, 200)
                self.assertEqual(self.domain_snapshot(), before)
        result = self.request(path).json['data']
        self.assertEqual(result['status'], 'confirmed')
        self.assertTrue(result['my_signed'] and result['partner_signed'])
        self.assertEqual(len(db.fetch_all(self.conn, 'Signature')), 2)
        self.assertNotIn('Private partner', json.dumps(self.request(path+'/agreement').json))

    def test_reads_are_read_only_and_foreign_resources_are_hidden(self):
        path = self.prepare()
        before = self.domain_snapshot()
        for route in (self.base+'/calendar', path, path+'/agreement'):
            self.assertEqual(self.request(route).status_code, 200)
            self.assertEqual(self.request(route, uid='stranger').status_code, 404)
        self.assertEqual(self.domain_snapshot(), before)

    def test_alignment_and_overlap_are_required(self):
        for who in ('owner', 'partner'):   # a partner whose alignment answers are gone again
            stats = json.loads(db.fetch_one(self.conn, 'User', id=who)['stats_json'])
            for key in ('cuisine', 'budget'):
                stats.pop(key, None)
            self.conn.execute('UPDATE User SET stats_json=? WHERE id=?', (json.dumps(stats), who))
        self.conn.commit()
        self.assertEqual(self.request(self.base+'/date-plan', method='POST', body=self.slot).json['error']['code'], 'alignment_required')
        for who in ('owner', 'partner'):
            self.align(who)
        r = self.request(self.base+'/date-plan', method='POST', body=self.slot)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(len(db.fetch_all(self.conn, 'DatePlan')), 0)

    def test_strict_json_slots_and_fields(self):
        for slots in ([{'day': 'Fri', 'meal_slot': 'breakfast'}], [self.slot, self.slot], ['Sat'], {}, [{'day': ['Sat'], 'meal_slot': 'dinner'}]):
            self.assertEqual(self.request(self.base+'/availability', method='PUT', body={'slots': slots}).status_code, 400)
        self.assertEqual(self.request(self.base+'/availability', method='PUT', body={'slots': [], 'user_id': 'partner'}).status_code, 400)
        self.assertEqual(self.request(self.base+'/alignment', method='PUT', body={'budget': {}, 'diet': [], 'cuisine': 1}).status_code, 400)

    def test_payment_is_required_and_never_granted_by_api(self):
        with mock.patch.dict(os.environ, {'DHASHU_PAYMENT_BYPASS': '0', 'PAYMENTS_ENABLED': '0'}):
            payment=self.request(self.base+'/calendar').json['data']['payment']
            self.assertFalse(payment['satisfied'])
            self.assertTrue(payment['enforced'])
            r = self.request(self.base+'/availability', method='PUT', body={'slots': [self.slot]})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.json['error']['code'],'payment_required')
            self.assertEqual(self.request(self.base+'/calendar',uid='stranger').status_code,404)
            self.assertEqual(db.fetch_all(self.conn, 'Payment'), [])

    def test_face_simulation_is_opt_in_and_acks_cannot_be_skipped(self):
        path = self.prepare()
        self.assertEqual(self.step(path, 'owner', 'playbook').status_code, 200)
        self.assertEqual(self.step(path, 'owner', 'sign', signed_name='Name', acks=[]).status_code, 400)
        self.assertEqual(self.step(path, 'owner', 'sign', signed_name='Name', acks=list(ceremony.ack_keys(ceremony.DATE_AGREEMENT))).status_code, 200)
        with mock.patch.dict(os.environ, {'BETA_DATE_SIMULATION_ENABLED': '0'}):
            self.assertEqual(self.step(path, 'owner', 'face').status_code, 403)
        self.assertEqual(db.fetch_all(self.conn, 'Signature'), [])

    def test_plan_freezes_inputs_and_rejects_different_confirmation(self):
        path = self.prepare()
        before = self.domain_snapshot()
        with mock.patch.dict(app_module.app.config, {'AUTH_ENABLED':False}):
            self.login('owner')
            self.assertEqual(self.client.post('/calendar/no-overlap',data={'choice':'next_weekend'}).status_code,409)
        self.assertEqual(self.domain_snapshot(),before)
        self.assertEqual(self.align('owner').status_code, 409)
        self.assertEqual(self.request(self.base+'/availability', method='PUT', body={'slots': []}).status_code, 409)
        self.assertEqual(self.request(self.base+'/date-plan', method='POST', body={'day': 'Sun', 'meal_slot': 'dinner'}).status_code, 409)
        self.assertEqual(self.request(path+'/selections', method='PUT', body={'dietary': 'Vegan', 'dress': 'Casual'}).status_code, 200)
        self.step(path, 'partner', 'playbook')
        self.step(path, 'partner', 'sign', signed_name='Name', acks=list(ceremony.ack_keys(ceremony.DATE_AGREEMENT)))
        self.assertEqual(self.request(path+'/selections', method='PUT', body={'dietary': '', 'dress': ''}).status_code, 409)

    def test_availability_rolls_back_on_insert_failure(self):
        self.request(self.base+'/availability', method='PUT', body={'slots': [self.slot]})
        before = self.domain_snapshot()
        with mock.patch.object(planning_service, 'save', side_effect=RuntimeError('write failed')):
            with self.assertRaises(RuntimeError):
                planning_service.availability(self.conn, 'owner', 'lock-1', [{'day': 'Sun', 'meal_slot': 'lunch'}])
        self.assertEqual(self.domain_snapshot(), before)

    def test_html_uses_same_overlap_validation(self):
        for who in ('owner', 'partner'):
            self.align(who)
        with mock.patch.dict(app_module.app.config, {'AUTH_ENABLED': False}):
            self.login('owner')
            r = self.client.post('/calendar/confirm', data=self.slot)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(db.fetch_all(self.conn, 'DatePlan'), [])

    def test_foreign_mutations_and_closed_resources_cannot_change_state(self):
        path = self.prepare()
        before = self.domain_snapshot()
        for route, method, body in (
            (self.base+'/availability','PUT',{'slots': [self.slot]}),
            (self.base+'/date-plan','POST',self.slot),
            (path+'/selections','PUT',{'dietary':'x','dress':'x'}),
            (path+'/agreement/steps','POST',{'step':'playbook'})):
            self.assertEqual(self.request(route, uid='stranger', method=method, body=body).status_code,404)
        self.assertEqual(self.domain_snapshot(),before)
        self.conn.execute('UPDATE DatePlan SET status=?',('cancelled',))
        self.conn.commit()
        self.assertEqual(self.step(path,'owner','playbook').status_code,409)

    def test_web_signature_and_api_signature_share_confirmation(self):
        path = self.prepare()
        with mock.patch.dict(app_module.app.config, {'AUTH_ENABLED':False}), mock.patch.object(app_module.dateplan,'verify_face',return_value=True):
            self.login('owner')
            self.assertEqual(self.client.post('/plan/sign',data={key:'on' for key in ceremony.ack_keys(ceremony.DATE_AGREEMENT)}).status_code,302)
        self.assertTrue(self.request(path).json['data']['my_signed'])
        with mock.patch.dict(os.environ, {'BETA_DATE_SIMULATION_ENABLED':'1'}), mock.patch.object(app_module.dateplan,'verify_face',return_value=True):
            self.step(path,'partner','playbook')
            self.step(path,'partner','sign',signed_name='Partner',acks=list(ceremony.ack_keys(ceremony.DATE_AGREEMENT)))
            self.assertEqual(self.step(path,'partner','face').status_code,200)
        self.assertEqual(self.request(path).json['data']['status'],'confirmed')

    def test_json_media_auth_and_invalid_step_types(self):
        path = self.prepare()
        self.assertEqual(self.client.get('/api/v1'+path).status_code,401)
        r=self.client.put('/api/v1'+self.base+'/availability',data='slots=[]',headers=self.headers['owner'])
        self.assertEqual(r.status_code,415)
        for value in ([],{},None,123):
            self.assertEqual(self.step(path,'owner',value).status_code,400)
        self.assertEqual(self.request(path).headers['Cache-Control'],'no-store')
