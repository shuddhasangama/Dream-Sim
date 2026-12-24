import base64
import io
import json
import os
from unittest.mock import patch
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from PIL import Image

import agreement_face_match as match
import ceremony
import db
import identity_capture
import provider_jobs
import test_booking_coordination as fixture
from bgv_app import Protection
from test_segment_efg_routes import RouteTestCase


class AgreementMatchTests(RouteTestCase):
    request = fixture.BookingTests.request
    align = fixture.BookingTests.align
    choose = fixture.BookingTests.choose
    view = fixture.BookingTests.view
    prepare = fixture.BookingTests.prepare
    confirm = fixture.BookingTests.confirm

    def setUp(self):
        super().setUp()
        import auth_sessions
        from test_segment_efg_routes import app_module
        for p in (patch.dict(app_module.app.config, AUTH_ENABLED=True),
                  patch.dict(os.environ, DHASHU_BOOKING_COORDINATION_ENABLED='1',
                    DHASHU_FACE_MATCH_ENABLED='1',SIGNZY_ENV='preproduction',SIGNZY_TEST_API_KEY='synthetic',
                    SIGNZY_RECEIPT_ENCRYPTION_KEY=Fernet.generate_key().decode(),
                    DHASHU_IDENTITY_CAPTURE_ENABLED='1', DHASHU_IDENTITY_TEST_AUTO_APPROVE='0',
                    DHASHU_IDENTITY_ENCRYPTION_KEY=Fernet.generate_key().decode())):
            p.start()
            self.addCleanup(p.stop)
        self.headers={}
        for uid in ('owner','partner','stranger'):
            self.make_user(uid)
            db.insert_row(self.conn,'Account',dict(id=uid,user_id=uid,email=uid+'@test.example',
                auth_enabled=1,verification_required=1,verified_email=1,created_at='test'))
            self.headers[uid]={'Authorization':'Bearer '+auth_sessions.issue(self.conn,uid)['access_token']}
        self.set_clock()
        self.make_lockin('owner','partner')
        self.base='/lock-ins/lock-1'
        self.slot={'day':'Sat','meal_slot':'dinner'}
        self.prepare()
        self.pid=self.confirm().json['data']['id']
        self.path='/date-plans/'+self.pid+'/agreement'
        self.sign('owner')
        self.photo('owner')
        self.portrait('owner')
        self.payload=self.consent('owner')

    def sign(self, uid):
        for body in ({'step':'playbook'},{'step':'sign','signed_name':uid,'acks':list(ceremony.ack_keys(ceremony.DATE_AGREEMENT))}):
            r=self.request(self.path+'/steps', uid=uid, method='POST',body=body)
            self.assertEqual(r.status_code,200,r.json)

    def photo(self,uid):
        out=io.BytesIO()
        Image.new('RGB',(320,400),'blue').save(out,'JPEG')
        r=self.request('/identity-capture', uid=uid,method='POST',body={'image':'data:image/jpeg;base64,'+base64.b64encode(out.getvalue()).decode(),
            'consent':True,'consent_version':identity_capture.CONSENT_VERSION})
        self.assertEqual(r.status_code,200,r.json)

    def portrait(self,uid,env='preproduction',expiry='2099-01-01',sid='reference',url=None):
        db.insert_row(self.conn,'DigiLockerSession',dict(id=sid+uid,user_id=uid,environment=env,state='complete',
            consent_version='digilocker-screening-v3',created_at=identity_capture.stamp(),updated_at=identity_capture.stamp(),
            expires_at='2099-01-01',protected_photo=Protection().seal(dict(image_base64=base64.b64encode(b'portrait').decode(),
            mime_type='image/jpeg',image_expires_at=expiry,url=url))))
        self.conn.commit()

    def consent(self,uid):
        data=self.request(self.path, uid=uid).json['data']['identity']['agreement_match']
        self.assertEqual(data['state'],'ready',data)
        return dict(consent=True,consent_version=data['consent_version'],reference=data['reference'])

    def submit(self,uid='owner',**kw):
        return self.request(self.path+'/face-match',uid=uid,method='POST',body={**self.payload,**kw})

    def step(self,uid='owner'):
        return self.request(self.path+'/steps',uid=uid,method='POST',body={'step':'face'})

    def run_job(self,result,callback=None):
        seen=[]
        def execute(client,op,inputs,**kwargs):
            seen.append(op)
            self.assertTrue(kwargs['consent_confirmed'])
            self.assertEqual(inputs['threshold'],.5)
            urls=[urlsplit(inputs[n]).path for n in ('firstImage','secondImage')]
            self.assertTrue(self.client.get(urls[0]).data.startswith(b'\xff\xd8'))
            self.assertEqual(self.client.get(urls[1]).data,b'portrait')
            self.assertEqual(self.client.get(urls[1].replace('/agreement-image/','/sandbox/face-image/')).status_code,404)
            if callback:
                callback()
                self.assertEqual(self.client.get(urls[0]).status_code,404)
            if isinstance(result, Exception):
                raise result
            return {'http_status':200,'face_match_passed':result,'receipt_id':'fixture'}
        with patch.object(match.Client,'execute',execute),patch.object(match.face_match_service,'face_image_origin',return_value='https://test.example'):
            self.assertTrue(provider_jobs.work_one(self.conn,[match.KIND]))
            self.assertFalse(provider_jobs.work_one(self.conn,[match.KIND]))
        self.assertEqual(seen,['face_match'])
        self.assertTrue(all(l['revoked'] and not l['protected_images'] for l in db.fetch_all(self.conn,'FaceImageLease')))

    def test_two_members_independent_consent_and_completion(self):
        self.assertEqual(self.submit(consent=False).status_code,409)
        self.assertEqual(self.submit('stranger').status_code,404)
        self.assertEqual(self.submit('partner').status_code,409)
        self.assertEqual(self.submit(reference='stale').status_code,409)
        self.assertFalse(db.fetch_all(self.conn,'ProviderJob',kind=match.KIND))
        for uid in ('owner','partner'):
            if uid=='partner':
                self.sign(uid)
                self.photo(uid)
                self.portrait(uid)
                self.assertEqual(self.submit(uid).status_code,409)
                self.payload=self.consent(uid)
            self.assertEqual(self.submit(uid).status_code,200)
            self.assertEqual(self.submit(uid).status_code,200)
            self.assertEqual(self.step(uid).status_code,409)
            self.run_job(True)
            self.assertIsNone(match.method(self.conn,uid,'another-plan'))
            self.assertFalse(identity_capture.verified(self.conn,uid))
            r=self.step(uid)
            self.assertEqual(r.json['data']['step'],'done',r.json)
            self.assertEqual(r.json['data']['identity']['agreement_identity_method'],'signzy_sandbox_face_match')
        self.assertEqual(db.fetch_one(self.conn,'DatePlan',id=self.pid)['status'],'confirmed')

    def test_mismatch(self):
        self.submit()
        self.run_job(False)
        self.assertEqual(match.state(self.conn,'owner',self.pid)['state'],'mismatch')
        self.assertEqual(self.step().status_code,409)

    def hosted(self):
        import liveness_secure_service as live
        from test_liveness_secure_service import FakeClient
        client = FakeClient(match.Config.from_env())
        client.calls = []
        for p in (patch.dict(os.environ, DHASHU_LIVENESS_SECURE_ENABLED='1'),
                  patch.object(live, 'inline_client', return_value=client),
                  patch.object(live, 'return_url', return_value={'redirectUrl':'https://test.example/public/signzy/liveness/return/'+'a'*32})):
            p.start()
            self.addCleanup(p.stop)
        self.live_path = self.path+'/liveness'
        return client

    def live_post(self, suffix='', uid='owner', **body):
        return self.request(self.live_path+suffix, uid=uid, method='POST', body=body)

    def live_consent(self, uid='owner'):
        self.portrait(uid,env=match.environment(),sid='live',url='https://persist.signzy.tech/api/files/test/download/aadhaar.jpg')
        info = self.request(self.path, uid=uid).json['data']['identity']['live_check']
        self.assertTrue(info['can_request'])
        return dict(consent=True,consent_version=info['consent_version'])

    def test_relationship_face_and_private_review(self):
        self.hosted()
        self.conn.execute('UPDATE LockIn SET dates_completed=2')
        self.conn.commit()
        path = self.base+'/agreements/relationship_entry'
        self.live_path = path+'/liveness'
        def send(url, uid='owner', **body):
            return self.request(url, uid=uid, method='POST', body=body)
        def gate(action, uid='owner', **body):
            r = send(self.base+'/gate/'+action, uid, **body)
            self.assertEqual(r.status_code, 200, r.json.get('error'))
        gate('raise')
        gate('ask', round=1, question_keys=['exclusivity_check'], custom_question='What matters?')
        user_view = self.request(self.base+'/gate').json['data']
        custom = next(q['key'] for q in user_view['asked'] if q['key'].startswith('custom_'))
        for uid in ('owner','partner'):
            gate('answer',uid,round=1,question_key='exclusivity_check',value='exclusive',share_with_partner=True)
            gate('answer',uid,round=1,question_key=custom,value='private-'+uid)
        self.set_clock(day='Wed',hour=12)
        for uid in ('owner','partner'):
            gate('confirm',uid,round=1)
        payload = dict(consent=True,consent_version='relationship-entry-liveness-v1'+('-production' if match.environment()=='production' else ''))
        self.assertEqual(self.live_post(**payload).status_code,409)
        self.assertEqual(self.live_post(uid='stranger',**payload).status_code,404)
        for uid in ('owner','partner'):
            self.portrait(uid,env=match.environment(),sid='entry'+uid,url='https://persist.signzy.tech/api/files/test/download/aadhaar.jpg')
            review = self.request(path,uid=uid).json['data']
            signed_page = send(path+'/steps',uid,step='playbook').json['data']
            self.assertEqual(review['conversation'], signed_page['conversation'])
            self.assertEqual({q['partner'] for q in review['conversation']},{'exclusive',None})
            self.assertNotIn('private-'+('owner' if uid=='partner' else 'partner'),json.dumps(signed_page))
            signed = send(path+'/steps',uid,step='sign',signed_name=uid,acks=list(ceremony.ack_keys(ceremony.RELATIONSHIP_ENTRY)))
            self.assertEqual(signed.status_code,200,signed.json.get('error'))
            data = signed.json['data']
            self.assertEqual(data['step'],'face')
            self.assertIn('relationship entry agreement',data['identity']['live_check']['consent_text'])
            self.assertEqual(send(path+'/steps',uid,step='face').status_code,409)
            self.assertEqual(self.live_post(uid=uid, consent=True,consent_version='agreement-liveness-v1').status_code,409)
            with patch('billing_service.fee_satisfied',return_value=False):
                self.assertEqual(self.live_post(uid=uid,**payload).status_code,402)
            sid=self.live_post(uid=uid,**payload).json['data']['session_id']
            self.assertEqual(self.live_post('/complete',uid,session_id=sid).json['data']['state'],'matched')
            self.assertFalse(identity_capture.verified(self.conn,uid))
            self.assertEqual(send(path+'/steps',uid,step='face').json['data']['step'],'done')
            self.assertEqual(self.request(path,uid=uid).json['data']['document_sha256'],review['document_sha256'])
        row=db.fetch_one(self.conn,'StageGate',pair_id='lock-1')
        self.assertTrue(all(row[k] for k in ('consent_a','consent_b','biometric_a','biometric_b')))

    def test_guru_contact_check_is_separate_from_date_and_requires_continue(self):
        self.hosted()
        path = self.base+'/agreements/contact_share'
        self.live_path = path+'/liveness'
        payload = dict(consent=True,consent_version='contact-liveness-v1'+('-production' if match.environment()=='production' else ''))
        self.assertEqual(self.live_post(**payload).status_code,409)
        self.make_plan('lock-1',plan_id='prior',status='completed')
        db.insert_row(self.conn,'DateResolution',dict(id='prior',dateplan_id='prior',kind='keep_dating',created_at='test'))
        self.conn.execute('UPDATE LockIn SET dates_completed=1')
        self.conn.commit()
        self.portrait('owner',env=match.environment(),sid='latest',url='https://persist.signzy.tech/api/files/test/download/aadhaar.jpg')
        def step(**body):
            return self.request(path+'/steps',uid='owner',method='POST',body=body)
        self.assertEqual(step(step='playbook').status_code,200)
        signed=step(step='sign',signed_name='owner',acks=list(ceremony.ack_keys(ceremony.CONTACT_SHARE)))
        self.assertEqual(signed.json['data']['identity']['live_check']['consent_version'],payload['consent_version'])
        self.assertEqual(self.live_post(consent=True,consent_version='agreement-liveness-v1').status_code,409)
        self.assertEqual(step(step='face').status_code,409)
        sid=self.live_post(**payload).json['data']['session_id']
        self.assertEqual(self.live_post('/complete',session_id=sid).json['data']['state'],'matched')
        self.assertEqual(step(step='face').json['data']['step'],'done')
        self.assertEqual(self.step('owner').status_code,409)

    def test_live_agreement_without_camera_upload_is_separate_from_signup(self):
        client = self.hosted()
        identity_capture.remove(self.conn,'owner')
        self.assertEqual(self.live_post(consent=True,consent_version='wrong').status_code,409)
        self.assertEqual(self.live_post(consent=True,consent_version='agreement-liveness-v1').status_code,409)
        payload = self.live_consent()
        self.assertEqual(self.live_post(uid='stranger',**payload).status_code,404)
        self.assertEqual(self.live_post(uid='partner',**payload).status_code,409)
        self.assertEqual(self.live_post(**{**payload,'consent':False}).status_code,409)
        for uid in ('owner','partner'):
            if uid == 'partner':
                self.sign(uid)
                payload = self.live_consent(uid)
            first = self.live_post(uid=uid,**payload).json['data']
            self.assertEqual(first['state'],'awaiting_capture',first)
            sid = first['session_id']
            self.assertEqual(self.live_post(uid=uid,**payload).json['data']['session_id'],sid)
            self.assertEqual(self.live_post('/complete',uid,session_id='wrong').status_code,404)
            self.assertEqual(self.step(uid).status_code,409)
            for _ in range(2):
                self.assertEqual(self.live_post('/complete',uid,session_id=sid).json['data']['state'],'matched')
            self.assertEqual(self.step(uid).json['data']['step'],'done')
            self.assertFalse(identity_capture.verified(self.conn,uid))
            self.assertIsNone(db.fetch_one(self.conn,'LivenessSession',id=uid))
        self.assertEqual(client.calls,['liveness_secure_create','liveness_secure_data']*2)
        self.assertEqual(db.fetch_one(self.conn,'DatePlan',id=self.pid)['status'],'confirmed')
        link = self.client.get('/public/signzy/agreement/return/'+'a'*32,headers={'User-Agent':'Android'})
        self.assertIn('intent://agreement/face',link.location)
        self.assertIn('package=com.dhashu.app;',link.location)
        ios = self.client.get('/public/signzy/agreement/return/'+'a'*32,headers={'User-Agent':'iPhone'})
        self.assertIn(b'dhashu://agreement/face', ios.data)

    def test_live_retry_fresh_consent_and_wrong_provider_session(self):
        client = self.hosted()
        payload = self.live_consent()
        first = self.live_post(**payload).json['data']
        client.fail_match = True
        self.assertEqual(self.live_post('/complete',session_id=first['session_id']).json['data']['state'],'not_matched')
        self.assertEqual(self.step().status_code,409)
        self.assertEqual(self.live_post('/retry',tips_read=False,**payload).status_code,400)
        second = self.live_post('/retry',tips_read=True,**payload).json['data']
        self.assertNotEqual(first['session_id'],second['session_id'])
        self.assertEqual(self.live_post('/complete',session_id=first['session_id']).status_code,404)
        client.fail_match = False
        client.mismatch = True
        self.assertEqual(self.live_post('/complete',session_id=second['session_id']).json['data']['state'],'unknown')
        self.assertEqual(self.step().status_code,409)

    def test_live_cancel_and_expired_reference(self):
        client = self.hosted()
        payload = self.live_consent()
        first = self.live_post(**payload).json['data']
        client.pending = True
        for _ in range(2):
            self.assertEqual(self.live_post('/complete',session_id=first['session_id']).json['data']['state'],'pending')
        self.assertEqual(len(client.calls),2)
        self.assertEqual(self.step().status_code,409)
        self.portrait('owner',expiry='2000-01-01',sid='expired')
        self.assertEqual(self.live_post('/complete',session_id=first['session_id']).status_code,409)
        self.assertEqual(self.step().status_code,409)

    def test_signzy_http_contract(self):
        self.assertEqual(self.submit().status_code,200)
        response=io.BytesIO(json.dumps({'status':200,'result':{
            'verified':True,'matchPercentage':'95%','maskDetections':[]}}).encode())
        response.code=200
        with patch('signzy.client.urllib.request.build_opener') as opener, patch.object(
                match.face_match_service,'face_image_origin',return_value='https://test.example'):
            opener.return_value.open.return_value=response
            self.assertTrue(provider_jobs.work_one(self.conn,[match.KIND]))
            opener.return_value.open.assert_called_once()
            req=opener.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url,'https://api-preproduction.signzy.app/api/v3/face/match')
            self.assertEqual(req.method,'POST')
            body=json.loads(req.data)
            self.assertTrue(body['firstImage'].endswith('/selfie'))
            self.assertTrue(body['secondImage'].endswith('/aadhaar'))
            self.assertEqual(self.client.get(urlsplit(body['firstImage']).path).status_code,404)
        self.assertEqual(self.step().json['data']['step'],'done')

    def test_timeout_not_replayed(self):
        self.submit()
        self.run_job(TimeoutError())
        self.assertEqual(match.state(self.conn,'owner',self.pid)['state'],'review')
        self.assertEqual(self.submit().status_code,409)
        self.assertEqual(self.step().status_code,409)

    def test_delete_in_flight(self):
        self.submit()
        self.run_job(True,lambda:identity_capture.remove(self.conn,'owner'))
        self.assertEqual(self.step().status_code,409)

    def test_expired_or_changed_reference(self):
        self.portrait('owner',expiry='2000-01-01',sid='second')
        self.assertEqual(match.state(self.conn,'owner',self.pid)['state'],'missing_reference')
        self.assertEqual(self.submit().status_code,409)
        self.portrait('owner',sid='third')
        self.assertEqual(self.submit().status_code,409)

    def test_real_clock_live_requires_explicit_configuration_and_own_live_reference(self):
        # Keep the real-clock adapter in the fixture's signing window, before Friday expiry.
        from clock import SimulationClock
        with patch('clock.real_time_clock',return_value=SimulationClock.at(1,'Thu',19)), \
                patch.dict(os.environ,DHASHU_SIMULATED_CLOCK='false', RAILWAY_ENVIRONMENT='production'):
            self.assertIsNone(match.environment())
            with patch.dict(os.environ,SIGNZY_ENV='production',SIGNZY_PRODUCTION_ENABLED='1',SIGNZY_PRODUCTION_API_KEY='synthetic'):
                self.assertIsNone(match.environment())
                with patch.dict(os.environ,DHASHU_AGREEMENT_SIGNZY_LIVE='1'):
                    self.assertEqual(match.state(self.conn,'owner',self.pid)['state'],'missing_reference')
                    self.portrait('owner',env='production',sid='live')
                    # An authorised still-photo result alone can no longer sign a production agreement.
                    check=match.state(self.conn,'owner',self.pid)
                    self.assertEqual(check['state'],'ready')
                    self.payload=dict(consent=True,consent_version=check['consent_version'],reference=check['reference'])
                    self.assertEqual(self.submit().status_code,200)
                    self.run_job(True)
                    self.assertEqual(match.method(self.conn,'owner',self.pid),'signzy_face_match')
                    self.assertEqual(self.step().status_code,409)
                    view=self.request(self.path,uid='owner').json['data']['identity']
                    self.assertFalse(view['live_check']['enabled'])
                    self.assertFalse(view['can_complete'])
