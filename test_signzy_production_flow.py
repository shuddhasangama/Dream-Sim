"""Synthetic full-production configuration. No provider traffic or member data."""
import os
import json
from unittest.mock import patch
import unittest

import bgv_app
import bgv_bundle
import db
import digilocker_signup
import liveness_secure_service as live
import signup_markets
import test_agreement_face_match as agreement
import test_bgv_bundle as bundle
import test_liveness_secure_service as hosted
from api_contract import ApiError
from signzy import runtime

PRODUCTION = dict(SIGNZY_ENV='production', SIGNZY_PRODUCTION_ENABLED='1',
    SIGNZY_PRODUCTION_API_KEY='synthetic', DHASHU_BGV_APP_ENABLED='1', DHASHU_BGV_POLICY_ENABLED='1',
    DHASHU_AGREEMENT_SIGNZY_LIVE='1', DHASHU_FACE_MATCH_ENABLED='1', DHASHU_IDENTITY_CAPTURE_ENABLED='1',
    DHASHU_LIVENESS_SECURE_ENABLED='1', DHASHU_DIGILOCKER_ENABLED='1', DHASHU_EMPLOYMENT_CHECK_ENABLED='0',
    SIGNZY_DIGILOCKER_CALLBACK_BASE='https://example.com/public/signzy/digilocker/callback',
    SIGNZY_DIGILOCKER_RETURN_URL='https://example.com/public/digilocker/return')


class ProductionTests(unittest.TestCase):
    def fixture(self, cls):
        case = cls()
        self.addCleanup(case.doCleanups)
        case.setUp()
        self.addCleanup(case.tearDown)
        env = patch.dict(os.environ, PRODUCTION)
        env.start()
        self.addCleanup(env.stop)
        return case

    def test_signup_camera_and_return(self):
        case = self.fixture(hosted.HostedLivenessTests)
        self.assertFalse(live.view(case.conn,'owner')['reference_ready'])
        case.conn.execute("UPDATE DigiLockerSession SET environment='production'")
        case.conn.commit()
        view = live.view(case.conn, 'owner')
        self.assertFalse(view['sandbox'])
        self.assertNotIn('sandbox',view['consent_text'])
        with self.assertRaises(ApiError):
            live.queue_create(case.conn,'owner',dict(consent=True,consent_version=live.VERSION))
        live.queue_create(case.conn,'owner',dict(consent=True,consent_version=view['consent_version']))
        with patch.object(live,'return_url',return_value={'redirectUrl':'https://example.com/public/signzy/liveness/return/test'}):
            self.assertTrue(live.work_one(case.conn,hosted.FakeClient))
        view = live.view(case.conn,'owner')
        self.assertTrue(view['capture_url'].startswith('https://liveliness.signzy.app/'))
        live.queue_get(case.conn,'owner',view['session_id'])
        self.assertTrue(live.work_one(case.conn,hosted.FakeClient,lambda url:case.photo))
        self.assertEqual(live.view(case.conn,'owner')['state'],'matched')
        with patch.dict(os.environ,SIGNZY_ENV='preproduction'):
            self.assertIsNone(live.row(case.conn,'owner'))
            self.assertIsNone(live.selfie(case.conn,'owner'))

    def test_no_sandbox_work_or_half_enabled_configuration(self):
        case = self.fixture(hosted.HostedLivenessTests)
        with patch.dict(os.environ,SIGNZY_ENV='preproduction'):
            live.queue_create(case.conn,'owner',dict(consent=True,consent_version=live.VERSION))
        # Even an overdue sandbox session must stay untouched by the live worker.
        case.conn.execute("UPDATE LivenessSession SET capture_until='2000-01-01'")
        case.conn.commit()
        self.assertFalse(live.work_one(case.conn,hosted.FakeClient))
        self.assertEqual(hosted.FakeClient.calls,[])
        self.assertEqual(db.fetch_one(case.conn,'LivenessSession',id='owner')['state'],'queued_create')
        self.assertEqual(runtime.effective_status('verified',{'identity_environment':'preproduction'}),'declared')
        with patch.dict(os.environ,DHASHU_AGREEMENT_SIGNZY_LIVE='0'):
            self.assertFalse(live.enabled())
            with self.assertRaises(ApiError):
                bgv_app.config()
            with self.assertRaises(ApiError):
                digilocker_signup.configuration('owner')
        with self.assertRaises(ValueError):
            live.capture_session({'provider_response':{'json':dict(token='test',consumerId='user',videoUrl='https://liveliness-preproduction.signzy.app/x')}})

    def test_production_policy_digilocker_and_background_processing(self):
        case = self.fixture(bundle.BundleTests)
        c = case.conn
        c.execute("UPDATE User SET stats_json=?", (json.dumps({'city':'Bangalore','age':32,'gender':'female'}),))
        c.commit()
        with patch.dict(os.environ,SIGNZY_ENV='preproduction'):
            self.assertTrue(runtime.active())
        cid = signup_markets.ensure(c,'u1')
        self.assertEqual(db.fetch_one(c,'BgvCase',id=cid)['environment'],'production')
        with patch.dict(os.environ,SIGNZY_ENV='preproduction'):
            with self.assertRaises(ApiError):
                signup_markets.ensure(c,'u1')
        self.assertEqual(digilocker_signup.configuration('u1').environment,'production')
        import io
        def respond(req, **kwargs):
            self.assertTrue(req.full_url.startswith('https://api.signzy.app/api/v3/digilocker-v2/'))
            self.assertEqual(req.get_header('Authorization'),'synthetic')
            if req.full_url.endswith('/createUrl'):
                self.assertEqual(json.loads(req.data)['successRedirectUrl'],PRODUCTION['SIGNZY_DIGILOCKER_RETURN_URL'])
                result={'requestId':'request_12345678','url':'https://api.digitallocker.gov.in/public/oauth2/1/authorize'}
            else:
                self.assertTrue(req.full_url.endswith('/geteAadhaar'))
                result={'name':'SYNTHETIC PERSON','dob':'01/01/1995','address':'Synthetic address',
                        'photo':'https://persist.signzy.tech/api/files/test/download/aadhaar.jpg'}
            response=io.BytesIO(json.dumps({'result':result}).encode())
            response.code=200
            return response
        with patch('urllib.request.build_opener') as opener, patch('digilocker_photo_cache.cache',return_value=False):
            opener.return_value.open.side_effect=respond
            digilocker_signup.create(c,'u1',dict(consent=True,consent_version=digilocker_signup.BASICS_VERSION,request_id=case.sid))
            digilocker_signup.complete(c,'u1',case.sid,dict(consent_completed=True))
            self.assertEqual(opener.return_value.open.call_count,2)
            called=[]
            def execute(client,op,values,**kwargs):
                self.assertEqual(client.config.environment,'production')
                called.append(op)
                return case.execute(op,values,**kwargs)
            with patch.object(bgv_app.Client,'execute',execute):
                for _ in range(10):
                    bgv_bundle.schedule(c)
                    bgv_app.work_one(c)
        self.assertCountEqual(called,['individual_search','individual_result','fir_search','fir_result','digilocker_details'])
        self.assertEqual({r['environment'] for r in db.fetch_all(c,'BgvRequest')},{'production'})

    def test_date(self):
        case=self.fixture(agreement.AgreementMatchTests)
        case.test_live_agreement_without_camera_upload_is_separate_from_signup()
        self.assertEqual(case.request(case.path,uid='owner').json['data']['identity']['agreement_identity_method'],'signzy_liveness')

    def test_contact(self):
        self.fixture(agreement.AgreementMatchTests).test_guru_contact_check_is_separate_from_date_and_requires_continue()

    def test_relationship(self):
        self.fixture(agreement.AgreementMatchTests).test_relationship_face_and_private_review()

    def test_explicit_production_ack_only(self):
        from flask import Flask
        import signzy_digilocker_callback
        app=Flask(__name__)
        signzy_digilocker_callback.register(app)
        with patch.dict(os.environ,PRODUCTION):
            response=app.test_client().post('/public/signzy/digilocker/callback/'+'a'*32,json={'verified':True})
            self.assertEqual(response.json,{'received':True})
