"""Bearer-only identity flow; clients cannot supply provider request IDs."""
from flask import g, request, jsonify
from api_contract import ApiError, json_object
import digilocker_signup as service

def register(api, get_db):
    def actor():
        import auth   # payments-verify: same rule as avatar/face (auth.bearer_session; harness-only locally)
        if not request.headers.get('Authorization','').startswith('Bearer ') or not auth.bearer_session():
            # Signed in, but not with the app's secure sign-in: not a refused session (auth.APP_SESSION_REQUIRED).
            raise ApiError('app_session_required','Sign in through the app to verify your details.',401)
        return g.api_user['user_id']
    def response(uid):
        snapshot=service.view(get_db(),uid)
        existing=snapshot.get('session') or {}
        # Adopt previously-confirmed evidence once; never repeat a provider call.
        if existing.get('state')=='complete' and existing.get('identity'):
            import json, db, auth_sessions, verified_identity
            with auth_sessions.transaction(get_db()):
                row=db.fetch_one(get_db(),'User',id=uid)
                if json.loads(row['stats_json'] or '{}').get('identity_session_id')!=existing['id']:
                    verified_identity.apply(get_db(),uid,existing['id'],existing['identity'],snapshot['environment'])
        # payments-verify B3: the app shows "Age · Verified from Aadhaar", never the full date of
        # birth, so the DOB is not sent to the app at all (it stays in the encrypted record).
        if existing.get('identity'):
            existing['identity']={k:v for k,v in existing['identity'].items() if k!='dob'}
            existing['identity']['age_source']='aadhaar'
        if existing:
            existing['attempts_left']=snapshot.get('attempts_left')
        result = jsonify(snapshot)
        result.headers['Cache-Control']='no-store'
        return result
    @api.get('/verification/payment')
    def verification_payment_read():
        import verification_payment
        result=jsonify(verification_payment.view(get_db(),actor()));result.headers['Cache-Control']='no-store';return result
    @api.post('/verification/payment/start')
    def verification_payment_start():
        import verification_payment
        uid=actor();json_object();return jsonify(verification_payment.start(get_db(),uid))
    @api.post('/verification/payment/complete')
    def verification_payment_complete():
        import verification_payment
        uid=actor();json_object();return jsonify(verification_payment.complete(get_db(),uid))
    @api.get('/verification/digilocker')
    def digilocker_read():
        return response(actor())
    @api.post('/verification/digilocker/sessions')
    def digilocker_start():
        uid=actor(); request.max_content_length=2048
        body=json_object(required={'request_id','consent','consent_version'})
        service.create(get_db(),uid,body)
        return response(uid)
    @api.post('/verification/digilocker/pan-retry')
    def digilocker_pan_retry():
        # signup-pay: read the DigiLocker documents again after the member added PAN there.
        import bgv_bundle
        uid=actor(); request.max_content_length=1024
        json_object()
        bgv_bundle.pan_retry(get_db(),uid)
        return response(uid),202
    @api.post('/verification/digilocker/sessions/<sid>/complete')
    def digilocker_complete(sid):
        uid=actor(); request.max_content_length=2048
        body=json_object(required={'consent_completed'})
        service.complete(get_db(),uid,sid,body)
        return response(uid)
