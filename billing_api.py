"""Authenticated billing endpoints and isolated, signature-authenticated webhook."""
import secrets
from flask import g, jsonify, request, session, render_template, redirect
import auth
import billing_catalog as catalog
import billing_service as service
import launch_controls
from api_contract import ApiError, json_object


def guard(get_db):
    if not auth.enabled() or not auth.resolve(get_db):
        raise ApiError('authentication_required', 'A verified login session is required for payments.', 401)
    # Do not trust a request body's platform claim. Native bearer sessions are blocked.
    if g.auth_session['kind'] != 'web':
        catalog.route('android')
    if request.method != 'GET':
        expected=session.get('billing_csrf')
        actual=request.headers.get('X-Billing-CSRF','')
        if not expected or not secrets.compare_digest(expected,actual):
            raise ApiError('csrf_failed','Refresh the checkout page.',403)


def reject_stale(raw):
    """dec-pay: a signed event older than DHASHU_BILLING_WEBHOOK_MAX_AGE (default 48 h;
    Razorpay retries for 24 h) is a replay and is refused. created_at is Razorpay's epoch."""
    import json, os, time
    try:
        created=int(json.loads(raw).get('created_at'))
    except (ValueError,TypeError,AttributeError):
        raise ApiError('invalid_event','Invalid payment event.') from None
    try:
        max_age=max(3600,int(os.environ.get('DHASHU_BILLING_WEBHOOK_MAX_AGE','172800')))
    except ValueError:
        max_age=172800
    if abs(time.time()-created)>max_age:
        raise ApiError('stale_event','Payment notification is too old.',400)


def register(api,get_db):
    @api.get('/billing/config')
    def billing_config():
        guard(get_db)
        session.setdefault('billing_csrf',secrets.token_urlsafe(32))
        return jsonify(mode=catalog.mode(),csrf=session['billing_csrf'],products={k:v for k,v in catalog.PRODUCTS.items()
                           if k != "guru" or not launch_controls.GUIDED_GURU},
                       payment_bypass=catalog.payment_bypass())

    @api.post('/billing/quotes')
    def billing_quote():
        guard(get_db)
        body=json_object(required={'product'},optional={'reference'})
        if not isinstance(body['product'],str) or (body.get('reference') is not None and not isinstance(body['reference'],str)):
            raise ApiError('validation_error','Product and reference must be strings.')
        return jsonify(service.quote(get_db(),g.api_user['user_id'],body['product'],body.get('reference'),'web'))

    @api.post('/billing/purchases/<pid>/checkout')
    def billing_checkout(pid):
        guard(get_db)
        body=json_object(optional={'accept_recurring'})
        return jsonify(service.checkout(get_db(),g.api_user['user_id'],pid,body.get('accept_recurring',False)))

    @api.get('/billing/purchases/<pid>')
    def billing_status(pid):
        guard(get_db)
        return jsonify(service.public(service.get(get_db(),pid,g.api_user['user_id'])))

    @api.post('/billing/purchases/<pid>/refresh')
    def billing_refresh(pid):
        guard(get_db); json_object()
        return jsonify(service.request_reconcile(get_db(),g.api_user['user_id'],pid))

    @api.post('/billing/purchases/<pid>/cancel-subscription')
    def billing_cancel_subscription(pid):
        guard(get_db); json_object()
        return jsonify(service.cancel_subscription(get_db(),g.api_user['user_id'],pid))


def register_web(app,get_db,current_user):
    @app.get('/billing')
    def billing_page():
        if not current_user():
            return redirect('/signup')
        if catalog.mode() == 'disabled':
            return 'Payment pilot is not enabled.',503
        return render_template('billing.html')

    def _log(raw,outcome,status):
        # The owner's webhook log: the event's own name and how it was answered, for signed deliveries only.
        import json,payu_webhook
        try:kind=str(json.loads(raw).get('event'))
        except (ValueError,AttributeError):kind='unknown'
        payu_webhook.record(get_db(),'razorpay',kind,outcome,status)

    @app.post('/billing/webhooks/razorpay')
    def billing_webhook():
        if request.content_length and request.content_length > 262144:
            webhook_failure('payload_too_large', 413)
            return jsonify(error='Notification too large'),413
        try:
            raw=request.get_data()
            import billing_razorpay
            billing_razorpay.verify_webhook(raw,request.headers.get('X-Razorpay-Signature',''))   # unsigned -> 401, nothing parsed
            reject_stale(raw)                                                                   # replayed old events -> 400
            applied=service.webhook(get_db(),raw,request.headers.get('X-Razorpay-Signature',''),       # an already-applied event
                            request.headers.get('X-Razorpay-Event-Id'))                         # is a silent 200: no alert
            _log(raw,applied or 'applied',200)
            return jsonify(received=True)
        except ApiError as exc:
            webhook_failure(exc.code, exc.status)
            if exc.status>=500:_log(raw,exc.code,exc.status)
            if exc.code == 'invalid_signature':      # security 2.8: counted for the owner, codes only
                import payment_guard
                payment_guard.record(get_db(), None, 'webhook_signature_invalid')
            return jsonify(code=exc.code,error=exc.message),exc.status
        except Exception as exc:
            webhook_failure('internal_error', 500, type(exc).__name__)
            raise


def webhook_failure(reason, status, error=None, provider=None):
    """mon-alerts integration point (sec-pay): every refused or failed gateway delivery.
    Razorpay deliveries carry no provider field, as before.
    Codes and status only, never the payload, signature or any member data."""
    import alerts
    fields = {'reason': reason, 'status': status, **({'provider': provider} if provider else {})}
    if error:
        fields['error'] = error
    alerts.emit('payment_webhook_failure', **fields)
