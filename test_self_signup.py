"""Fresh-account OTP → saved signup → supported market; no real messages/provider IO."""
import json
import os
import uuid
from unittest.mock import patch
from cryptography.fernet import Fernet
import db
import auth_delivery
import onboarding
import self_signup
from test_segment_efg_routes import RouteTestCase,app_module

class SelfSignupTests(RouteTestCase):
    def setUp(self):
        super().setUp()
        for p in [patch.dict(app_module.app.config,{'AUTH_ENABLED':True}),patch.dict(os.environ,{'SIGNZY_ENV':'preproduction','DHASHU_BILLING_MODE':'disabled','SIGNZY_RECEIPT_ENCRYPTION_KEY':Fernet.generate_key().decode()}),patch.object(auth_delivery,'configured',return_value=True),patch.object(auth_delivery,'start',side_effect=lambda *args:'VE'+uuid.uuid4().hex),patch.object(auth_delivery,'check',return_value=True)]:p.start();self.addCleanup(p.stop)
    @patch.dict(os.environ, {'DHASHU_BGV_APP_ENABLED':'0','DHASHU_PAYMENTS_ENABLED':'0'})
    def test_paused_signup_stays_pending_after_resume(self):
        uid,h=self.signup()
        def submit():
            return self.client.post('/api/v1/signup/complete',headers=h,json={})
        self.assertEqual(submit().status_code,409)
        self.client.put('/api/v1/profile/vision/template',headers=h,json={'schema_version':2,'template':'explore','pillars':{'Intimacy':['Emotional'],'Travel together':[]}})
        self.client.put('/api/v1/signup/stats',headers=h,json=self.stats())
        picks={name:'good' for name in onboarding.ACTIVITIES[:4]}
        self.client.put('/api/v1/profile/chemistry/activities',headers=h,json={'activities':picks})
        result=submit()
        self.assertEqual(result.status_code,200,result.json)
        self.assertTrue(result.json['data']['submitted'])
        self.assertFalse(result.json['data']['admitted'])
        checks=self.client.get('/api/v1/verification/summary',headers=h).json['data']
        self.assertTrue(checks['checks']['verification_paused'])
        self.assertTrue(checks['checks']['signup_submitted'])
        self.assertFalse(checks['payment']['can_begin'])
        self.assertFalse(checks['status']['verified'])
        with patch.dict(os.environ,{'DHASHU_BGV_APP_ENABLED':'1'}):
            self_signup.reconcile(self.conn,uid)
            self.assertFalse(self_signup.state(self.conn,uid)['admitted'])
            self.assertEqual(submit().status_code,409)
        user=db.fetch_one(self.conn,'User',id=uid)
        self.assertEqual(user['journey_state'],'onboarding')
        self.assertNotEqual(user['bgv_status'],'verified')
        self.assertFalse(db.fetch_all(self.conn,'BillingPurchase'))
        self.assertFalse(db.fetch_all(self.conn,'BgvRequest'))

    def test_stats_age_floors_at_eighteen(self):
        uid,h=self.signup()
        body=self.stats()
        del body['name'],body['dob']
        def save(age):
            return self.client.put('/api/v1/signup/stats',headers=h,json={**body,'age':age})
        for age in (0,17,17.9,True,'18',121):
            self.assertEqual(save(age).status_code,400)
        self.assertFalse(self_signup.parts(self.conn,uid)[1].get('signup_stats_saved'))
        self.assertEqual(save(18).status_code,200)
        self.assertEqual(save(17).status_code,400)
        self.assertEqual(self_signup.parts(self.conn,uid)[1]['declared_age'],18)

    @patch.dict(os.environ,{'DHASHU_BGV_APP_ENABLED':'skip'})
    def test_skip_cannot_admit_known_minor_or_reuse_older_identity(self):
        import verified_identity
        uid,h=self.signup()
        user,stats=self_signup.parts(self.conn,uid)
        stats.update(signup_submitted=True,age=35,declared_age=35,identity_session_id='older')
        db.insert_row(self.conn,'User',{**user,'stats_json':json.dumps(stats),'bgv_status':'pending'})
        def evidence(sid,stamp,state,identity):
            db.insert_row(self.conn,'DigiLockerSession',{'id':sid,'user_id':uid,'environment':'preproduction',
                'state':state,'protected_result':self_signup.Protection().seal(identity),'consent_version':'synthetic',
                'created_at':stamp,'updated_at':stamp,'expires_at':'2099-01-01'})
        adult={'name':'Test','age':35,'adult':True,'dob':'1990-01-01','age_as_of':'2025-01-01'}
        evidence('older','2025-01-01','complete',adult)
        evidence('minor','2025-01-02','needs_review',{'adult':False,'age':17})
        for mode in ('1','0','skip'):
            with patch.dict(os.environ,{'DHASHU_BGV_APP_ENABLED':mode}):
                result=self.client.post('/api/v1/signup/complete',headers=h,json={})
                self.assertEqual(result.status_code,403,result.json)
                self.assertIn('18 or older',result.get_data(as_text=True))
        self_signup.reconcile(self.conn,uid)
        self.assertEqual(self_signup.parts(self.conn,uid)[0]['bgv_status'],'unverifiable')
        snapshot=self_signup.state(self.conn,uid)
        self.assertFalse(snapshot['admitted'])
        self.assertFalse(snapshot['identity_confirmed'])
        user,_=self_signup.parts(self.conn,uid)
        db.insert_row(self.conn,'User',{**user,'bgv_status':'skipped','journey_state':'dating'})
        evidence('minor','2025-01-02','reset',{'adult':False,'age':17})
        self_signup.reconcile(self.conn,uid)
        self.assertFalse(self_signup.state(self.conn,uid)['admitted'])
        evidence('newer','2025-01-03','complete',adult)
        self.assertFalse(verified_identity.underage_result(self.conn,uid))

    def test_confirmed_gender_survives_a_stale_signup_save(self):
        import verified_identity
        uid,h=self.signup()
        body={**self.stats(),'age':31}
        del body['dob'],body['name']
        self.assertEqual(self.client.put('/api/v1/signup/stats',headers=h,json=body).status_code,200)
        adult={'name':'Test','age':31,'adult':True,'dob':'1995-01-01','age_as_of':'2026-01-01','gender':'male'}
        with self_signup.auth_sessions.transaction(self.conn):
            db.insert_row(self.conn,'DigiLockerSession',{'id':'confirmed','user_id':uid,'environment':'preproduction',
                'state':'complete','protected_result':self_signup.Protection().seal(adult),'consent_version':'digilocker-screening-v4',
                'created_at':'2026-01-01','updated_at':'2026-01-01','expires_at':'2099-01-01'})
            verified_identity.apply(self.conn,uid,'confirmed',adult,'preproduction')
        result=self.client.put('/api/v1/signup/stats',headers=h,json=body).json['data']
        self.assertTrue(result['gender_confirmed'])
        self.assertEqual(result['values']['gender'],'male')
        self.assertEqual(self.client.get('/api/v1/profile/stats',headers=h).json['data']['details']['gender'],'male')
        self.assertEqual(self_signup.parts(self.conn,uid)[1]['declared_gender'],'female')

    def test_optional_greeting_shared_with_profile_and_preserved_on_older_clients(self):
        uid,h=self.signup()
        def save(**extra):
            return self.client.put('/api/v1/signup/stats',headers=h,json={**self.stats(),**extra})
        self.assertEqual(save(boundary='handshake').status_code,200)
        self.assertEqual(save().json['data']['values']['boundary'],'handshake')
        self.assertEqual(save(boundary='bad').status_code,400)
        self.assertEqual(self.client.get('/api/v1/profile/stats',headers=h).json['data']['boundary'],'handshake')
        self.assertEqual(save(boundary='').json['data']['values']['boundary'],'')

    def test_neighbourhood_catalogue_and_optional_signup_choices(self):
        import neighbourhood_catalog,launch_cities
        self.assertEqual(len(launch_cities.CITIES),11)
        self.assertEqual(set(neighbourhood_catalog.catalogue()),{c['name'] for c in launch_cities.CITIES})
        self.assertTrue(all(len(p)==(21 if city=='Bangalore' else 6) for city,p in neighbourhood_catalog.catalogue().items()))
        uid,h=self.signup();body=self.stats();body['fields']={}
        self.assertEqual(self.client.put('/api/v1/signup/stats',headers=h,json=body).status_code,200)
        body['fields']['neighbourhoods']=['indiranagar','koramangala','mg-road','whitefield','hsr-layout']
        response=self.client.put('/api/v1/signup/stats',headers=h,json=body)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual(response.json['data']['values']['neighbourhoods'],body['fields']['neighbourhoods'])
        six = body['fields']['neighbourhoods'] + ['jayanagar']
        body['fields']['neighbourhoods'] = ['Any']
        response = self.client.put('/api/v1/signup/stats', headers=h, json=body)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['data']['values']['neighbourhoods'], ['Any'])
        for picks in [['Any','indiranagar'],['saket'],['indiranagar']*2,six]:
            body['fields']['neighbourhoods']=picks
            self.assertEqual(self.client.put('/api/v1/signup/stats',headers=h,json=body).status_code,400)
        for key in ['dob','gender','city']:
            body=self.stats();body[key]=''
            self.assertEqual(self.client.put('/api/v1/signup/stats',headers=h,json=body).status_code,400,key)
        # Client answer 2: name is deprecated and never required (an old client may send it blank or null).
        for blank in ('', None):
            body=self.stats();body['name']=blank
            self.assertEqual(self.client.put('/api/v1/signup/stats',headers=h,json=body).status_code,200,blank)

    def test_failed_sms_does_not_claim_code_sent_or_create_account(self):
        with patch.object(auth_delivery,'start',side_effect=auth_delivery.DeliveryUnavailable('unavailable',http_status=403,provider_code=60203)):
            result=self.client.post('/api/v1/auth/signup/request',json={'channel':'phone','destination':'+919000000001'})
        self.assertEqual(result.status_code,503)
        self.assertEqual(result.json['error']['code'],'otp_delivery_failed')
        self.assertEqual(db.fetch_all(self.conn,'Account'),[])
        self.assertEqual(db.fetch_all(self.conn,'AuthChallenge'),[])

    def signup(self,phone='+919000000001'):
        r=self.client.post('/api/v1/auth/signup/request',json={'channel':'phone','destination':phone})
        self.assertEqual(r.status_code,202,r.json)
        r=self.client.post('/api/v1/auth/verify',json={'challenge_id':r.json['data']['challenge_id'],'code':'123456'})
        self.assertEqual(r.status_code,200,r.json)
        return r.json['data']['user_id'],{'Authorization':'Bearer '+r.json['data']['access_token']}
    def stats(self,city='Bangalore'):
        return {'name':'SYNTHETIC PERSON','dob':'1990-01-01','gender':'female','city':city,'fields':{'religion':onboarding.STAT_OPTIONS['religion'][:2],'employment_category':'Self-employed'},'health':{'disclosure':'undisclosed','categories':[],'note':'','consent':False}}
    def test_no_account_until_approved_otp_and_contact_resume_not_duplicate(self):
        r=self.client.post('/api/v1/auth/signup/request',json={'channel':'phone','destination':'+919000000001'})
        self.assertIsNone(db.fetch_one(self.conn,'Account',phone='+919000000001'))
        challenge=r.json['data']['challenge_id']
        with patch.object(auth_delivery,'check',return_value=False):self.assertEqual(self.client.post('/api/v1/auth/verify',json={'challenge_id':challenge,'code':'000000'}).status_code,401)
        self.assertIsNone(db.fetch_one(self.conn,'Account',phone='+919000000001'))
        response=self.client.post('/api/v1/auth/verify',json={'challenge_id':challenge,'code':'123456'})
        uid=response.json['data']['user_id']
        self.assertTrue(db.fetch_one(self.conn,'Account',user_id=uid)['verified_phone'])
        self.assertEqual(self.client.post('/api/v1/auth/verify',json={'challenge_id':challenge,'code':'123456'}).status_code,401)
        headers={'Authorization':'Bearer '+response.json['data']['access_token']}
        for path in ['/api/v1/profile','/api/v1/journey/status','/api/v1/signup/state']:
            self.assertEqual(self.client.get(path,headers=headers).status_code,200,path)
    def test_distinct_phone_accounts_and_repeat_signup_preserve_owner(self):
        import auth_sessions
        uid,h=self.signup('+919000000001')
        other,other_headers=self.signup('+919000000002')
        self.assertNotEqual(uid,other)
        self.assertEqual(self.client.get('/api/v1/profile',headers=h).json['data']['user_id'],uid)
        self.assertEqual(self.client.get('/api/v1/profile',headers=other_headers).json['data']['user_id'],other)
        with patch.object(auth_sessions,'throttle',return_value=True):
            # A second sign-up with the same number is blocked once the code is right; the same code then signs in.
            challenge=self.client.post('/api/v1/auth/signup/request',json={'channel':'phone','destination':'+919000000001'}).json['data']['challenge_id']
            verify=lambda:self.client.post('/api/v1/auth/verify',json={'challenge_id':challenge,'code':'123456'})
            blocked=verify()
            self.assertEqual((blocked.status_code,blocked.json['error']['code']),(409,'account_exists'))
            signed_in=verify()
        self.assertEqual(signed_in.status_code,200)
        again_headers={'Authorization':'Bearer '+signed_in.json['data']['access_token']}
        again=self.client.get('/api/v1/profile',headers=again_headers).json['data']['user_id']
        self.assertEqual(again,uid)
        self.assertEqual(self.client.get('/api/v1/profile',headers=again_headers).json['data']['user_id'],uid)
        self.assertEqual(len([a for a in db.fetch_all(self.conn,'Account') if a.get('phone')=='+919000000001']),1)

    def test_real_signup_never_displays_simulation_name(self):
        uid,h=self.signup()
        journey=self.client.get('/api/v1/journey/status',headers=h).json['data']
        self.assertEqual(journey['user']['display_name'],'Your profile')
        self.assertEqual(self.client.put('/api/v1/signup/stats',headers=h,json=self.stats()).status_code,200)
        journey=self.client.get('/api/v1/journey/status',headers=h).json['data']
        self.assertEqual(journey['user']['display_name'],self.stats()['name'])
        with app_module.app.test_request_context('/'):
            from unittest.mock import patch
            with patch.object(app_module,'get_db',return_value=self.conn):
                self.assertEqual(app_module.with_view_fields({'user_id':uid,'gender':'male','stats':{'signup_version':3}})['name'],'Member')

    def test_three_cities_only_auto_plan_and_saved_resume(self):
        for i,city in enumerate(['Bangalore','Delhi','Mumbai']):
            uid,h=self.signup('+91900000000'+str(i+1))
            r=self.client.put('/api/v1/profile/vision/template',headers=h,json={'schema_version':2,'template':'explore','pillars':{'Intimacy':['Emotional'],'Travel together':[]}})
            self.assertEqual(r.status_code,200,r.json)
            r=self.client.put('/api/v1/signup/stats',headers=h,json=self.stats(city))
            self.assertEqual(r.status_code,200,r.json)
            data=self.client.get('/api/v1/signup/state',headers=h).json['data']
            self.assertEqual(data['next_step'],2);self.assertEqual(data['values']['city'],city)
            reach=self.client.get('/api/v1/reach',headers=h)
            self.assertEqual(reach.status_code,200,reach.json)
            self.assertIn('counts',reach.json['data'])
            row=db.fetch_one(self.conn,'User',id=uid);self.assertTrue(row['active_bgv_case_id'])
            case=db.fetch_one(self.conn,'BgvCase',id=row['active_bgv_case_id'])
            self.assertEqual(case['city_code'],['BLR','DEL','BOM'][i])
            self.assertNotIn('SYNTHETIC PERSON',row['stats_json'])
            r=self.client.put('/api/v1/signup/stats',headers=h,json=self.stats('Chennai'))
            self.assertEqual(r.status_code,400,r.json)
            self.assertEqual(self.client.post('/api/v1/signup/complete',headers=h,json={}).status_code,409)
    def test_optional_claims_health_consent_and_religion_cap(self):
        uid,h=self.signup();body=self.stats()
        body['fields']['religion']=onboarding.STAT_OPTIONS['religion'][:3]
        self.assertEqual(self.client.put('/api/v1/signup/stats',headers=h,json=body).status_code,400)
        body=self.stats();body['health'].update(disclosure='shared',categories=['mobility'])
        self.assertEqual(self.client.put('/api/v1/signup/stats',headers=h,json=body).status_code,400)
        body['health']['consent']=True
        self.assertEqual(self.client.put('/api/v1/signup/stats',headers=h,json=body).status_code,200)
        self.assertTrue(json.loads(db.fetch_one(self.conn,'User',id=uid)['stats_json'])['health_shared']['consent'])
        self.assertEqual(self.client.get('/api/v1/signup/state').status_code,401)
        # Client answer 5: REACH filters follow the member's own Stats from signup on
        # (age: own age +/- 6; religion opens on their own answer); never removes one.
        stats=json.loads(db.fetch_one(self.conn,'User',id=uid)['stats_json'])
        adjustable=json.loads(db.fetch_one(self.conn,'User',id=uid)['preferences_json'])['adjustable']
        self.assertEqual(adjustable['distance_km'],[0,30])
        self.assertEqual(adjustable['age'],[stats['age']-6,stats['age']+6])
        self.assertEqual(set(adjustable)-{'distance_km','age'},{k for k in ('height_cm','weight_kg','waist_in','religion') if stats.get(k)})
    def _matching_evidence(self, submit=True):
        from bgv_app import Protection
        import verified_identity,auth_sessions
        uid,h=self.signup()
        self.client.put('/api/v1/profile/vision/template',headers=h,json={'schema_version':2,'template':'explore','pillars':{'Intimacy':['Emotional'],'Travel together':[]}})
        self.client.put('/api/v1/signup/stats',headers=h,json=self.stats())
        picks={name:'good' for name in onboarding.ACTIVITIES[:4]}
        self.client.put('/api/v1/profile/chemistry/activities',headers=h,json={'activities':picks})
        self.assertEqual(self.client.post('/api/v1/signup/complete',headers=h,json={}).status_code,409)
        user=db.fetch_one(self.conn,'User',id=uid)
        checks={r['check_definition_id']:r['id'] for r in db.fetch_all(self.conn,'BgvCaseCheck',case_id=user['active_bgv_case_id'])}
        sid=str(uuid.uuid4());identity={'name':'CONFIRMED SYNTHETIC NAME','dob':'1990-01-01','age':36,'age_as_of':'2026-11-05'}
        db.insert_row(self.conn,'DigiLockerSession',{'id':sid,'user_id':uid,'environment':'preproduction','state':'complete','case_check_id':checks['identity_details'],'protected_result':Protection().seal(identity),'consent_version':'synthetic','created_at':'2026-11-05','updated_at':'2026-11-05','expires_at':'2099-01-01'})
        with auth_sessions.transaction(self.conn):verified_identity.apply(self.conn,uid,sid,identity,'preproduction')
        if submit:
            r=self.client.post('/api/v1/signup/complete',headers=h,json={});self.assertEqual(r.status_code,200,r.json)
            self.assertFalse(r.json['data']['admitted'])
        db.insert_row(self.conn,'LivenessSession',{'id':uid,'flow_id':str(uuid.uuid4()),'state':'matched','digilocker_session_id':sid,'next_fetch_at':'2026-11-05','consent_version':'synthetic','consent_at':'2026-11-05','created_at':'2026-11-05','updated_at':'2026-11-05','capture_until':'2099-01-01','expires_at':'2099-01-01'})
        for operation,key in [('individual_result','criminal_court'),('fir_result','fir')]:
            db.insert_row(self.conn,'BgvRequest',{'id':str(uuid.uuid4()),'user_id':uid,'operation':operation,'environment':'preproduction','case_check_id':checks[key],'state':'verified','protected_input':Protection().seal({'synthetic':True}),'created_at':'2026-11-05','updated_at':'2026-11-05'})
        return uid,h

    @patch.dict(os.environ, {'DHASHU_AVATAR_ENABLED':'1'})
    def test_avatar_needed_on_explicit_submit_and_after_previously_submitted(self):
        import avatar_service
        from bgv_app import Protection
        uid,h=self._matching_evidence(False)
        def blocked():
            response=self.client.post('/api/v1/signup/complete',headers=h,json={})
            self.assertEqual(response.status_code,409,response.json)
            self.assertEqual(response.json['error']['code'],'avatar_required')
            self.assertFalse(self_signup.submit_if_ready(self.conn,uid))
        blocked()
        db.insert_row(self.conn,'AvatarJob',dict(id=uid,state='ready',
            protected_options=Protection().seal({'options':['sampleA','sampleB']}),
            created_at='2026-01-01',updated_at='2026-01-01',expires_at='2099-01-01'))
        blocked()
        user,stats=self_signup.parts(self.conn,uid)
        stats['signup_submitted']=True
        db.insert_row(self.conn,'User',{**user,'stats_json':json.dumps(stats)})
        self_signup.reconcile(self.conn,uid)
        self.assertNotEqual(db.fetch_one(self.conn,'User',id=uid)['bgv_status'],'verified')
        avatar_service.accept(self.conn,uid,0)
        self.assertEqual(db.fetch_one(self.conn,'User',id=uid)['bgv_status'],'verified')

    def test_web_verification_cannot_promote_incomplete_basics(self):
        import bgv
        uid,_=self.signup()
        with app_module.app.test_request_context('/verify'):
            app_module._save_verification(uid,{k:bgv.VERIFIED for k in bgv.FIELD_KEYS})
        user=db.fetch_one(self.conn,'User',id=uid)
        self.assertEqual((user['bgv_status'],user['journey_state']),('declared','onboarding'))

    def test_review_stats_returns_owner_basics_and_audits_registered_profiles(self):
        import profile_basics_audit
        uid,h=self.signup()
        before=profile_basics_audit.counts(self.conn)
        self.assertGreaterEqual(before['incomplete_drafts'],1)
        body=self.stats('Bengaluru')
        body.pop('name')
        body.pop('dob')
        body.update(age=23, fields={})
        response=self.client.put('/api/v1/signup/stats',headers=h,json=body)
        self.assertEqual(response.status_code,200,response.json)
        profile=self.client.get('/api/v1/profile',headers=h).json['data']
        stats=self.client.get('/api/v1/profile/stats',headers=h).json['data']
        self.assertEqual(stats['details']['gender'],profile['gender'])
        self.assertEqual(stats['details']['city'],profile['city'])
        self.assertEqual((profile['gender'],profile['city']),('female','Bangalore'))
        self.assertEqual(next(r['value'] for r in stats['rows'] if r['key']=='age'),23)
        after=profile_basics_audit.counts(self.conn)
        for k in ('age','gender','city','incomplete','incomplete_drafts'):
            self.assertEqual(before[k]-after[k],1)
        self.assertEqual(before['registered'],after['registered'])

    def test_saved_flag_cannot_replace_basics_at_submission_or_approval(self):
        uid,h=self._matching_evidence(False)
        user,valid=self_signup.parts(self.conn,uid)
        self.assertTrue(self_signup.ready_to_submit(self.conn,uid))
        for field,bad in [('age',17),('gender',''),('city',None),('city','Chennai')]:
            with self.subTest(field=field,bad=bad):
                stats={**valid,field:bad}
                db.insert_row(self.conn,'User',{**user,'stats_json':json.dumps(stats)})
                self.conn.commit()
                self.assertFalse(self_signup.submit_if_ready(self.conn,uid))
                self.assertEqual(self_signup.state(self.conn,uid)['next_step'],1)
                r=self.client.post('/api/v1/signup/complete',headers=h,json={})
                self.assertEqual(r.status_code,409,r.json)
                self.assertEqual(r.json['error']['code'],'signup_incomplete')
                stats['signup_submitted']=True
                db.insert_row(self.conn,'User',{**user,'stats_json':json.dumps(stats),'bgv_status':'pending'})
                self_signup.reconcile(self.conn,uid)
                self.assertEqual(db.fetch_one(self.conn,'User',id=uid)['bgv_status'],'pending')
        db.insert_row(self.conn,'User',{**user,'stats_json':json.dumps({**valid,'signup_submitted':True}),'bgv_status':'pending'})
        self_signup.reconcile(self.conn,uid)
        self.assertEqual(db.fetch_one(self.conn,'User',id=uid)['bgv_status'],'verified')

    def test_matching_admission_requires_current_bound_evidence_not_otp_or_claims(self):
        uid,h=self._matching_evidence()
        r=self.client.get('/api/v1/signup/state',headers=h)
        self.assertTrue(r.json['data']['admitted'],r.json)
        user=db.fetch_one(self.conn,'User',id=uid)
        self.assertEqual((user['journey_state'],user['bgv_status']),('dating','verified'))
