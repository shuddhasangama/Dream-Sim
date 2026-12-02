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


def _phone(conn, uid, cache):
    """Masked phone for the member link (98••••21), or None. Never the full number."""
    if uid not in cache:
        try:
            import bgv_repair
            cache[uid] = bgv_repair._masked_phone(conn, uid)
        except Exception:   # noqa: BLE001 - no key or no account: no phone shown
            cache[uid] = None
    return cache[uid]


def listing(conn, filters=None):
    filters = filters or {}
    for key, value in filters.items():
        if key not in FILTER or value not in FILTER[key]:
            raise ApiError('validation_error', 'Unknown filter.')
    rows = [r for r in db.fetch_all(conn, 'BillingPurchase') if r['status'] not in ('quoted', 'create_failed')]
    out, phones = [], {}
    for r in sorted(rows, key=lambda r: (r['created_at'], r['id']), reverse=True):
        state = _status(r)
        if filters.get('status') and filters['status'] != state:
            continue
        if filters.get('product') and filters['product'] != r['product']:
            continue
        if filters.get('mode') and filters['mode'] != r['mode']:
            continue
        out.append({'id': r['id'], 'member': r['user_id'], 'phone': _phone(conn, r['user_id'], phones), 'product': r['product'], 'amount': r['amount'], 'currency': r['currency'],
                    'mode': r['mode'], 'test_payment': r['mode'] != 'live', 'status': state, 'created_at': r['created_at'],
                    'updated_at': r['updated_at'], 'paid_until': r['paid_until'] if r['product'] == 'guru' else None,
                    'subscription_status': r.get('subscription_status') if r['product'] == 'guru' else None,
                    'refund_reason': r.get('refund_reason'),
                    'can_refund': state == 'paid' and r['product'] != 'guru' and r['mode'] == catalog.mode(),
                    # admin-fixes: the member's receipt, as the admin sees it (no card or UPI details)
                    'receipt': state in ('paid', 'refunded', 'cancelled'), 'receipt_number': receipt_number(r),
                    'payment_reference': masked_reference(r.get('payment_id')),
                    # Payments polish: "Started" = order created, "Paid" = Razorpay confirmed (never the refund time).
                    'started_at': r['created_at'], 'paid_at': billing_service.paid_at(conn, r) if state in ('paid', 'refunded', 'cancelled') else None,
                    'refund_note': refund_note(r, state)})
        if len(out) >= 300:
            break
    # Payments polish: totals chips, test and live apart (amounts in paise; distinct payments).
    summary = {group: {'test': {'count': 0, 'amount': 0}, 'live': {'count': 0, 'amount': 0}} for group in ('paid', 'refunded', 'open')}
    for item in out:
        group = 'paid' if item['status'] in ('paid', 'cancelled') else 'refunded' if item['status'] in ('refunded', 'refund_pending') else 'open'
        cell = summary[group]['live' if item['mode'] == 'live' else 'test']
        cell['count'] += 1; cell['amount'] += item['amount']
    totals = {}
    for item in out:
        if item['status'] == 'paid':
            totals[item['product']] = totals.get(item['product'], 0) + item['amount']
    import payment_guard
    # full-journey (section 5): when the last Razorpay webhook arrived (a BillingEvent row), or never.
    last = db.fetch_all(conn, 'BillingEvent')
    webhook_at = max((r['received_at'] for r in last if r.get('received_at')), default=None)
    return {'payments': out, 'paid_totals': totals, 'summary': summary,
            'rule': 'One card per payment. Started = order created; Paid = Razorpay confirmed. Totals add the payments listed, test and live apart.', 'mode': catalog.mode(), 'test_mode': catalog.mode() != 'live',
            'webhook_last_received_at': webhook_at, 'results': len(out),
            'webhook_hint': None if webhook_at else 'No Razorpay webhook has arrived yet. In Razorpay › Webhooks, point a webhook at /billing/webhooks/razorpay with RAZORPAY_WEBHOOK_SECRET, then make a test payment.',
            'abuse_24h': payment_guard.counters(conn)}


def receipt_number(row):
    """The member's receipt number (same rule as pay_service.receipt)."""
    return 'DS-' + row['id'][:10].upper()


def masked_reference(payment_id):
    """Razorpay payment id for the admin: prefix and last four only (pay_…8F2k)."""
    if not isinstance(payment_id, str) or not payment_id:
        return None
    prefix, _, rest = payment_id.partition('_')
    return (prefix + '_…' + rest[-4:]) if rest else '…' + payment_id[-4:]


def refund_note(row, state):
    """Why a payment cannot be refunded here, in plain words (None when it can)."""
    if state == 'paid' and row['product'] != 'guru' and row['mode'] == catalog.mode():
        return None
    if state in ('refunded', 'refund_pending'):
        return 'Already refunded.' if state == 'refunded' else 'A refund is already in progress.'
    if state != 'paid':
        return 'Only a completed payment can be refunded.'
    if row['product'] == 'guru':
        return "Guru subscriptions are cancelled from the member's app, not refunded here."
    return f'Paid in {row["mode"]} mode; billing is now in {catalog.mode()} mode, so it is refunded from the Razorpay dashboard.'


def receipt(conn, purchase_id):
    """admin-fixes: the same receipt the member sees in Settings › Payments, for the owner. The
    Razorpay payment id is masked; there are no card or UPI details in a receipt."""
    import pay_service
    if not isinstance(purchase_id, str) or not 1 <= len(purchase_id) <= 64:
        raise ApiError('validation_error', 'Choose a payment.')
    row = db.fetch_one(conn, 'BillingPurchase', id=purchase_id)
    if not row:
        raise ApiError('not_found', 'Payment not found.', 404)
    result = pay_service.receipt(conn, row['user_id'], purchase_id)
    return {**result, 'payment_reference': masked_reference(result.get('payment_reference')), 'member': row['user_id']}


def refund(conn, purchase_id, reason, actor):
    if not isinstance(purchase_id, str) or not 1 <= len(purchase_id) <= 64:
        raise ApiError('validation_error', 'Choose a payment.')
    # quick-fixes bug 3 (owner, 2 Dec): optional reason, default stored when empty, at most 1,000 characters.
    import admin_reason
    reason = admin_reason.clean(reason, 'refund')
    result = billing_service.refund(conn, purchase_id, reason=reason, actor=actor)
    return {'id': purchase_id, 'refund_status': result['refund_status'], 'status': result['status']}
