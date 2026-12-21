"""The verification payment gate without real IO: the retired sandbox test link (legacy rows still
count, nothing new starts) and the PayU flow in test billing."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import db
import billing_catalog as catalog
import verification_payment as service
from api_contract import ApiError


class VerificationPaymentTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        env=patch.dict(os.environ,{'DATABASE_URL':'','DHASHU_BILLING_MODE':'sandbox','DHASHU_BILLING_TESTERS':'','DHASHU_PAYMENT_BYPASS':'0'});env.start();self.addCleanup(env.stop)
        self.conn=db.get_connection(Path(temp.name)/'payments.db');db.init_db(self.conn);self.addCleanup(self.conn.close)
        for uid in ('a','b'):db.insert_row(self.conn,'User',{'id':uid,'journey_state':'onboarding','bgv_status':'declared'})

    def legacy(self,uid,paid=False,test_access=False):
        """A row the retired sandbox link saved before it was retired."""
        now=int(time.time())
        db.insert_row(self.conn,'BillingPurchase',{'id':'legacy-'+uid,'user_id':uid,'product':'verification','scope_id':uid,'reference_id':uid,
            'mode':'sandbox','provider':service.PROVIDER,'provider_id':'plink_legacy_'+uid,'amount':100,'currency':'INR',
            'price_json':json.dumps({'label':'Verification','sandbox_bgv_access':True} if test_access else {'label':'Verification'}),
            'status':'paid' if paid else 'pending','payment_status':'captured' if paid else 'unpaid','refund_status':'none',
            'created_at':now,'updated_at':now,'expires_at':now+86400})
        if paid:
            db.insert_row(self.conn,'BillingEntitlement',{'id':'legacy-'+uid,'purchase_id':'legacy-'+uid,'user_id':uid,'product':'verification',
                                                          'scope_id':uid,'mode':'sandbox','active':1,'expires_at':None})
        self.conn.commit()

    def test_new_sandbox_checkout_is_retired_with_a_clear_message(self):
        view=service.view(self.conn,'a')
        self.assertEqual((view['state'],view['can_begin'],view['message']),('unavailable',False,service.RETIRED))
        with self.assertRaises(ApiError):service.require_paid(self.conn,'a')
        for action in (service.start,service.complete,service.confirm_provider_payment):
            with self.assertRaises(ApiError) as caught:action(self.conn,'a')
            self.assertEqual((caught.exception.code,caught.exception.status),('sandbox_checkout_retired',410))
        self.assertEqual(db.fetch_all(self.conn,'BillingPurchase'),[])
        self.assertEqual(db.fetch_one(self.conn,'User',id='a')['bgv_status'],'declared')

    def test_legacy_rows_still_count_and_are_labelled(self):
        self.legacy('a',paid=True);self.legacy('b',test_access=True)
        self.assertEqual((service.view(self.conn,'a')['state'],service.view(self.conn,'a')['can_begin']),('paid',True))
        self.assertEqual((service.view(self.conn,'b')['state'],service.view(self.conn,'b')['can_begin']),('test_access',True))
        service.require_paid(self.conn,'a')
        self.assertIn('legacy',catalog.provider_name(service.PROVIDER))
        self.assertEqual(db.fetch_one(self.conn,'User',id='b')['bgv_status'],'declared')     # never approves BGV

    def test_live_pilot_opens_nothing(self):
        self.legacy('a',paid=True)
        with patch.dict(os.environ,{'DHASHU_BILLING_MODE':'live_pilot'}):
            self.assertFalse(service.view(self.conn,'a')['can_begin'])
            with self.assertRaises(ApiError):service.complete(self.conn,'a')

    def test_test_billing_uses_the_payu_flow_at_the_resolved_price(self):
        with patch.dict(os.environ,{'DHASHU_BILLING_MODE':'test','DHASHU_BILLING_PRICES_JSON':'{"verification":1000}'}):
            view=service.view(self.conn,'a')
        self.assertEqual((view['flow'],view['amount'],view['can_begin'],view['test_payment']),('checkout',1000,False,True))


if __name__=='__main__':unittest.main()
