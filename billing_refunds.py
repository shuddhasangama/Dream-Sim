"""Refunds through either gateway: full or partial, each one recorded BEFORE the gateway is called.

A BillingRefund row is the promise "this much, once". Its token goes to the gateway, so when an
answer is lost the refund is looked up by that token and never sent again. One refund of a purchase
runs at a time and the total can never pass what was paid.

A partial refund keeps what the payment unlocked. Once everything is refunded the purchase is
'refunded', the entitlement ends and the step locks again, exactly as a full refund always did.
"""
import time
import uuid

import db
import planning_service as planning
from api_contract import ApiError

OPEN = ('requested', 'pending')
MINIMUM_PAISE = 100        # neither gateway refunds less than one rupee


def rows(conn, purchase_id):
    return sorted(db.fetch_all(conn, 'BillingRefund', purchase_id=purchase_id), key=lambda r: (r['created_at'], r['id']))


def refunded(conn, purchase_id, statuses=('processed',)):
    return sum(r['amount'] for r in rows(conn, purchase_id) if r['status'] in statuses)


def remaining(conn, purchase):
    """Paise that can still be refunded (0 unless the payment was captured and is not fully refunded)."""
    if purchase['payment_status'] != 'captured' or purchase['refund_status'] not in ('none', 'failed'):
        return 0
    return max(0, purchase['amount'] - refunded(conn, purchase['id'], ('processed', *OPEN)))


def _set(conn, refund_id, **fields):
    import auth_sessions
    fields['updated_at'] = int(time.time())
    auth_sessions.sql(conn, 'UPDATE "BillingRefund" SET ' + ','.join(f'{key}=?' for key in fields) + ' WHERE id=?',
                      (*fields.values(), refund_id))


def reserve(conn, purchase, amount, reason, actor, key):
    """Inside the member's billing transaction: the BillingRefund row of this request. The same key
    returns the same refund."""
    import billing_service as billing
    existing = db.fetch_one(conn, 'BillingRefund', id=key) if key else None
    if existing:
        if existing['purchase_id'] != purchase['id'] or (amount is not None and existing['amount'] != amount):
            raise ApiError('idempotency_conflict', 'This refund request was already used. Start again.', 409)
        return existing, False
    if purchase['payment_status'] != 'captured' or purchase['refund_status'] not in ('none', 'failed'):
        raise ApiError('refund_unavailable', 'Refund is unavailable or already requested.', 409)
    if any(r['status'] in OPEN for r in rows(conn, purchase['id'])):
        raise ApiError('refund_in_progress', 'A refund for this payment is still being processed. Check its status first.', 409)
    left = remaining(conn, purchase)
    wanted = left if amount is None else amount
    if type(wanted) is not int or not MINIMUM_PAISE <= wanted <= left:
        raise ApiError('refund_amount', 'Enter an amount from ₹1 up to what is left of this payment.', 409)
    stamp = int(time.time())
    row = {'id': key or uuid.uuid4().hex, 'purchase_id': purchase['id'], 'provider': purchase['provider'], 'token': 'r' + uuid.uuid4().hex[:22],
           'amount': wanted, 'status': 'requested', 'provider_refund_id': None, 'reason': (reason or None) and reason[:300],
           'actor': (actor or None) and actor[:128], 'created_at': stamp, 'updated_at': stamp}
    planning.save(conn, 'BillingRefund', row)
    notes = {**({'refund_reason': row['reason']} if row['reason'] else {}), **({'refund_actor': row['actor']} if row['actor'] else {})}
    if wanted == purchase['amount']:
        billing.update(conn, purchase['id'], refund_status='requested', **notes)
    elif notes:
        billing.update(conn, purchase['id'], **notes)
    return row, True


def apply(conn, purchase, refund, result):
    """Record what the gateway says about one refund (inside the member's billing transaction)."""
    import billing_service as billing
    import auth_sessions
    status = result.get('status')
    if status not in ('processed', 'pending', 'failed') or refund['status'] == 'processed':
        return
    if result.get('amount') not in (None, refund['amount']):
        raise ApiError('refund_mismatch', 'Refund does not match this purchase.', 409)
    _set(conn, refund['id'], status=status, provider_refund_id=result.get('id') or refund['provider_refund_id'])
    total = refunded(conn, purchase['id'])
    reference = result.get('id') or refund['provider_refund_id'] or purchase['refund_id']
    if total >= purchase['amount']:
        billing.update(conn, purchase['id'], status='refunded', refund_status='processed', refund_id=reference)
        auth_sessions.sql(conn, 'UPDATE "BillingEntitlement" SET active=0 WHERE purchase_id=?', (purchase['id'],))
        billing.settle_charge(conn, purchase, 'refunded')
    elif refund['amount'] == purchase['amount'] and status in ('pending', 'failed'):
        billing.update(conn, purchase['id'], refund_status=status, refund_id=reference)


def find(conn, purchase_id, provider_refund_id=None, token=None):
    return next((r for r in rows(conn, purchase_id) if (provider_refund_id and r['provider_refund_id'] == provider_refund_id)
                 or (token and r['token'] == token)), None)


def adopt(conn, purchase, found):
    """A refund made in the gateway's own dashboard: keep our record in step with it."""
    stamp = int(time.time())
    if type(found.get('amount')) is not int or not 0 < found['amount'] <= purchase['amount'] - refunded(conn, purchase['id']):
        raise ApiError('refund_mismatch', 'Refund does not match this purchase.', 409)
    row = {'id': uuid.uuid4().hex, 'purchase_id': purchase['id'], 'provider': purchase['provider'],
           'token': (found.get('token') or 'x' + uuid.uuid4().hex[:22])[:64], 'amount': found['amount'], 'status': 'requested',
           'provider_refund_id': found.get('id'), 'reason': 'Made in the gateway dashboard', 'actor': 'gateway', 'created_at': stamp, 'updated_at': stamp}
    planning.save(conn, 'BillingRefund', row)
    return row


def refresh(conn, purchase_id):
    """Ask the gateway about every refund that is still open (and, for PayU, pick up refunds made in
    its dashboard). Reads only: nothing is ever refunded here. Returns True when something changed."""
    import billing_service as billing
    purchase = billing.get(conn, purchase_id)
    if not purchase['payment_id'] or purchase['payment_status'] != 'captured':
        return False
    before = [(r['id'], r['status']) for r in rows(conn, purchase_id)]
    waiting = [r for r in rows(conn, purchase_id) if r['status'] in OPEN]
    gateway = billing.gateway_for(purchase)
    answers = [(refund, gateway.refund_status(purchase, refund)) for refund in waiting] if purchase['provider'] != 'payu' else []
    listed = gateway.refunds(purchase) if purchase['provider'] == 'payu' else []
    with billing.transaction(conn, purchase['user_id']):
        for refund, answer in answers:
            if answer:
                apply(conn, billing.get(conn, purchase_id), db.fetch_one(conn, 'BillingRefund', id=refund['id']), answer)
        for found in listed:
            current = billing.get(conn, purchase_id)
            refund = find(conn, purchase_id, found['id'], found['token'])
            if refund is None:
                if found['status'] != 'processed':
                    continue
                refund = adopt(conn, current, found)
            apply(conn, current, refund, found)
    return before != [(r['id'], r['status']) for r in rows(conn, purchase_id)]
