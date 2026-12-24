"""payments-verify Part A routes.

App (bearer sign-in only, owner-of-data checks in pay_service, per-member rate limits):
    GET  /api/v1/payments/offer/<product>?reference=   price, what it unlocks, state
    POST /api/v1/payments/orders                        create or reuse the order
    POST /api/v1/payments/orders/<pid>/verify           PayU's signed return fields: hash + payment check, grant once
    POST /api/v1/payments/orders/<pid>/outcome          closed / failed attempt (never grants)
    POST /api/v1/payments/orders/<pid>/refresh          pending: ask the provider once
    GET  /api/v1/payments/history                       Settings › Payments
    GET  /api/v1/payments/receipts/<pid>                one receipt (no GST invoice)
    GET  /api/v1/payments/guru                          Guru subscription status
    POST /api/v1/payments/guru/cancel                   cancel at the end of the paid month

Web (no member session; a short-lived signed token names ONE purchase of ONE member):
    GET  /pay/checkout/<token>    hosted checkout, opened in the in-app browser: posts a signed form to PayU
    POST /pay/verify/<token>      same checks as the app verify route
    POST /pay/outcome/<token>     closed / failed attempt
    GET  /refund-policy           public Refund & cancellation policy (draft for approval)
    GET  /pay/link/<token>        a payment link made by an owner in Admin -> the same hosted checkout
    POST /pay/payu/return/<token> PayU sends the browser back here (also GET when it is cancelled)
    POST /api/v1/payments/payu/webhook   PayU notifications (payu_webhook)

PayU is the only payment gateway.
"""
import os
import re

from flask import g, jsonify, redirect, render_template, request

import auth_sessions
import pay_service as service
from api_contract import ApiError, json_object

PRODUCT = re.compile(r'[a-z_]{3,40}')
REFERENCE = re.compile(r'[A-Za-z0-9_:.|\-]{1,200}')   # lock-in ids look like lockin:a|b:week
PID = re.compile(r'[a-f0-9]{32}')
LIMITS = {'create': (10, 600), 'verify': (20, 600), 'outcome': (30, 600), 'refresh': (30, 600), 'cancel': (5, 600)}


def _limit(conn, kind, who):
    count, seconds = LIMITS[kind]
    if not auth_sessions.throttle(conn, ['pay-' + kind + ':' + auth_sessions.digest(who)], count, seconds):
        raise ApiError('rate_limited', 'Too many requests. Please wait and try again.', 429)


def _pid(value):
    if not isinstance(value, str) or not PID.fullmatch(value):
        raise ApiError('not_found', 'Payment not found.', 404)
    return value


def _reference(value):
    if value in (None, ''):
        return None
    if not isinstance(value, str) or not REFERENCE.fullmatch(value):
        raise ApiError('validation_error', 'Invalid payment reference.')
    return value


def payu_fields(body):
    """{'fields': {...}}: the form fields PayU sent back, as plain short strings (checked by PayU's hash)."""
    fields = body.get('fields') if isinstance(body, dict) else None
    if not isinstance(fields, dict) or not 1 <= len(fields) <= 100 or any(
            not isinstance(k, str) or len(k) > 64 or not isinstance(v, str) or len(v) > 2000 for k, v in fields.items()):
        raise ApiError('validation_error', 'Payment details are incomplete.')
    return fields


def _no_store(payload):
    response = jsonify(payload)
    response.headers['Cache-Control'] = 'no-store'
    return response


def register(api, get_db):
    def actor():
        import auth   # app (bearer) sign-in only; the local test harness's own bearer session counts locally
        if not request.headers.get('Authorization', '').startswith('Bearer ') or not auth.bearer_session():
            raise ApiError('app_session_required', 'Sign in through the app to make a payment.', 401)
        return g.api_user['user_id']

    @api.get('/payments/offer/<product>')
    def payments_offer(product):
        uid = actor()
        if not PRODUCT.fullmatch(product):
            raise ApiError('unknown_product', 'Unknown product.')
        return _no_store(service.status(get_db(), uid, product, _reference(request.args.get('reference'))))

    @api.post('/payments/orders')
    def payments_create():
        uid = actor()
        body = json_object(required={'product', 'idempotency_key'}, optional={'reference'})
        if not isinstance(body['product'], str) or not PRODUCT.fullmatch(body['product']):
            raise ApiError('unknown_product', 'Unknown product.')
        _limit(get_db(), 'create', uid)
        return _no_store(service.create_order(get_db(), uid, body['product'], _reference(body.get('reference')), body['idempotency_key']))

    @api.post('/payments/orders/<pid>/verify')
    def payments_verify(pid):
        uid = actor()
        fields = payu_fields(json_object(required={'fields'}))
        _limit(get_db(), 'verify', uid)
        return _no_store(service.verify(get_db(), uid, _pid(pid), fields))

    @api.post('/payments/orders/<pid>/outcome')
    def payments_outcome(pid):
        uid = actor()
        body = json_object(required={'outcome'}, optional={'code'})
        _limit(get_db(), 'outcome', uid)
        return _no_store(service.outcome(get_db(), uid, _pid(pid), body))

    @api.post('/payments/orders/<pid>/refresh')
    def payments_refresh(pid):
        uid = actor()
        json_object()
        _limit(get_db(), 'refresh', uid)
        return _no_store(service.refresh(get_db(), uid, _pid(pid)))

    @api.get('/payments/history')
    def payments_history():
        return _no_store(service.history(get_db(), actor()))

    @api.get('/payments/receipts/<pid>')
    def payments_receipt(pid):
        return _no_store(service.receipt(get_db(), actor(), _pid(pid)))

    @api.get('/payments/guru')
    def payments_guru():
        uid = actor()
        import launch_controls
        access = service.guru_access(get_db(), uid)
        if not launch_controls.GUIDED_GURU:
            access['offer'] = service.offer('guru')
        return _no_store(access)

    @api.post('/payments/guru/cancel')
    def payments_guru_cancel():
        uid = actor()
        json_object()
        _limit(get_db(), 'cancel', uid)
        return _no_store(service.cancel_guru(get_db(), uid))


def register_web(app, get_db):
    def page(template, status=200, **context):
        response = app.make_response((render_template(template, **context), status))
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Referrer-Policy'] = 'no-referrer'
        return response

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not request.is_json or (request.content_length or 0) > 4096:
            raise ApiError('validation_error', 'Invalid payment request.')
        return data

    def answer(fn):
        try:
            return _no_store({'data': fn(), 'error': None})
        except ApiError as exc:
            response = jsonify({'data': None, 'error': {'code': exc.code, 'message': exc.message}})
            response.status_code = exc.status
            response.headers['Cache-Control'] = 'no-store'
            return response

    import payu_webhook
    payu_webhook.register(app, get_db)

    def origin():
        return app.config.get('AUTH_PUBLIC_ORIGIN') or request.host_url.rstrip('/')

    def payu_page(options, token):
        row = service.from_token(get_db(), token)
        kind, found = service.payu_launch(get_db(), row, origin() + '/pay/payu/return/' + token)
        if kind == 'state':
            return return_page(found)
        url, fields = found
        response = page('pay_payu.html', offer=options, action=url, fields=fields, links=service.links())
        import security_headers
        # Only this page may post to PayU, and only to PayU. The rest of the policy is unchanged.
        response.headers['Referrer-Policy'] = 'strict-origin'      # PayU may check which site sent the member; never the path
        response.headers['Content-Security-Policy'] = security_headers.html_policy(security_headers.nonce(), "'self' https://*.payu.in")
        return response

    def return_page(result):
        return page('pay_return.html', result=result, links=service.links())

    @app.get('/pay/link/<token>')
    def pay_link(token):
        import payment_links
        try:
            return redirect(payment_links.open_link(get_db(), token))
        except ApiError as exc:
            return page('pay_checkout.html', 404 if exc.status == 404 else 200, error=exc.message, options=None,
                        offer=None, token='', links=service.links())

    @app.route('/pay/payu/return/<token>', methods=['GET', 'POST'])
    def pay_payu_return(token):
        try:
            row = service.from_token(get_db(), token, leeway=service.RETURN_SECONDS)
            _limit(get_db(), 'verify', row['user_id'])
            fields = request.form.to_dict(flat=True) if request.method == 'POST' and len(request.form) <= 200 else {}
            # A browser fallback must never replay a gateway verification.
            planned = row['product'] in ('date_mechanics', 'relationship_entry')
            if planned and request.method == 'GET' and request.args.get('app') == 'missing':
                return return_page(service.status(get_db(), row['user_id'], row['product'], row['reference_id']))
            result = service.payu_return(get_db(), row, fields)
            if planned and result['state'] in ('paid', 'waiting_for_match', 'already_paid'):
                from signzy_digilocker_callback import android_browser, intent_link
                if android_browser():
                    link = 'dhashu://pay/return?purchase=' + row['id']
                    response = redirect(intent_link(link, request.base_url + '?app=missing'), code=303)
                    response.headers['Cache-Control'] = 'no-store'
                    response.headers['Referrer-Policy'] = 'no-referrer'
                    return response
            return return_page(result)
        except ApiError as exc:
            return page('pay_checkout.html', exc.status if exc.status in (404, 429) else 200, error=exc.message, options=None,
                        offer=None, token='', links=service.links())

    @app.get('/pay/checkout/<token>')
    def pay_checkout(token):
        try:
            row = service.from_token(get_db(), token)
            options = service.create_order(get_db(), row['user_id'], row['product'],
                                           None if row['product'] in ('verification', 'guru') else row['reference_id'],
                                           row['idempotency_key'] or ('page-' + row['id']))
            if options.get('checkout_path'):        # the order may be a newer one than this link's
                token = options['checkout_path'].rsplit('/', 1)[1]
            if options['state'] == 'checkout' and options['provider'] == 'payu':
                return payu_page(options, token)
            if options['state'] == 'pending':
                return return_page(options)
        except ApiError as exc:
            return page('pay_checkout.html', 404 if exc.status == 404 else 200, error=exc.message, options=None,
                        offer=None, token=token, links=service.links())
        return page('pay_checkout.html', options=options.get('checkout'), offer=options, token=token,
                    error=None, links=service.links(), already=options['state'] in ('already_paid', 'paid', 'waiting_for_match'))

    @app.post('/pay/verify/<token>')
    def pay_verify(token):
        def run():
            row = service.from_token(get_db(), token)
            _limit(get_db(), 'verify', row['user_id'])
            return service.verify(get_db(), row['user_id'], row['id'], payu_fields(body()))
        return answer(run)

    @app.post('/pay/outcome/<token>')
    def pay_outcome(token):
        def run():
            row = service.from_token(get_db(), token)
            _limit(get_db(), 'outcome', row['user_id'])
            return service.outcome(get_db(), row['user_id'], row['id'], body())
        return answer(run)

    @app.get('/refund-policy')
    def refund_policy():
        return page('refund_policy.html', links=service.links(),
                    support=os.environ.get('DHASHU_SUPPORT_EMAIL', 'hello@dhashu.com'))
