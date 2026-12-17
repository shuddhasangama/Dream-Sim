"""Release checks against authenticated requests, no external services."""
import os
from unittest import mock
import test_date_cycle_api


class GuidedGuruTests(test_date_cycle_api.DateCycleFixture):
    def test_launch_guru_rejects_chat_even_with_legacy_settings(self):
        import guru_navigator
        with mock.patch.dict(os.environ, {'DHASHU_GURU_ENABLED':'1','DHASHU_GURU_AI_ENABLED':'1'}), \
                mock.patch('guru_provider.reply') as reply:
            self.assertFalse(self.request('/guru/state',uid='owner').json['data']['enabled'])
            for path, body in [
                ('private', {'action':'message','text':'free text','topic':'values','request_id':'1'}),
                ('private', {'action':'save_memory','text':'free text'}),
                ('private', {'action':'ai_setting','enabled':True}),
                ('discussions', {'topic':'planning'}),
                ('discussions/old', {'action':'perspective','revision':1,'text':'free text'}),
            ]:
                result = self.request('/guru/'+path,uid='owner',method='POST',body=body)
                self.assertEqual(result.status_code,409,result.json)
            guru_navigator._job_run(None, {'user_id':'owner','ref':'old'})
            reply.assert_not_called()
            self.assertEqual(self.request('/guru/private',uid='owner',method='POST',
                                          body={'action':'delete_private'}).status_code,200)

    def test_obsolete_billing_pushes_are_dropped_even_when_already_queued(self):
        import push_service
        with mock.patch('push_service.enabled',return_value=True), mock.patch('push_service.devices') as devices:
            for event in ['guru_free_ended', 'guru_now_paid']:
                self.assertIsNone(push_service.notify(None,'owner',event))
                push_service.run_job(None, {'ref':event,'user_id':'owner'})
            devices.assert_not_called()

    def test_launch_guru_is_free_and_cannot_create_subscriptions(self):
        import billing_service
        from api_contract import ApiError
        with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE':'live','DHASHU_PAYMENTS_ENABLED':'1'}):
            access = self.request('/payments/guru',uid='owner').json['data']
            self.assertFalse(access['required'])
            self.assertNotIn('offer',access)
            offer = self.request('/payments/offer/guru',uid='owner').json['data']
            self.assertEqual((offer['state'],offer['amount'],offer['recurring']),('not_required',0,False))
            order = self.request('/payments/orders', uid='owner',method='POST',
                                 body={'product':'guru','idempotency_key':'test-guided-order'})
            self.assertEqual(order.json['error']['code'],'checkout_paused')
            with self.assertRaises(ApiError) as error:
                billing_service.quote(None,'owner','guru',None,'web')
            self.assertEqual(error.exception.code,'checkout_paused')
