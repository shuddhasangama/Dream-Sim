"""The verification payment gate. In 'test' and 'live' billing the member pays through the app's PayU
flow (pay_service) at the catalogue price (billing_catalog.amount). Never authorizes BGV approval.

The older 'sandbox' Rs 1 test link ran on an earlier gateway and is retired: its saved rows
(catalog.LEGACY_PROVIDERS) still let the testers who used it begin, and nothing new starts there."""
import launch_controls
import json
import db
import billing_catalog as catalog
import billing_service as billing
from api_contract import ApiError

PROVIDER=catalog.LEGACY_GATEWAY+'_verification_test_link'   # legacy rows only (labelled in catalog.LEGACY_PROVIDERS)
RETIRED='The sandbox test payment is retired. Verification is paid through the app in test or live billing.'

def latest(conn,uid):
    rows=db.fetch_all(conn,'BillingPurchase',user_id=uid,product='verification',mode='sandbox',provider=PROVIDER)
    return max(rows,key=lambda r:r['created_at']) if rows else None

BYPASS={'required':False,'enabled':False,'can_begin':True,'state':'payment_bypass','payment_bypass':True,
        'message':'Test mode: payments off. Nothing is charged.'}

def refuse_bypass():
    if catalog.payment_bypass():
        raise ApiError('payment_bypass','Test mode: payments are off, so there is nothing to pay.',409)

def view(conn,uid):
    if launch_controls.checks_skipped():   # nothing to verify, so nothing to pay
        return {'required':False,'enabled':False,'can_begin':True,'state':'verification_off'}
    if not launch_controls.bgv_enabled():
        return {'required':True,'enabled':False,'can_begin':False,'state':'verification_paused',
                'message':'Verification is paused. Your profile is saved and matching stays locked until approval.'}
    result=_view(conn,uid)
    if not launch_controls.payments_enabled() and not result['can_begin']:
        return {'required':True,'enabled':False,'can_begin':False,'state':'checkout_paused',
                'message':'Verification payments are paused. Your profile is saved.'}
    return result


def _view(conn,uid):
    if catalog.payment_bypass():return dict(BYPASS)
    mode=catalog.mode()
    if mode=='disabled':return {'required':False,'enabled':False,'can_begin':True}
    if mode in catalog.CHECKOUT_MODES:
        # payments-verify: test and live use the app's PayU flow (pay_service) at the catalogue
        # price. Only a captured, server-verified payment opens DigiLocker.
        import pay_service
        status=pay_service.status(conn,uid,'verification')
        paid=status['state']=='paid'
        return {'required':True,'enabled':True,'can_begin':paid,'state':'paid' if paid else status['state'],'flow':'checkout',
                'purchase_id':status.get('purchase_id'),'amount':status['amount'],'currency':'INR','test_payment':status['test_payment'],
                'mode':mode,'label':status['label'],'unlocks':status['unlocks'],'links':status['links'],
                'message':'Test payment: no real money moves.' if status['test_payment'] else None}
    if mode!='sandbox':return {'required':True,'enabled':False,'can_begin':False,'state':'unavailable','message':'Verification checkout is unavailable in this billing mode.'}
    # Retired sandbox link: a legacy paid row or its recorded test access still counts; nothing new opens.
    row=latest(conn,uid)
    paid=billing.entitled(conn,uid,'verification',uid)
    price=json.loads(row['price_json']) if row else {}
    test_access=bool(price.get('sandbox_bgv_access'))
    if paid or test_access:
        return {'required':True,'enabled':True,'can_begin':True,'state':'test_access' if test_access and not paid else 'paid',
                'purchase_id':row['id'] if row else None,'amount':catalog.SANDBOX_TEST_AMOUNT,'currency':'INR','real_amount':0,'mode':'sandbox'}
    return {'required':True,'enabled':False,'can_begin':False,'state':'unavailable','mode':'sandbox','message':RETIRED}

def require_paid(conn,uid):
    if not view(conn,uid)['can_begin']:
        raise ApiError('verification_payment_required','Complete the verification payment before beginning verification.',402)

def _retired():
    refuse_bypass()
    raise ApiError('sandbox_checkout_retired',RETIRED,410)


def start(conn,uid):
    """Retired (the sandbox link ran on an earlier gateway). Pay through the app's PayU flow instead."""
    launch_controls.require_checkout('verification')
    _retired()


def complete(conn,uid):
    """Retired with start()."""
    launch_controls.require_checkout('verification')
    _retired()


def confirm_provider_payment(conn,uid):
    """Retired with start()."""
    _retired()
