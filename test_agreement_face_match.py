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

    def portrait(self,uid,env='preproduction',expiry='2099-01-01',sid='reference'):
        db.insert_row(self.conn,'DigiLockerSession',dict(id=sid+uid,user_id=uid,environment=env,state='complete',
            consent_version='digilocker-screening-v3',created_at=identity_capture.stamp(),updated_at=identity_capture.stamp(),
            expires_at='2099-01-01',protected_photo=Protection().seal(dict(image_base64=base64.b64encode(b'portrait').decode(),
            mime_type='image/jpeg',image_expires_at=expiry))))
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
        with patch.dict(os.environ,DHASHU_SIMULATED_CLOCK='false', RAILWAY_ENVIRONMENT='production'):
            self.assertIsNone(match.environment())
            with patch.dict(os.environ,SIGNZY_ENV='production',SIGNZY_PRODUCTION_ENABLED='1',SIGNZY_PRODUCTION_API_KEY='synthetic'):
                self.assertIsNone(match.environment())
                with patch.dict(os.environ,DHASHU_AGREEMENT_SIGNZY_LIVE='1'):
                    self.assertEqual(match.state(self.conn,'owner',self.pid)['state'],'missing_reference')
                    self.portrait('owner',env='production',sid='live')
                    self.payload=self.consent('owner')
                    self.assertEqual(self.submit().status_code,200)
                    self.run_job(True)
                    self.assertEqual(match.method(self.conn,'owner',self.pid),'signzy_face_match')
                    self.assertEqual(self.step().json['data']['step'],'done')
