"""Authenticated web billing endpoints (PayU, through the hosted checkout page). PayU's webhook is
payu_webhook; webhook_failure below is its alert hook."""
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


def register(api,get_db):
    @api.get('/billing/config')
    def billing_config():
        guard(get_db)
        session.setdefault('billing_csrf',secrets.token_urlsafe(32))
        return jsonify(mode=catalog.mode(),csrf=session['billing_csrf'],products={k:v for k,v in catalog.catalogue().items()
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
        uid=g.api_user['user_id']
        result=service.checkout(get_db(),uid,pid,body.get('accept_recurring',False))
        if result.get('checkout'):
            import pay_service   # PayU's signed form is built only on our hosted page
            result['checkout_path']='/pay/checkout/'+pay_service.token(result['id'],uid)
        return jsonify(result)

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


def webhook_failure(reason, status, error=None, provider=None):
    """mon-alerts integration point (sec-pay): every refused or failed gateway delivery.
    Codes and status only, never the payload, hash or any member data."""
    import alerts
    fields = {'reason': reason, 'status': status, **({'provider': provider} if provider else {})}
    if error:
        fields['error'] = error
    alerts.emit('payment_webhook_failure', **fields)
