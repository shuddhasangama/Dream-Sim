"""Payment links an owner makes in Admin for one member and one step.

The link carries a random token; only its SHA-256 is stored, so the link is shown once, when it is
made. Opening it creates (or reuses) that member's own order through pay_service and shows the normal
hosted checkout. Amount, product and member come from the saved row, never from the link. It can be
withdrawn, it expires, and a step that is already paid simply says so.
"""
import hashlib
import os
import re
import secrets
import time

import billing_catalog as catalog
import billing_service as billing
import db
import launch_controls
import pay_service
import planning_service as planning
from api_contract import ApiError

HOURS = (1, 24, 72, 168)
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')


def _id(token):
    return hashlib.sha256(token.encode()).hexdigest()


def origin():
    """The member service's public https origin (the admin service has its own address)."""
    value = (os.environ.get('DHASHU_PAY_PUBLIC_ORIGIN') or os.environ.get('AUTH_PUBLIC_ORIGIN') or '').strip().rstrip('/')
    return value if re.fullmatch(r'https://[A-Za-z0-9.-]{3,200}(:[0-9]{2,5})?', value) else None


def reference_for(conn, uid, product):
    """The member's current pair, couple or unpaid fee for a product (None for their own purchases)."""
    if product in ('verification', 'guru'):
        return None
    if product in ('date_mechanics', 'relationship_entry'):
        pairs = db.fetch_all(conn, 'LockIn', user_a=uid, status='active') + db.fetch_all(conn, 'LockIn', user_b=uid, status='active')
        found = pairs[0]['id'] if len(pairs) == 1 else None
    elif product == 'engagement_marriage':
        couples = db.fetch_all(conn, 'Couple', partner_a_id=uid) + db.fetch_all(conn, 'Couple', partner_b_id=uid)
        open_ones = [c for c in couples if not db.fetch_all(conn, 'Exit', couple_id=c['id'])]
        found = open_ones[0]['id'] if len(open_ones) == 1 else None
    else:
        charges = [c for c in db.fetch_all(conn, 'DateCharge', user_id=uid) if c['status'] == 'pending']
        found = charges[0]['dateplan_id'] if charges else None
    if not found:
        raise ApiError('nothing_to_pay', 'This member has nothing to pay for that step right now.', 409)
    return found


def create(conn, uid, product, hours, actor):
    """{'url', 'expires_at', ...}. The url is returned here only; it cannot be read again."""
    if product not in catalog.PRODUCTS:
        raise ApiError('unknown_product', 'Unknown product.')
    if hours not in HOURS:
        raise ApiError('validation_error', 'Choose how long the link works: 1 hour, 1 day, 3 days or 7 days.')
    if catalog.payment_bypass() or catalog.mode() not in catalog.CHECKOUT_MODES:
        raise ApiError('billing_disabled', 'Payments are not switched on, so a link would not work.', 409)
    launch_controls.require_checkout(product)
    if not db.fetch_one(conn, 'User', id=uid):
        raise ApiError('not_found', 'Member not found.', 404)
    base = origin()
    if not base:
        raise ApiError('origin_missing', 'Set DHASHU_PAY_PUBLIC_ORIGIN on the admin service first (the app server address).', 409)
    reference = reference_for(conn, uid, product)
    state = pay_service.status(conn, uid, product, reference)
    if state['state'] in ('paid', 'waiting_for_match', 'not_required'):
        raise ApiError('already_paid', 'This member has already paid for that step.', 409)
    token, now = secrets.token_urlsafe(32), int(time.time())
    row = {'id': _id(token), 'user_id': uid, 'product': product, 'reference_id': reference, 'purchase_id': None, 'created_by': actor,
           'created_at': now, 'expires_at': now + hours * 3600, 'revoked_at': None}
    with billing.transaction(conn, uid):
        planning.save(conn, 'PaymentLink', row)
    return {'id': row['id'], 'url': base + '/pay/link/' + token, 'product': product, 'label': state['label'], 'amount': state['amount'],
            'expires_at': row['expires_at']}


def revoke(conn, link_id):
    import auth_sessions
    with auth_sessions.transaction(conn):
        changed = auth_sessions.sql(conn, 'UPDATE "PaymentLink" SET revoked_at=? WHERE id=? AND revoked_at IS NULL', (int(time.time()), link_id))
    if changed.rowcount != 1:
        raise ApiError('not_found', 'This link was not found or is already withdrawn.', 404)


def open_link(conn, token):
    """The hosted checkout path for a live link."""
    gone = ApiError('not_found', 'This payment link has expired or was withdrawn. Ask DhaShu support for a new one.', 404)
    row = db.fetch_one(conn, 'PaymentLink', id=_id(token)) if isinstance(token, str) and TOKEN.fullmatch(token) else None
    if not row or row['revoked_at'] or row['expires_at'] < time.time():
        raise gone
    result = pay_service.create_order(conn, row['user_id'], row['product'], row['reference_id'], 'link-' + row['id'][:40])
    pid = result.get('purchase_id')
    if pid and pid != row['purchase_id']:
        import auth_sessions
        with auth_sessions.transaction(conn):
            auth_sessions.sql(conn, 'UPDATE "PaymentLink" SET purchase_id=? WHERE id=?', (pid, row['id']))
    if result.get('checkout_path'):
        return result['checkout_path']
    if result['state'] in ('already_paid', 'paid', 'waiting_for_match'):
        raise ApiError('already_paid', 'This is already paid. Nothing more to pay.', 409)
    raise ApiError('payment_pending', 'An earlier payment is still being confirmed. Please check again in a few minutes.', 409)
