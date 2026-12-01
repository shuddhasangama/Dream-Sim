"""payments-verify A5: Admin › Payments (owner only; every view and action audited by the
admin app). Members appear by an opaque id; no card data, UPI ids, keys, signatures or
provider text are ever read or returned. Refunds are full refunds with a reason; the
entitlement is removed on refund (billing_service.apply_refund)."""
import billing_catalog as catalog
import billing_service
import db
from api_contract import ApiError

FILTER = {'status': {'paid', 'refunded', 'pending', 'failed', 'cancelled', 'not_completed'},
          'product': set(catalog.PRODUCTS), 'mode': set(catalog.MODES)}


def _status(row):
    if row['refund_status'] == 'processed':
        return 'refunded'
    if row['refund_status'] in ('requested', 'pending'):
        return 'refund_pending'
    if row['payment_status'] == 'captured':
        return 'cancelled' if row['product'] == 'guru' and row['status'] == 'cancelled' else 'paid'
    if row['payment_status'] == 'authorized' or row['status'] in ('creating', 'reconciling'):
        return 'pending'
    if row['last_outcome'] == 'failed':
        return 'failed'
    return 'not_completed'


def listing(conn, filters=None):
    filters = filters or {}
    for key, value in filters.items():
        if key not in FILTER or value not in FILTER[key]:
            raise ApiError('validation_error', 'Unknown filter.')
    rows = [r for r in db.fetch_all(conn, 'BillingPurchase') if r['status'] not in ('quoted', 'create_failed')]
    out = []
    for r in sorted(rows, key=lambda r: (r['created_at'], r['id']), reverse=True):
        state = _status(r)
        if filters.get('status') and filters['status'] != state:
            continue
        if filters.get('product') and filters['product'] != r['product']:
            continue
        if filters.get('mode') and filters['mode'] != r['mode']:
            continue
        out.append({'id': r['id'], 'member': r['user_id'], 'product': r['product'], 'amount': r['amount'], 'currency': r['currency'],
                    'mode': r['mode'], 'test_payment': r['mode'] != 'live', 'status': state, 'created_at': r['created_at'],
                    'updated_at': r['updated_at'], 'paid_until': r['paid_until'] if r['product'] == 'guru' else None,
                    'subscription_status': r.get('subscription_status') if r['product'] == 'guru' else None,
                    'refund_reason': r.get('refund_reason'),
                    'can_refund': state == 'paid' and r['product'] != 'guru' and r['mode'] == catalog.mode()})
        if len(out) >= 300:
            break
    totals = {}
    for item in out:
        if item['status'] == 'paid':
            totals[item['product']] = totals.get(item['product'], 0) + item['amount']
    import payment_guard
    # full-journey (section 5): when the last Razorpay webhook arrived (a BillingEvent row), or never.
    last = db.fetch_all(conn, 'BillingEvent')
    webhook_at = max((r['received_at'] for r in last if r.get('received_at')), default=None)
    return {'payments': out, 'paid_totals': totals, 'mode': catalog.mode(), 'test_mode': catalog.mode() != 'live',
            'webhook_last_received_at': webhook_at, 'results': len(out),
            'webhook_hint': None if webhook_at else 'No Razorpay webhook has arrived yet. In Razorpay › Webhooks, point a webhook at /billing/webhooks/razorpay with RAZORPAY_WEBHOOK_SECRET, then make a test payment.',
            'abuse_24h': payment_guard.counters(conn)}


def refund(conn, purchase_id, reason, actor):
    if not isinstance(purchase_id, str) or not 1 <= len(purchase_id) <= 64:
        raise ApiError('validation_error', 'Choose a payment.')
    if not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 300:
        raise ApiError('validation_error', 'Give a reason of 5 to 300 characters.')
    result = billing_service.refund(conn, purchase_id, reason=reason.strip(), actor=actor)
    return {'id': purchase_id, 'refund_status': result['refund_status'], 'status': result['status']}
