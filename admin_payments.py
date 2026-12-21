"""payments-verify A5: Admin › Payments (owner only; every view and action audited by the
admin app). Members appear by an opaque id; no card data, UPI ids, keys, signatures or
provider text are ever read or returned. Refunds carry a reason and are full or partial; the
entitlement is removed once everything is refunded (billing_refunds). The switches, keys, links and
the webhook log are in payment_admin."""
import re
from datetime import datetime, timedelta, timezone

import billing_catalog as catalog
import billing_service
import db
from api_contract import ApiError

FILTER = {'status': {'paid', 'refunded', 'pending', 'failed', 'cancelled', 'not_completed'},
          'product': set(catalog.PRODUCTS), 'mode': set(catalog.MODES),
          # PayU, the app stores, and an earlier gateway's rows (labelled legacy) so past payments still list.
          'provider': {catalog.PROVIDER, 'google_play', 'apple', *catalog.LEGACY_PROVIDERS}}
IST = timezone(timedelta(hours=5, minutes=30))


def _day(value, end=False):
    """The first second (or, for end, the last) of an India-time day written YYYY-MM-DD."""
    try:
        if not re.fullmatch(r'20[0-9]{2}-[0-9]{2}-[0-9]{2}', value):
            raise ValueError
        start = datetime.strptime(value, '%Y-%m-%d').replace(tzinfo=IST)
    except (ValueError, TypeError):
        raise ApiError('validation_error', 'Choose a valid date.') from None
    return int(start.timestamp()) + (86399 if end else 0)


def _status(row):
    if row['refund_status'] == 'processed':
        return 'refunded'
    if row['refund_status'] in ('requested', 'pending'):
        return 'refund_pending'
    if row['payment_status'] == 'captured':
        return 'cancelled' if row['product'] == 'guru' and row['status'] == 'cancelled' else 'paid'
    if row['payment_status'] == 'authorized' or row['status'] in ('creating', 'reconciling') or row['last_outcome'] == 'pending':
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
    filters = dict(filters or {})
    first, last, members = filters.pop('from', None), filters.pop('to', None), filters.pop('members', None)     # members: user ids
    first, last = _day(first) if first else None, _day(last, end=True) if last else None
    if first and last and first > last:
        raise ApiError('validation_error', 'The From date is after the To date.')
    for key, value in filters.items():
        if key not in FILTER or value not in FILTER[key]:
            raise ApiError('validation_error', 'Unknown filter.')
    rows = [r for r in db.fetch_all(conn, 'BillingPurchase') if r['status'] not in ('quoted', 'create_failed')]
    out, phones = [], {}
    partial = {}
    for r in db.fetch_all(conn, 'BillingRefund'):
        if r['status'] == 'processed':
            partial[r['purchase_id']] = partial.get(r['purchase_id'], 0) + r['amount']
    for r in sorted(rows, key=lambda r: (r['created_at'], r['id']), reverse=True):
        state = _status(r)
        if filters.get('status') and filters['status'] != state:
            continue
        if filters.get('product') and filters['product'] != r['product']:
            continue
        if filters.get('mode') and filters['mode'] != r['mode']:
            continue
        if filters.get('provider') and filters['provider'] != r['provider']:
            continue
        if (first and r['created_at'] < first) or (last and r['created_at'] > last) or (members is not None and r['user_id'] not in members):
            continue
        out.append({'id': r['id'], 'member': r['user_id'], 'phone': _phone(conn, r['user_id'], phones), 'product': r['product'], 'amount': r['amount'], 'currency': r['currency'],
                    'mode': r['mode'], 'test_payment': r['mode'] != 'live', 'status': state, 'created_at': r['created_at'],
                    'updated_at': r['updated_at'], 'paid_until': r['paid_until'] if r['product'] == 'guru' else None,
                    'subscription_status': r.get('subscription_status') if r['product'] == 'guru' else None,
                    'refund_reason': r.get('refund_reason'), 'provider': r['provider'], 'provider_name': catalog.provider_name(r['provider']),
                    'legacy': r['provider'] in catalog.LEGACY_PROVIDERS,
                    'refunded_amount': partial.get(r['id'], r['amount'] if state == 'refunded' else 0),
                    'duplicate': r.get('last_error_code') == 'DUPLICATE_PAYMENT',
                    'can_refund': refund_note(r, state) is None,
                    # admin-fixes: the member's receipt, as the admin sees it (no card or UPI details)
                    'receipt': state in ('paid', 'refunded', 'cancelled'), 'receipt_number': receipt_number(r),
                    'payment_reference': masked_reference(r.get('payment_id')),
                    # Payments polish: "Started" = order created, "Paid" = the gateway confirmed (never the refund time).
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
    # full-journey (section 5): when the last payment webhook arrived (a BillingEvent row), or never.
    last = db.fetch_all(conn, 'BillingEvent')
    webhook_at = max((r['received_at'] for r in last if r.get('received_at')), default=None)
    return {'payments': out, 'paid_totals': totals, 'summary': summary,
            'rule': 'One card per payment. Started = order created; Paid = the gateway confirmed. Totals add the payments listed, test and live apart.', 'mode': catalog.mode(), 'test_mode': catalog.mode() != 'live',
            'webhook_last_received_at': webhook_at, 'results': len(out),
            'webhook_hint': None if webhook_at else 'No payment webhook has arrived yet. In the PayU dashboard (Webhooks), point the payment and refund webhooks at /api/v1/payments/payu/webhook on the app server.',
            'prices': [{'product': k, 'label': v['label'], 'amount': v['amount']} for k, v in catalog.catalogue().items()],
            'provider_names': {p: catalog.provider_name(p) for p in sorted(FILTER['provider'])}, 'legacy_providers': sorted(catalog.LEGACY_PROVIDERS),
            'abuse_24h': payment_guard.counters(conn)}


def receipt_number(row):
    """The member's receipt number (same rule as pay_service.receipt)."""
    return 'DS-' + row['id'][:10].upper()


def masked_reference(payment_id):
    """A gateway payment id for the admin: prefix and last four only (pay_…8F2k, or …4521 for PayU)."""
    if not isinstance(payment_id, str) or not payment_id:
        return None
    prefix, _, rest = payment_id.partition('_')
    return (prefix + '_…' + rest[-4:]) if rest else '…' + payment_id[-4:]


def refund_note(row, state):
    """Why a payment cannot be refunded here, in plain words (None when it can)."""
    if state == 'paid' and row['product'] != 'guru' and row['provider'] == catalog.PROVIDER and row['mode'] == catalog.mode():
        return None
    if state in ('refunded', 'refund_pending'):
        return 'Already refunded.' if state == 'refunded' else 'A refund is already in progress.'
    if state != 'paid':
        return 'Only a completed payment can be refunded.'
    if row['product'] == 'guru':
        return "Guru subscriptions are cancelled from the member's app, not refunded here."
    if row['provider'] != catalog.PROVIDER:
        return f'Paid through {catalog.provider_name(row["provider"])}: it cannot be refunded here.'
    return f'Paid in {row["mode"]} mode; billing is now in {catalog.mode()} mode, so it is refunded from the gateway dashboard.'


def receipt(conn, purchase_id):
    """admin-fixes: the same receipt the member sees in Settings › Payments, for the owner. The
    gateway payment id is masked; there are no card or UPI details in a receipt."""
    import pay_service
    if not isinstance(purchase_id, str) or not 1 <= len(purchase_id) <= 64:
        raise ApiError('validation_error', 'Choose a payment.')
    row = db.fetch_one(conn, 'BillingPurchase', id=purchase_id)
    if not row:
        raise ApiError('not_found', 'Payment not found.', 404)
    result = pay_service.receipt(conn, row['user_id'], purchase_id)
    return {**result, 'payment_reference': masked_reference(result.get('payment_reference')), 'member': row['user_id']}


def stuck(conn, user_id):
    """Fix 3: the member's payments still shown to them as 'Confirming your payment' (this billing mode)."""
    import pay_service
    import payment_gateway
    rows = [r for r in db.fetch_all(conn, 'BillingPurchase', user_id=user_id)
            if r['mode'] == catalog.mode() and r['provider'] in payment_gateway.ONE_TIME
            and (pay_service._unconfirmed(r) or (r['payment_status'] == 'authorized' and r['refund_status'] == 'none'))]
    return [{'id': r['id'], 'product': r['product'], 'amount': r['amount'], 'started_at': pay_service._started_at(r),
             'authorized': r['payment_status'] == 'authorized'} for r in sorted(rows, key=lambda r: r['created_at'], reverse=True)]


def clear_stuck(conn, user_id, reason, actor):
    """Fix 3 (owner/support, audited by the caller): clear a payment stuck at 'Confirming your payment' so the
    member can start a fresh one. Each order is asked about at PayU first: one that went through is credited
    instead (never a second charge). An order PayU reports as authorised holds the member's money and is never
    cleared here. Returns {'cleared': n, 'paid': bool, 'authorized': n}."""
    import admin_reason
    import pay_service
    reason = admin_reason.clean(reason, 'payment_clear')
    found = stuck(conn, user_id)
    if not found:
        raise ApiError('nothing_to_clear', 'This member has no payment waiting to be confirmed.', 409)
    held = sum(1 for r in found if r['authorized'])
    groups = {(r['product'], r['scope_id']) for r in db.fetch_all(conn, 'BillingPurchase', user_id=user_id)
              if r['id'] in {x['id'] for x in found if not x['authorized']}}
    if not groups:
        raise ApiError('payment_authorized', 'PayU holds an authorised payment for this member. Check it in the PayU dashboard; it cannot be cleared here.', 409)
    cleared = []
    for product, scoped in sorted(groups):
        cleared += pay_service.expire_unconfirmed(conn, user_id, product, scoped, force=True, actor=actor, reason=reason)
    paid = any(r['payment_status'] == 'captured' for r in db.fetch_all(conn, 'BillingPurchase', user_id=user_id)
               if r['id'] in {x['id'] for x in found})
    return {'cleared': len(cleared), 'paid': paid, 'authorized': held}


def refund(conn, purchase_id, reason, actor, amount=None, key=None):
    if not isinstance(purchase_id, str) or not 1 <= len(purchase_id) <= 64:
        raise ApiError('validation_error', 'Choose a payment.')
    # quick-fixes bug 3 (owner, 2 Dec): optional reason, default stored when empty, at most 1,000 characters.
    import admin_reason
    reason = admin_reason.clean(reason, 'refund')
    if amount is not None and (type(amount) is not int or amount <= 0):
        raise ApiError('validation_error', 'Enter the amount to refund.')
    if key is not None and not (isinstance(key, str) and re.fullmatch(r'[a-f0-9]{32}', key)):
        raise ApiError('validation_error', 'Start the refund again.')
    row = db.fetch_one(conn, 'BillingPurchase', id=purchase_id)
    if row and row['product'] == 'guru':
        raise ApiError('refund_unavailable', "Subscriptions are cancelled from the member's app, not refunded here.", 409)
    if row and row['provider'] != catalog.PROVIDER:
        raise ApiError('refund_unavailable', f'Paid through {catalog.provider_name(row["provider"])}: it cannot be refunded here.', 409)
    result = billing_service.refund(conn, purchase_id, reason=reason, actor=actor, amount=amount, key=key)
    import billing_refunds
    entries = billing_refunds.rows(conn, purchase_id)
    return {'id': purchase_id, 'refund_status': result['refund_status'] if result['refund_status'] != 'none' else entries[-1]['status'], 'status': result['status'],
            'refunded_amount': sum(r['amount'] for r in entries if r['status'] == 'processed')}
