"""Railway switches and paused worker. No calls to external providers."""
import os
from unittest import TestCase
from unittest.mock import patch

import bgv_app
import bgv_worker
import billing_service
import digilocker_signup
import face_match_service
import launch_controls
import liveness_secure_service
import pay_service
import verification_payment
from api_contract import ApiError
from test_segment_efg_routes import RouteTestCase


class CheckoutControls(TestCase):
    def test_unset_keeps_legacy_signup_without_enabling_screening(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertTrue(launch_controls.bgv_enabled())
            self.assertFalse(launch_controls.bgv_app_configured())
            with self.assertRaises(ApiError):
                bgv_app.config()

    @patch.dict(os.environ, {'DHASHU_BGV_APP_ENABLED': '0'})
    def test_worker_can_start_while_screening_is_paused(self):
        with patch.object(bgv_app, 'config') as config, patch.object(bgv_worker, 'bgv_step') as step:
            bgv_worker.run(once=True)
            config.assert_not_called()
            step.assert_called_once_with(once=True)

    @patch.dict(os.environ, {'DHASHU_PAYMENTS_ENABLED':'0','DHASHU_BGV_APP_ENABLED':'1','DHASHU_BILLING_MODE':'live'})
    def test_pause_all_checkout_entry_points(self):
        self.assertTrue(launch_controls.bgv_enabled())
        for call in [lambda: pay_service.create_order(None,'u','guru'),
                     lambda: billing_service.quote(None,'u','guru',None,'web'),
                     lambda: verification_payment.start(None,'u')]:
            with self.assertRaises(ApiError) as error:
                call()
            self.assertEqual(error.exception.code,'checkout_paused')
        with patch.object(billing_service,'get',return_value={'product':'verification'}):
            with self.assertRaises(ApiError):
                billing_service.checkout(None,'u','p')

    @patch.dict(os.environ, {'DHASHU_BGV_APP_ENABLED':'0','DHASHU_PAYMENTS_ENABLED':'1',
                             'DHASHU_LIVENESS_SECURE_ENABLED':'1','DHASHU_FACE_MATCH_ENABLED':'1'})
    def test_pause_checks_suppresses_verification_charges_only(self):
        self.assertTrue(launch_controls.payments_enabled('guru'))
        self.assertFalse(face_match_service.enabled())
        self.assertFalse(liveness_secure_service.enabled())
        self.assertFalse(verification_payment.view(None,'u')['can_begin'])
        with self.assertRaises(ApiError): bgv_app.config()
        with self.assertRaises(ApiError): digilocker_signup.configuration('u')
        with self.assertRaises(ApiError): pay_service.create_order(None,'u','verification')
        with self.assertRaises(ApiError): billing_service.quote(None,'u','verification',None,'web')


class PausedWorker(RouteTestCase):
    @patch.dict(os.environ, {'DHASHU_BGV_APP_ENABLED':'0'})
    def test_keeps_avatar_and_non_identity_jobs_running(self):
        with (patch.object(bgv_worker.db,'acquire',return_value=self.conn),
              patch.object(bgv_worker.db,'release'),
              patch.object(bgv_worker.avatar_service,'work_one',return_value=True) as avatar,
              patch.object(bgv_worker.provider_jobs,'work_one',return_value=False) as jobs,
              patch.object(bgv_worker,'_signzy_recheck') as recheck,
              patch.object(bgv_worker.bgv_app,'work_one') as checks):
            self.assertTrue(bgv_worker.bgv_step(once=True))
            avatar.assert_called_once()
            recheck.assert_not_called()
            checks.assert_not_called()
            self.assertNotIn('digilocker_create',jobs.call_args.kwargs['kinds'])
            self.assertIn('account_purge',jobs.call_args.kwargs['kinds'])
