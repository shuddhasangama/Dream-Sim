"""Admin > Payments, control routes (payment_admin). Owner only; CSRF is checked in before_request.

The three changes that can stop or redirect money (active gateway, BGV switch, gateway keys) also need a
fresh authenticator code. Every view and every change, refused ones too, is in the Access audit; the audit
names the action and the gateway, never a key, an amount typed wrong or a member.
"""
import time

from flask import g, jsonify, request

import admin_reason
import auth_sessions
import payment_admin
import payment_links
from api_contract import ApiError

from . import security

CHANGES = (20, 600)
PINGS = (10, 600)
READS = (60, 60)


def register(app, get_db, owner_only, fresh_totp):
    def audit(action, section='payments'):
        with auth_sessions.transaction(get_db()):
            security.audit(get_db(), g.admin['admin_id'], action, section)

    def refuse(message, status=400, code='validation_error'):
        return jsonify(error=message, code=code), status

    def body_of(required, optional=()):
        body = request.get_json(silent=True)
        if type(body) is not dict or not set(required) <= set(body) or set(body) - set(required) - set(optional):
            return None
        return body

    def allowed(kind, limit):
        return auth_sessions.throttle(get_db(), [f'admin-pay-{kind}:' + auth_sessions.digest(g.admin['admin_id'])], *limit)

    def change(action, run, section='payments'):
        """Run one audited change. A refusal is audited too and its message is shown as it is."""
        if not allowed('change', CHANGES):
            return refuse('Too many changes in a short time. Wait a few minutes.', 429, 'rate_limited')
        try:
            result = run()
        except ApiError as exc:
            audit(action + '_refused', section)
            return refuse(exc.message, exc.status, exc.code)
        audit(action, section)
        return jsonify({**result, 'ok': True})

    def confirmed(body, action, run, section='payments'):
        """change(), after a current authenticator code."""
        if not fresh_totp(body.get('code')):
            audit(action + '_refused', section)
            return refuse('Enter a current 6-digit code from your authenticator app. Each code works once.', 403, 'totp_required')
        return change(action, run, section)

    @app.get('/api/payments/settings')
    def payment_settings():
        if owner_only(): return owner_only()
        value = payment_admin.settings(get_db())
        audit('payment_settings_view')
        return jsonify({**value, 'generated_at': int(time.time())})

    @app.post('/api/payments/provider')
    def payment_provider():
        if owner_only(): return owner_only()
        body = body_of({'provider', 'code'}, {'reason'})
        if body is None or not isinstance(body['provider'], str):
            return refuse('Choose a gateway and enter your authenticator code.')
        return confirmed(body, 'payment_provider_changed', lambda: payment_admin.set_provider(
            get_db(), body['provider'], admin_reason.clean(body.get('reason'), 'provider'), g.admin['admin_id']))

    @app.post('/api/payments/bgv')
    def payment_bgv():
        if owner_only(): return owner_only()
        body = body_of({'enabled', 'code'}, {'reason'})
        if body is None:
            return refuse('Choose on or off and enter your authenticator code.')
        return confirmed(body, 'bgv_switch_changed', lambda: payment_admin.set_bgv(
            get_db(), body['enabled'], admin_reason.clean(body.get('reason'), 'bgv_switch'), g.admin['admin_id']))

    @app.post('/api/payments/credentials')
    def payment_credentials():
        if owner_only(): return owner_only()
        body = body_of({'gateway', 'environment', 'values', 'code'})
        if body is None:
            return refuse('Enter the keys and your authenticator code.')
        return confirmed(body, 'gateway_keys_saved', lambda: payment_admin.save_credentials(
            get_db(), body['gateway'], body['environment'], body['values'], g.admin['admin_id']))

    @app.post('/api/payments/credentials/remove')
    def payment_credentials_remove():
        if owner_only(): return owner_only()
        body = body_of({'gateway', 'environment', 'code'})
        if body is None:
            return refuse('Choose the keys to remove and enter your authenticator code.')
        return confirmed(body, 'gateway_keys_removed', lambda: payment_admin.remove_credentials(get_db(), body['gateway'], body['environment']))

    @app.post('/api/payments/test-connection')
    def payment_test_connection():
        if owner_only(): return owner_only()
        body = body_of({'gateway', 'environment'})
        if body is None:
            return refuse('Choose a gateway, and live or test.')
        if not allowed('ping', PINGS):
            return refuse('Ten connection tests per 10 minutes. Try again shortly.', 429, 'rate_limited')
        try:
            result = payment_admin.test_connection(get_db(), body['gateway'], body['environment'])
        except ApiError as exc:
            return refuse(exc.message, exc.status, exc.code)
        audit('gateway_connection_test')
        return jsonify({**result, 'checked_at': int(time.time())})

    @app.get('/api/payments/detail/<purchase_id>')
    def payment_detail(purchase_id):
        if owner_only(): return owner_only()
        try:
            value = payment_admin.detail(get_db(), purchase_id)
        except ApiError as exc:
            return refuse(exc.message, exc.status, exc.code)
        audit('payment_detail_view')
        return jsonify(value)

    @app.post('/api/payments/refresh')
    def payment_refresh():
        if owner_only(): return owner_only()
        body = body_of({'purchase_id'})
        if body is None:
            return refuse('Choose a payment.')
        return change('payment_status_checked', lambda: payment_admin.refresh_status(get_db(), body['purchase_id']))

    @app.get('/api/payments/links')
    def payment_links_list():
        if owner_only(): return owner_only()
        value = payment_admin.links(get_db())
        audit('payment_links_view')
        return jsonify({**value, 'generated_at': int(time.time())})

    @app.post('/api/payments/links')
    def payment_link_create():
        if owner_only(): return owner_only()
        body = body_of({'member', 'product', 'hours'})
        if body is None or not isinstance(body['member'], str) or not 1 <= len(body['member'].strip()) <= 128 or not isinstance(body['product'], str) or type(body['hours']) is not int:
            return refuse('Choose a member, what to pay for and how long the link works.')
        return change('payment_link_created', lambda: payment_links.create(get_db(), body['member'].strip(), body['product'], body['hours'], g.admin['admin_id']))

    @app.post('/api/payments/links/withdraw')
    def payment_link_withdraw():
        if owner_only(): return owner_only()
        body = body_of({'id'})
        if body is None or not isinstance(body['id'], str) or len(body['id']) != 64:
            return refuse('Choose a link.')
        return change('payment_link_withdrawn', lambda: payment_links.revoke(get_db(), body['id']) or {})

    @app.get('/api/payments/webhooks')
    def payment_webhooks():
        if owner_only(): return owner_only()
        try:
            value = payment_admin.webhooks(get_db(), request.args.get('provider', ''), request.args.get('outcome', ''))
        except ApiError as exc:
            return refuse(exc.message, exc.status, exc.code)
        audit('payment_webhooks_view')
        return jsonify({**value, 'generated_at': int(time.time())})
