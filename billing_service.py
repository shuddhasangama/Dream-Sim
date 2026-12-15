"""Durable payment orchestration; provider IO never runs inside a DB transaction."""
from contextlib import contextmanager
import launch_controls
import json
import hashlib
import os
import re
import time
import uuid
import db
import auth_sessions
import provider_jobs
import planning_service as planning
from api_contract import ApiError
import billing_catalog as catalog
from billing_razorpay import Razorpay, verify_webhook

sql = auth_sessions.sql


@contextmanager
def transaction(conn, *user_ids):
    """Billing writes for these members, serialised on exactly their User rows
    (db.lock_user_rows, sorted) instead of a table-wide LOCK TABLE that made every
    member's checkout wait for every other's. All purchase state is per member, so the
    member lock is enough for "one live purchase per product and scope"; provider
    events are additionally made idempotent by their unique BillingEvent key."""
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, *user_ids)
        yield


def get(conn, pid, uid=None):
    row = db.fetch_one(conn, 'BillingPurchase', id=pid)
    if not row or (uid is not None and row['user_id'] != uid):
        raise ApiError('not_found', 'Payment not found.', 404)
    return row


def mark_captured(price_json, now=None):
    try:
        price = json.loads(price_json or '{}')
    except (TypeError, ValueError):
        price = {}
    if not isinstance(price, dict):
        price = {}
    price.setdefault('captured_at', int(now or time.time()))
    return json.dumps(price)


CAPTURE_EVENTS = ('payment.captured', 'order.paid', 'subscription.charged')


def paid_at(conn, row):
    """When the payment was confirmed (Razorpay capture), or None if it never was. Older rows without
    the recorded time use their first capture webhook, then (never refunded) their last update."""
    if row.get('payment_status') != 'captured' and row.get('status') not in ('paid', 'refunded', 'cancelled'):
        return None
    try:
        captured = json.loads(row.get('price_json') or '{}').get('captured_at')
    except (TypeError, ValueError, AttributeError):
        captured = None
    if isinstance(captured, int) and captured > 0:
        return captured
    events = [e['received_at'] for e in db.fetch_all(conn, 'BillingEvent', purchase_id=row['id']) if e.get('kind') in CAPTURE_EVENTS and e.get('received_at')]
    if events:
        return min(events)
    return row['updated_at'] if (row.get('refund_status') or 'none') == 'none' else None


def update(conn, pid, **fields):
    fields['updated_at'] = int(time.time())
    sql(conn, 'UPDATE "BillingPurchase" SET '+','.join('"'+key+'"=?' for key in fields)+' WHERE id=?',
        (*fields.values(), pid))


def scope(conn, uid, product, reference):
    if not db.fetch_one(conn, 'User', id=uid):
        raise ApiError('not_found', 'User not found.', 404)
    if product=='verification' and __import__('discovery').enabled():
        import discovery
        readiness=discovery.market(conn,discovery.member(conn,uid).get('city'))
        if readiness.get('paused') or not all(readiness.get(k) for k in ('discovery','verification','payments')):
            raise ApiError('city_not_ready','Explore REACH now. Paid verification opens when your city is ready.',409)
    if product in ('verification', 'guru'):
        if reference not in (None, '', uid):
            raise ApiError('invalid_scope', 'This purchase belongs to the signed-in user.')
        return uid
    if product in ('date_mechanics', 'relationship_entry'):
        planning.pair(conn, uid, reference)
        return planning.availability_scope(conn, reference) if product == 'date_mechanics' else reference
    if product == 'engagement_marriage':
        couple = db.fetch_one(conn, 'Couple', id=reference)
        if not couple or uid not in (couple['partner_a_id'], couple['partner_b_id']):
            raise ApiError('not_found', 'Couple not found.', 404)
        return reference
    if product == 'late_cancellation':
        charge(conn, uid, reference)
        return reference
    raise ApiError('unknown_product', 'Unknown product.')


def charge(conn, uid, reference):
    """The member's own late-cancellation charge for this date (anyone else's is 'not found')."""
    row = db.fetch_one(conn, 'DateCharge', dateplan_id=reference) if isinstance(reference, str) and reference else None
    if not row or row['user_id'] != uid:
        raise ApiError('not_found', 'There is no fee to pay for this date.', 404)
    return row


def amount_due(conn, uid, product, reference):
    """Paise for this purchase: the catalogue price, or for a late cancellation the amount recorded
    when the date was cancelled (a later price change never alters an existing charge)."""
    if product != 'late_cancellation':
        return catalog.amount(product)
    recorded = int(round(float(charge(conn, uid, reference)['amount_inr']) * 100))
    return recorded if recorded >= 100 else catalog.amount(product)


def settle_charge(conn, row, status):
    """Keep DateCharge in step with its purchase ('paid', or 'refunded' once all of it went back)."""
    if row['product'] == 'late_cancellation':
        sql(conn, 'UPDATE "DateCharge" SET status=? WHERE dateplan_id=? AND user_id=?', (status, row['scope_id'], row['user_id']))


def gateway_for(row):
    """The gateway that made this purchase, whichever one is active now."""
    import payment_gateway
    return payment_gateway.by_name(row['provider']) if row['provider'] == 'payu' else payment_gateway.RazorpayGateway(Razorpay())


def quote(conn, uid, product, reference, channel):
    launch_controls.require_checkout(product)
    provider = catalog.route(channel)
    if product == 'late_cancellation':
        raise ApiError('app_checkout_required', 'Pay this fee from Settings in the app.', 409)
    price = catalog.price(uid, product)
    scoped = scope(conn, uid, product, reference)
    pid = uuid.uuid4().hex
    now = int(time.time())
    with transaction(conn, uid):
        planning.save(conn, 'BillingPurchase', {
            'id': pid, 'user_id': uid, 'product': product, 'scope_id': scoped,
            'reference_id': reference or uid, 'mode': price['mode'], 'provider': provider,
            'amount': price['amount'], 'currency': price['currency'], 'price_json': json.dumps(price),
            'status': 'quoted', 'payment_status': 'unpaid', 'refund_status': 'none',
            'created_at': now, 'updated_at': now, 'expires_at': now+900,
        })
    return public(get(conn, pid))


def public(row):
    price = json.loads(row['price_json'])
    return {key: row[key] for key in ('id','product','scope_id','amount','currency','mode','status',
            'payment_status','refund_status','expires_at','paid_until','cancel_requested')} | {
        'label': price['label'], 'recurring': price['recurring'], 'catalog_amount': price['catalog_amount'],
        'price_version': price['version'], 'test_price': row['mode'] != 'live', 'test_payment': row['mode'] != 'live',
        'subscription_cycles': catalog.GURU_CYCLES if price['recurring'] else None}


def checkout(conn, uid, pid, accept_recurring=False):
    launch_controls.require_checkout(get(conn,pid,uid)["product"])
    gateway = Razorpay()  # validate credentials BEFORE reserving an attempt
    with transaction(conn, uid):
        row = get(conn, pid, uid)
        if row['mode'] != catalog.mode():
            raise ApiError('environment_mismatch', 'Create a new quote in the current environment.', 409)
        catalog.price(uid, row['product'])
        if row['status'] != 'quoted':
            return checkout_result(row, gateway)
        if row['expires_at'] < time.time():
            raise ApiError('quote_expired', 'Refresh the payment quote.', 409)
        if scope(conn, uid, row['product'], row['reference_id']) != row['scope_id']:
            raise ApiError('scope_changed', 'The date has changed. Refresh the quote.', 409)
        if row['product'] == 'guru' and accept_recurring is not True:
            raise ApiError('recurring_consent', 'Accept monthly billing until you cancel before continuing.')
        others = db.fetch_all(conn, 'BillingPurchase', user_id=uid, product=row['product'], scope_id=row['scope_id'], mode=row['mode'])
        if any(r['id'] != pid and r['status'] not in ('quoted', 'refunded', 'cancelled', 'failed') for r in others):
            raise ApiError('purchase_exists', 'A purchase already exists for this action. Check its status.', 409)
        update(conn, pid, status='creating')
    try:
        result = gateway.create_subscription(row) if row['product'] == 'guru' else gateway.create_order(row)
        provider_id = result['id']
        if not isinstance(provider_id, str) or not provider_id.replace('_','').isalnum():
            raise ValueError('Invalid provider ID')
        with transaction(conn, uid):
            update(conn, pid, provider_id=provider_id, status='checkout_ready')
    except Exception:
        with transaction(conn, uid):
            update(conn, pid, status='reconciling')
        raise
    return checkout_result(get(conn, pid, uid), gateway)


def checkout_result(row, gateway):
    result = public(row)
    if row['status'] == 'checkout_ready':
        options = {'key': gateway.key, 'name': 'DhaShu', 'description': json.loads(row['price_json'])['label']}
        if row['product'] == 'guru':
            options['subscription_id'] = row['provider_id']
        else:
            options.update(order_id=row['provider_id'], amount=row['amount'], currency=row['currency'])
        result['checkout'] = options
    return result


def grant(conn, row):
    expires = row['paid_until'] if row['product'] == 'guru' else None
    planning.save(conn, 'BillingEntitlement', {'id':row['id'], 'purchase_id':row['id'],
        'user_id':row['user_id'], 'product':row['product'], 'scope_id':row['scope_id'],
        'mode':row['mode'], 'active':1, 'expires_at':expires})


def entitled(conn, uid, product, scoped=None):
    if catalog.mode() == 'disabled':
        return False
    filters = {'user_id': uid, 'product': product, 'mode': catalog.mode()}
    if scoped is not None:
        filters['scope_id'] = scoped
    rows = db.fetch_all(conn, 'BillingEntitlement', **filters)
    return any(r['active'] and (scoped is None or r['scope_id'] == scoped)
               and (r['expires_at'] is None or r['expires_at'] > time.time()) for r in rows)


def legacy_entitled(conn, uid, purpose, scoped):
    """Bridge old stage gates to the new ledger, never to simulated payments."""
    if purpose == 'availability':
        return entitled(conn,uid,'date_mechanics',scoped)
    if purpose == 'agreement':
        plan=db.fetch_one(conn,'DatePlan',id=scoped)
        if not plan:
            return False
        # The active planning cycle is the same one bought before availability.
        return entitled(conn,uid,'date_mechanics',planning.availability_scope(conn,plan['lockin_id']))
    if purpose == 'stage_gate':
        return entitled(conn,uid,'relationship_entry',scoped)
    if purpose == 'guru':
        return entitled(conn,uid,'guru',uid)
    if purpose in ('verification', 'relationship_entry', 'engagement_marriage', 'late_cancellation'):
        return entitled(conn,uid,purpose,scoped)
    return False


FEE_PURPOSES = ('availability', 'agreement', 'stage_gate', 'guru', 'verification', 'relationship_entry', 'engagement_marriage',
                'late_cancellation')


def fee_satisfied(conn, uid, purpose, scoped):
    """The only authority for the historical fee gates (payments-verify adds the
    relationship_entry and engagement_marriage products, scoped to the pair / couple)."""
    if purpose not in FEE_PURPOSES:
        return False
    if not isinstance(uid, str) or not uid or not isinstance(scoped, str) or not scoped:
        return False
    return catalog.payment_bypass() or legacy_entitled(conn, uid, purpose, scoped)


def apply_payment(conn, row, payment, paid_until=None):
    if payment.get('status') != 'captured':
        return
    if (payment.get('amount'), payment.get('currency')) != (row['amount'], row['currency']):
        raise ApiError('payment_mismatch', 'Payment does not match the saved purchase.', 409)
    if not payment.get('id'):
        raise ApiError('payment_mismatch', 'Missing payment reference.', 409)
    import billing_refunds
    back = payment.get('amount_refunded') or 0
    if back and not (back < row['amount'] and back <= billing_refunds.refunded(conn, row['id'], ('processed', *billing_refunds.OPEN))):
        # (A partial refund the owner made here is already recorded and keeps access.)
        # Reconcile dashboard refunds even if the refund webhook was missed.
        # Partial refunds need an explicit entitlement policy: conservatively suspend access.
        update(conn,row['id'],status='refunded',refund_status='processed',payment_id=payment['id'])
        sql(conn,'UPDATE "BillingEntitlement" SET active=0 WHERE purchase_id=?',(row['id'],))
        settle_charge(conn, row, 'refunded')
        return
    if row['refund_status'] != 'none':
        return  # late capture notifications never restore refunded access
    if row['product'] == 'guru' and (not isinstance(paid_until, int) or paid_until <= 0):
        raise ApiError('subscription_period_missing', 'No verified paid subscription period.', 409)
    expiry = max(row['paid_until'] or 0, paid_until or 0) or None
    if row['product'] == 'guru' and (row['paid_until'] or 0) > (paid_until or 0):
        return
    status = 'cancelled' if row['status']=='cancelled' else 'paid'
    extra = {'subscription_status': 'cancelled' if status == 'cancelled' else 'active'} if row['product'] == 'guru' else {}
    first_capture = row['payment_status'] != 'captured'
    if first_capture:
        # Payments polish (owner, 2 Dec): remember WHEN Razorpay confirmed the payment. updated_at moves
        # again on a refund, so it is not the paid time. Kept in price_json: no schema change.
        extra['price_json'] = mark_captured(row.get('price_json'))
    update(conn, row['id'], status=status, payment_status='captured', payment_id=payment['id'], paid_until=expiry,
           last_outcome=None, last_error_code=None, **extra)
    grant(conn, get(conn, row['id']))
    settle_charge(conn, row, 'paid')
    if first_capture:
        _flag_duplicate(conn, row)
        _push_partner_paid(conn, row)


def _flag_duplicate(conn, row):
    """Two captured payments for one step (an old checkout page finished after a new one): nothing more
    is granted and nothing is refunded automatically; the owner is told and can refund one in Admin."""
    others = [r for r in db.fetch_all(conn, 'BillingPurchase', user_id=row['user_id'], product=row['product'], scope_id=row['scope_id'], mode=row['mode'])
              if r['id'] != row['id'] and r['payment_status'] == 'captured' and r['refund_status'] == 'none']
    if others and row['product'] != 'guru':
        update(conn, row['id'], last_error_code='DUPLICATE_PAYMENT')
        import alerts
        alerts.emit('duplicate_payment', provider=row['provider'])


def settle(conn, uid, pid, payments):
    """Apply what a gateway reports for one purchase. Money is only ever credited by apply_payment."""
    with transaction(conn, uid):
        for payment in sorted(payments, key=lambda p: p.get('status') == 'captured'):
            fresh = get(conn, pid)
            state = payment.get('status')
            if state == 'captured':
                apply_payment(conn, fresh, payment, payment.get('paid_until'))
            elif fresh['payment_status'] == 'captured':
                continue
            elif state == 'authorized':
                update(conn, pid, payment_status='authorized', payment_id=payment['id'], last_outcome=None, last_error_code=None)
            elif state == 'pending':
                update(conn, pid, last_outcome='pending', last_error_code=None)
            elif state == 'failed':
                update(conn, pid, last_outcome='cancelled' if payment.get('cancelled') else 'failed', last_error_code=_safe_code(payment.get('error_code')))


# push batch: on a pair product, the partner hears "your match has paid their share" (no names,
# no amounts). Every capture path (app verify, webhook, reconcile) comes through apply_payment.
PARTNER_PAID = {'date_mechanics': 'partner_paid_date', 'relationship_entry': 'partner_paid_relationship',
                'engagement_marriage': 'partner_paid_engagement'}


def _push_partner_paid(conn, row):
    event = PARTNER_PAID.get(row['product'])
    if not event:
        return
    try:
        import pay_service, push_service
        other = pay_service.partner(conn, row['user_id'], row['product'], row['reference_id'])
        if other and not fee_satisfied(conn, other, {'date_mechanics': 'availability'}.get(row['product'], row['product']), row['scope_id']):
            push_service.notify(conn, other, event, row['id'])
    except Exception as error:                     # a push never breaks a payment
        import logging
        logging.warning('push: partner-paid hook skipped code=%s', type(error).__name__)


def reconcile(conn, uid, pid):
    row = get(conn, pid, uid)
    if row['mode'] != catalog.mode():
        raise ApiError('environment_mismatch', 'Use the original billing environment.', 409)
    if not row['provider_id']:
        return public(row)  # ambiguous create: operations must locate the receipt; NEVER retry create
    if row['provider'] == 'payu':
        if row['payment_status'] == 'captured':
            import billing_refunds
            billing_refunds.refresh(conn, pid)
        else:
            settle(conn, uid, pid, gateway_for(row).status(row))
        return public(get(conn, pid, uid))
    gateway = Razorpay()
    if row['refund_id']:
        result = gateway.call('GET', 'refunds/'+row['refund_id'])
        with transaction(conn, uid):
            apply_refund(conn, get(conn,pid), result)
    elif row['product'] != 'guru':
        result = gateway.call('GET', 'orders/'+row['provider_id']+'/payments')
        captured = [p for p in result.get('items', []) if p.get('status') == 'captured' and p.get('order_id') == row['provider_id']]
        with transaction(conn, uid):
            for payment in captured:
                apply_payment(conn, get(conn, pid), payment)
    else:
        subscription = gateway.call('GET','subscriptions/'+row['provider_id'])
        invoices = gateway.call('GET','invoices?subscription_id='+row['provider_id']+'&count=100')
        for invoice in sorted(invoices.get('items',[]),key=lambda x:x.get('billing_end') or 0):
            if invoice.get('subscription_id') != row['provider_id'] or invoice.get('status') != 'paid' or not invoice.get('payment_id'):
                continue
            payment=gateway.call('GET','payments/'+invoice['payment_id'])
            if payment.get('invoice_id') != invoice.get('id'):
                continue
            with transaction(conn, uid):
                apply_payment(conn,get(conn,pid),payment,invoice.get('billing_end'))
        if subscription.get('status') in ('cancelled','completed','expired'):
            with transaction(conn, uid):
                update(conn,pid,status='cancelled')
    return public(get(conn, pid, uid))


def apply_refund(conn, row, refund):
    import billing_refunds
    notes = refund.get('notes') if isinstance(refund.get('notes'), dict) else {}
    known = billing_refunds.find(conn, row['id'], refund.get('id'), notes.get('refund_token'))
    if known and refund.get('payment_id') == row['payment_id']:
        billing_refunds.apply(conn, row, known, refund)
        return
    if refund.get('payment_id') != row['payment_id'] or refund.get('amount') != row['amount']:
        raise ApiError('refund_mismatch', 'Refund does not match this purchase.', 409)
    status = refund.get('status')
    if status == 'processed':
        update(conn, row['id'], status='refunded', refund_status='processed', refund_id=refund['id'])
        sql(conn, 'UPDATE "BillingEntitlement" SET active=0 WHERE purchase_id=?', (row['id'],))
        settle_charge(conn, row, 'refunded')
    elif status in ('pending', 'failed') and row['refund_status'] != 'processed':
        update(conn, row['id'], refund_status=status, refund_id=refund['id'])


def refund(conn, pid, reason=None, actor=None, amount=None, key=None):
    """Operations-only entry point (CLI and the owner's Admin › Payments). Full (amount=None) or partial
    one-time refunds through the gateway that took the payment; never exposed to a member. reason/actor
    are kept for the audit. key makes a repeated request the same refund (billing_refunds)."""
    import billing_refunds
    saved = get(conn, pid)
    gateway = gateway_for(saved)        # credentials checked before anything is reserved
    owner = saved['user_id']
    with transaction(conn, owner):
        row = get(conn,pid)
        if row['mode'] != catalog.mode() or row['product'] == 'guru':
            raise ApiError('refund_unavailable', 'Use provider operations for subscription refunds.', 409)
        entry, new = billing_refunds.reserve(conn, row, amount, reason, actor, key)
    if new:
        # If the answer is lost, 'requested' stays: operations check the status, never submit another refund.
        result = gateway.refund(row, entry)
        with transaction(conn, owner):
            billing_refunds.apply(conn, get(conn,pid), entry, result)
        if result.get('status') == 'failed':
            raise ApiError('refund_failed', 'The payment gateway refused this refund. Nothing was returned to the member.', 409)
    return public(get(conn,pid))


SWEEP_LIMIT = 10


def sweep(conn, now=None):
    """Worker, every few minutes: payments the member started and never came back from (a closed tab, a
    lost webhook) and refunds still open are looked up with their gateway. Reads only at the provider."""
    import logging
    if catalog.mode() not in catalog.CHECKOUT_MODES:
        return 0
    now = int(now or time.time())
    waiting = sql(conn, '''SELECT id, user_id FROM "BillingPurchase" WHERE provider='payu' AND mode=? AND status='checkout_ready'
                           AND payment_status IN ('unpaid','authorized') AND (last_outcome IS NULL OR last_outcome='pending')
                           AND created_at>? AND updated_at<? ORDER BY updated_at LIMIT ?''',
                  (catalog.mode(), now - 2 * 86400, now - 600, SWEEP_LIMIT)).fetchall()
    open_refunds = sql(conn, '''SELECT DISTINCT r.purchase_id AS id, p.user_id AS user_id FROM "BillingRefund" r JOIN "BillingPurchase" p ON p.id=r.purchase_id
                                WHERE r.status IN ('requested','pending') AND p.mode=? AND r.updated_at<? AND r.created_at>? LIMIT ?''',
                       (catalog.mode(), now - 3600, now - 30 * 86400, SWEEP_LIMIT)).fetchall()
    conn.commit()
    done = 0
    for kind, found in (('payment', waiting), ('refund', open_refunds)):
        for item in found:
            item = dict(item)
            try:
                if kind == 'payment':
                    with transaction(conn, item['user_id']):
                        update(conn, item['id'])            # the next pass takes the others first
                    reconcile(conn, item['user_id'], item['id'])
                else:
                    import billing_refunds
                    if not billing_refunds.refresh(conn, item['id']):
                        with transaction(conn, item['user_id']):
                            sql(conn, '''UPDATE "BillingRefund" SET updated_at=? WHERE purchase_id=? AND status IN ('requested','pending')''', (now, item['id']))
                done += 1
            except ApiError as error:
                logging.getLogger('dhashu.billing').warning('%s sweep: code=%s', kind, error.code)
    return done


def cancel_subscription(conn, uid, pid):
    row=get(conn,pid,uid)
    if row['product'] != 'guru' or not row['provider_id'] or row['mode'] != catalog.mode():
        raise ApiError('subscription_unavailable','Subscription unavailable.',409)
    with transaction(conn, uid):
        if get(conn,pid)['cancel_requested']:
            return public(get(conn,pid))
        update(conn,pid,cancel_requested=1)
    Razorpay().call('POST','subscriptions/'+row['provider_id']+'/cancel',{'cancel_at_cycle_end':1})
    return public(get(conn,pid))


EVENT_ID = re.compile(r'[A-Za-z0-9_]{1,64}')
_CODE = re.compile(r'[A-Z0-9_]{1,64}')


def _safe_code(value):
    """A provider error CODE only (e.g. BAD_REQUEST_ERROR); never its description text."""
    return value if isinstance(value, str) and _CODE.fullmatch(value) else None


def event_keys(raw, event_id=None):
    """(key, legacy) for one provider event. key is the unique idempotency key stored
    as BillingEvent.id: Razorpay's X-Razorpay-Event-Id (the same on every retry of an
    event), else the signed body's digest. legacy is the digest every event was stored
    under before, so an event applied before this change is still a duplicate."""
    legacy = hashlib.sha256(raw).hexdigest()
    if isinstance(event_id, str) and EVENT_ID.fullmatch(event_id):
        return 'razorpay:' + event_id, legacy
    return legacy, legacy


def _seen(conn, keys):
    return any(db.fetch_one(conn, 'BillingEvent', id=key) for key in set(keys))


def webhook(conn, raw, signature, event_id=None):
    """Apply one signed Razorpay event at most once. Returns 'duplicate' for an event
    already applied (a silent success: Razorpay retries deliveries), else None."""
    verify_webhook(raw, signature)
    if catalog.mode() == 'disabled':
        raise ApiError('billing_disabled','Billing is disabled.',503)
    try:
        event=json.loads(raw)
        payload=event['payload']
        kind=event['event']
        if not isinstance(payload,dict):
            raise ValueError()
    except (ValueError,KeyError,TypeError):
        raise ApiError('invalid_event','Invalid payment event.') from None
    payment=payload.get('payment',{}).get('entity',{})
    subscription=payload.get('subscription',{}).get('entity',{})
    refund_entity=payload.get('refund',{}).get('entity',{})
    provider_id=subscription.get('id') or payment.get('order_id')
    keys=event_keys(raw, event_id)
    if _seen(conn, keys):
        return 'duplicate'
    rows=db.fetch_all(conn,'BillingPurchase',mode=catalog.mode())
    row=next((r for r in rows if (provider_id and (r['provider_id']==provider_id or (r['provider']=='razorpay_verification_test_link' and json.loads(r['price_json']).get('order_id')==provider_id))) or
              (refund_entity.get('payment_id') and r['payment_id']==refund_entity['payment_id'])),None)
    if row is None:
        # A notification can race create_order's response; retry delivery later.
        if kind in ('payment.captured','order.paid','subscription.charged','refund.processed','refund.failed'):
            raise ApiError('purchase_not_ready','Purchase mapping not ready.',503)
        return None
    with transaction(conn, row['user_id']):
        if _seen(conn, keys):              # a concurrent delivery of this event won the member lock
            return 'duplicate'
        row=get(conn,row['id'])            # fresh under the lock
        if kind in ('payment.captured','order.paid') and row['product'] != 'guru':
            apply_payment(conn,row,payment)
        elif kind == 'subscription.charged' and row['product']=='guru':
            apply_payment(conn,row,payment,subscription.get('current_end'))
        elif kind in ('refund.processed','refund.failed'):
            apply_refund(conn,row,refund_entity)
        elif kind in ('subscription.cancelled','subscription.completed'):
            # Access continues to the end of the paid month (paid_until), then Guru locks.
            update(conn,row['id'],status='cancelled',subscription_status='cancelled')
        elif kind == 'subscription.activated' and row['product'] == 'guru' and row['status'] != 'cancelled':
            update(conn,row['id'],subscription_status='active')
        elif kind in ('subscription.pending','subscription.halted') and row['product'] == 'guru' and row['status'] != 'cancelled':
            # A renewal failed: 3 days of grace from the end of the paid month, with a reminder.
            update(conn,row['id'],subscription_status='past_due')
            import push_service   # push batch: "Your Guru renewal did not go through." (once per period)
            push_service.notify(conn,row['user_id'],'guru_renewal_failed',f"{row['id']}:{row.get('paid_until') or 0}")
        elif kind == 'payment.failed' and row['payment_status'] != 'captured':
            update(conn,row['id'],last_outcome='failed',last_error_code=_safe_code(payment.get('error_code')))
        planning.save(conn,'BillingEvent',{'id':keys[0],'purchase_id':row['id'],
            'kind':kind,'received_at':int(time.time())})
        # Failures/authorized mandates never grant access or overwrite a captured payment.
    return None


# Payment status on provider_jobs (sec-pay / perf-worker). "Check payment" asks
# Razorpay for a purchase's status. With DHASHU_ASYNC_BILLING=1 the request only
# records a billing_reconcile job (at most one per purchase per RECONCILE_WINDOW
# seconds) and returns at once; bgv_worker.py makes the provider calls. Unset, the
# request reconciles inline as before (no worker dependency). Webhooks remain the
# primary path either way.
RECONCILE_JOB = 'billing_reconcile'
RECONCILE_WINDOW = 30


def async_reconcile():
    return os.environ.get('DHASHU_ASYNC_BILLING', '0') == '1'


def request_reconcile(conn, uid, pid):
    row = get(conn, pid, uid)
    if row['mode'] != catalog.mode():
        raise ApiError('environment_mismatch', 'Use the original billing environment.', 409)
    if not async_reconcile() or not row['provider_id']:
        return reconcile(conn, uid, pid)
    key = RECONCILE_JOB + ':' + pid + ':' + str(int(time.time()) // RECONCILE_WINDOW)
    with transaction(conn, uid):
        job_id = provider_jobs.enqueue(conn, RECONCILE_JOB, uid, pid, key)
    return public(get(conn, pid, uid)) | {'job': job_id}


ADMIN_REFRESH = 'admin-check:'


def refreshable(row):
    """Only status reads for identified purchases and refunds in this environment."""
    if (not launch_controls.payments_enabled(row['product']) or row['provider'] not in ('razorpay', 'payu')
            or row['mode'] == 'disabled' or row['mode'] != catalog.mode()):
        return False
    prefix = 'ds' if row['provider'] == 'payu' else 'sub_' if row['product'] == 'guru' else 'order_'
    if not re.fullmatch(prefix + '[A-Za-z0-9_]+', row.get('provider_id') or ''):
        return False
    if row.get('open_refunds'):                 # full or partial, recorded in BillingRefund (either gateway)
        return bool(row['payment_status'] == 'captured' and row.get('payment_id'))
    if row['refund_status'] != 'none':
        return bool(row['refund_status'] == 'pending' and row.get('payment_id')
                    and re.fullmatch('rfnd_[A-Za-z0-9_]+', row.get('refund_id') or ''))
    return (row['status'] == 'checkout_ready' and row['payment_status'] in ('unpaid', 'authorized')
            and not row.get('refund_id'))


def _reconcile_job(conn, job):
    row = db.fetch_one(conn, 'BillingPurchase', id=job['ref'])
    conn.commit()                       # end the read; no transaction is held during provider calls
    if not row or row['user_id'] != job['user_id'] or row['mode'] != catalog.mode() or not row['provider_id']:
        return                          # gone, foreign, other environment or never created: nothing to ask
    import billing_refunds
    row['open_refunds'] = sum(r['status'] in billing_refunds.OPEN for r in billing_refunds.rows(conn, row['id']))
    conn.commit()
    # A queued owner refresh may have been overtaken by a pause or a callback.
    # Normal reconciliation of existing obligations remains independent.
    if job.get('idempotency_key', '').startswith(ADMIN_REFRESH) and not refreshable(row):
        return
    if row['open_refunds']:
        billing_refunds.refresh(conn, row['id'])
        return
    reconcile(conn, row['user_id'], row['id'])


provider_jobs.register_kind(RECONCILE_JOB, _reconcile_job, max_attempts=3, lease=60)
