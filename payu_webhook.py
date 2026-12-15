"""PayU notifications: POST /api/v1/payments/payu/webhook.

    payment success / failure   form fields with PayU's reverse hash. A wrong or missing hash is refused
                                (401) and nothing is read further.
    refund                      JSON. PayU sends no hash with it, so it is only a hint to look: the refund
                                is read from PayU's API and that answer is what gets recorded.
    dispute                     JSON, also without a hash. Logged and alerted for the owner; it never
                                changes a payment or an entitlement.

Even a correctly signed payment message grants nothing by itself: the payment is read again from PayU.
Each event is applied once (BillingEvent), so a retry or a replay is a quiet success. Only codes are
logged (PaymentWebhookLog): never the payload, the hash or anything about the member.
"""
import hashlib
import json
import logging
import re
import time
import uuid

import auth_sessions
import billing_catalog as catalog
import billing_refunds
import billing_service as billing
import db
import payment_gateway
import planning_service as planning
from api_contract import ApiError

log = logging.getLogger('dhashu.payu_webhook')
MAX_BYTES = 65536
LOOKUPS = (6, 600)                 # unsigned hints: PayU is asked at most this often per payment
LOG_DAYS = 180
_CODE = re.compile(r'[a-z0-9_.]{1,64}')


def record(conn, provider, kind, outcome, status, purchase_id=None):
    """One line in the owner's webhook log. Never raises: the log must not change the answer."""
    try:
        with auth_sessions.transaction(conn):
            planning.save(conn, 'PaymentWebhookLog', {
                'id': uuid.uuid4().hex, 'provider': provider, 'kind': kind if _CODE.fullmatch(str(kind)) else 'unknown',
                'outcome': outcome if _CODE.fullmatch(str(outcome)) else 'error', 'http_status': int(status),
                'purchase_id': purchase_id, 'received_at': int(time.time())})
    except Exception as error:   # noqa: BLE001
        log.warning('webhook log skipped code=%s', type(error).__name__)


def prune(conn, now=None):
    with auth_sessions.transaction(conn):
        auth_sessions.sql(conn, 'DELETE FROM "PaymentWebhookLog" WHERE received_at < ?', (int(now or time.time()) - LOG_DAYS * 86400,))


def parse(request):
    """The message as {name: text}, from a form or a JSON object. Nested values are ignored."""
    if (request.content_length or 0) > MAX_BYTES:
        raise ApiError('payload_too_large', 'Notification too large.', 413)
    if request.is_json:
        try:
            body = json.loads(request.get_data(cache=False))
        except (ValueError, RecursionError):
            body = None
    else:
        body = request.form.to_dict(flat=True)
    if not isinstance(body, dict) or not body or len(body) > 200:
        raise ApiError('invalid_event', 'Invalid payment event.')
    return {str(k): v if isinstance(v, str) else str(v) for k, v in body.items() if isinstance(v, (str, int, float)) and not isinstance(v, bool)}


def classify(fields):
    if fields.get('event', '').lower() == 'dispute':
        return 'dispute'
    if fields.get('action', '').lower() == 'refund':
        return 'refund'
    if fields.get('txnid') and fields.get('status'):
        return 'payment'
    raise ApiError('invalid_event', 'Invalid payment event.')


def _purchase(conn, **wanted):
    rows = db.fetch_all(conn, 'BillingPurchase', provider='payu', mode=catalog.mode(), **wanted)
    return rows[0] if len(rows) == 1 else None


def _key(*parts):
    return 'payu:' + hashlib.sha256('|'.join(parts).encode()).hexdigest()


def _once(conn, key, purchase, kind):
    """Remember an applied event. False when another delivery of it got here first."""
    with billing.transaction(conn, purchase['user_id']):
        if db.fetch_one(conn, 'BillingEvent', id=key):
            return False
        planning.save(conn, 'BillingEvent', {'id': key, 'purchase_id': purchase['id'], 'kind': kind, 'received_at': int(time.time())})
        return True


def handle(conn, fields):
    """(kind, outcome, purchase id) for one notification; ApiError when it is refused."""
    if catalog.mode() == 'disabled':
        raise ApiError('billing_disabled', 'Billing is disabled.', 503)
    kind = classify(fields)
    if kind == 'payment':
        return _payment(conn, fields)
    purchase = _purchase(conn, payment_id=fields.get('mihpayid') or fields.get('txn_id') or 'missing')
    if purchase is None:
        return kind, 'ignored_unknown', None
    if not auth_sessions.throttle(conn, ['payu-hint:' + purchase['id'] + ':' + kind], *LOOKUPS):
        return kind, 'ignored_busy', purchase['id']
    if kind == 'dispute':
        import alerts
        alerts.emit('payment_dispute', provider='payu', purchase=purchase['id'])
        return kind, 'owner_review', purchase['id']
    changed = billing_refunds.refresh(conn, purchase['id'])
    return kind, 'applied' if changed else 'no_change', purchase['id']


def _payment(conn, fields):
    gateway = payment_gateway.by_name('payu')
    if not gateway.client.authentic(fields):
        raise ApiError('invalid_signature', 'Invalid payment notification.', 401)
    status = fields['status'].lower()
    kind = 'payment.' + (status if status in ('success', 'failure', 'pending') else 'other')
    purchase = _purchase(conn, provider_id=fields['txnid'])
    if purchase is None:
        return kind, 'ignored_unknown', None          # our id is saved before PayU opens, so this is not a race
    key = _key(fields.get('mihpayid', ''), fields['txnid'], status, fields.get('unmappedstatus', ''))
    if db.fetch_one(conn, 'BillingEvent', id=key):
        return kind, 'duplicate', purchase['id']
    conn.commit()                                     # no transaction is held while PayU is asked
    found = gateway.status(purchase)
    confirmed = found[0]['status'] if found else 'missing'
    if status == 'success' and confirmed not in ('captured', 'authorized'):
        raise ApiError('not_confirmed', 'PayU has not confirmed this payment yet.', 503)      # PayU retries
    billing.settle(conn, purchase['user_id'], purchase['id'], found)
    return kind, 'applied' if _once(conn, key, purchase, 'payu.' + kind) else 'duplicate', purchase['id']


def register(app, get_db):
    from flask import jsonify, request

    @app.post('/api/v1/payments/payu/webhook')
    def payu_webhook():
        import billing_api
        conn = get_db()
        try:
            kind, outcome, purchase_id = handle(conn, parse(request))
        except ApiError as refused:
            billing_api.webhook_failure(refused.code, refused.status, provider='payu')
            if refused.code == 'invalid_signature':
                import payment_guard
                payment_guard.record(conn, None, 'webhook_signature_invalid')
            if refused.status >= 500 or auth_sessions.throttle(conn, ['payu-refused'], 60, 3600):   # junk cannot fill the log
                record(conn, 'payu', 'unknown', refused.code, refused.status)
            return jsonify(error=refused.message, code=refused.code), refused.status
        except Exception as error:
            billing_api.webhook_failure('internal_error', 500, type(error).__name__, provider='payu')
            raise
        record(conn, 'payu', kind, outcome, 200, purchase_id)
        return jsonify(received=True)
