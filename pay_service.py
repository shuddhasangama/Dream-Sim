"""payments-verify Part A: the app's payment flow for every paid step, through PayU (the only gateway).

payment_gateway holds the gateway calls; this module decides what is sold, to whom and when.

One flow for verification, date mechanics, relationship entry, engagement + marriage and the late
cancellation fee (Guru subscriptions cannot be sold: payment_gateway.active refuses them):

    create_order  -> the server saves the purchase for the signed-in member and the exact scope. Amount,
                     currency and product come only from billing_catalog (amount()). A double tap, a
                     retry or the same idempotency key reuses the same purchase: one order, never two charges.
    checkout      -> the member pays on our hosted checkout page (/pay/checkout/<token>, opened from the app
                     in the in-app browser), which posts a signed form to PayU. No card, UPI or bank detail
                     ever reaches this server.
    verify        -> PayU sends the browser back (payu_return) with its reverse hash. The hash is checked,
                     then the payment itself is read from PayU's verify API and must match the saved
                     purchase, amount and currency before the entitlement is granted, once.
    webhook       -> payu_webhook confirms or reconciles the same purchase if the app was closed.

States the app shows: not_paid, pending, paid, waiting_for_match, failed, cancelled,
already_paid, not_required (development bypass) and unavailable (billing off).
Nothing here logs or returns a key, salt, hash or provider text.
"""
import launch_controls
import base64
import hashlib
import hmac
import json
import os
import re
import time
import uuid

from flask import current_app

import auth_sessions
import billing_catalog as catalog
import billing_service as billing
import db
import planning_service as planning
from api_contract import ApiError
import payment_gateway

sql = auth_sessions.sql
PROVIDER = catalog.PROVIDER          # every new one-time payment; Guru rows keep their own store (catalog.GURU_PROVIDERS)
IDEMPOTENCY = re.compile(r'[A-Za-z0-9_-]{8,64}')
TOKEN_SECONDS = 1800
RETURN_SECONDS = 86400          # a gateway may send the member back long after the checkout page expired
SWITCH_SECONDS = 1800           # an order opened this recently stays on the gateway it was opened with
OPEN = ('creating', 'checkout_ready', 'reconciling')
# Fix 3: an order still unconfirmed this long after it was created or last opened stops blocking a fresh payment.
# It is asked about at PayU first (a payment that went through is credited, never paid twice) and marked
# last_outcome='expired'; the worker sweep and the webhook still settle it if PayU confirms it later
# (billing_service._flag_duplicate tells the owner if that makes two payments for one step).
PENDING_EXPIRE_SECONDS = 300
EXPIRED = 'expired'
STATUS_LABELS = {'paid': 'Paid', 'refunded': 'Refunded', 'failed': 'Failed', 'cancelled': 'Cancelled',
                 'pending': 'Processing', 'checkout_ready': 'Not completed'}


def now():
    return int(time.time())


# ── policy links (pay screens, receipts, Settings, web footer) ───────────────────────

def links():
    """Refund & cancellation policy (always ours) plus Terms/Privacy when configured."""
    import public_pages   # dec3 phone fixes O2: one source; Privacy falls back to our own /privacy page
    out = {'refund_policy': '/refund-policy'}
    for key, value in (('terms', public_pages.terms_url()), ('privacy', public_pages.privacy_url())):
        if value:
            out[key] = value
    return out


def offer(product):
    """What the pay screen shows before paying. Amount from the catalogue only."""
    if product not in catalog.PRODUCTS:
        raise ApiError('unknown_product', 'Unknown product.')
    item = catalog.PRODUCTS[product]
    amount = catalog.amount(product)            # prd-pricing: the one price list
    current = catalog.mode() if os.getenv('DHASHU_BILLING_MODE', 'disabled') in catalog.MODES else 'disabled'
    return {'product': product, 'label': item['label'], 'unlocks': item['unlocks'], 'amount': amount, 'currency': 'INR',
            'recurring': bool(item.get('recurring')), 'period': 'month' if item.get('recurring') else None,
            'both_pay': bool(item.get('both_pay')), 'test_payment': current != 'live', 'mode': current, 'links': links()}


# ── scope and partner ────────────────────────────────────────────────────────────────

def scope_for(conn, uid, product, reference):
    return billing.scope(conn, uid, product, reference)


def partner(conn, uid, product, reference):
    """The other member who must also pay (pair products), else None."""
    if product in ('date_mechanics', 'relationship_entry'):
        active = planning.pair(conn, uid, reference)
        return active['user_b'] if active['user_a'] == uid else active['user_a']
    if product == 'engagement_marriage':
        couple = db.fetch_one(conn, 'Couple', id=reference)
        if not couple or uid not in (couple['partner_a_id'], couple['partner_b_id']):
            raise ApiError('not_found', 'Couple not found.', 404)
        return couple['partner_b_id'] if couple['partner_a_id'] == uid else couple['partner_a_id']
    return None


def _started_at(row):
    """When the member last started this attempt: created, or last opened at PayU."""
    try:
        opened = int(json.loads(row.get('price_json') or '{}').get('opened_at') or 0)
    except (TypeError, ValueError, AttributeError):
        opened = 0
    return max(int(row.get('created_at') or 0), opened)


def _unconfirmed(row):
    """An order the app shows as 'Confirming your payment'. 'authorized' is not here: PayU holds that money,
    so it is never expired automatically (support clears it after checking PayU)."""
    return (row['payment_status'] == 'unpaid'
            and (row['status'] in ('creating', 'reconciling') or (row['status'] == 'checkout_ready' and row['last_outcome'] == 'pending')))


def _stale(row, at=None):
    return _unconfirmed(row) and (at or now()) - _started_at(row) >= PENDING_EXPIRE_SECONDS


def expire_unconfirmed(conn, uid, product, scoped, force=False, actor=None, reason=None):
    """Fix 3: let the member start a fresh payment when an earlier one never confirmed.

    Every unconfirmed order (older than PENDING_EXPIRE_SECONDS, or any when force=True for support) is first
    asked about at PayU, outside any transaction. A captured payment is credited (the member is paid, nothing
    is expired). Otherwise the order is marked expired, under the member's lock and only if it is still
    unconfirmed, so a webhook that lands in between always wins. Returns the ids expired."""
    done = []
    for row in _rows(conn, uid, product, scoped):
        if not (_unconfirmed(row) if force else _stale(row)):
            continue
        if row['provider_id'] and row['status'] == 'checkout_ready' and row['provider'] in payment_gateway.ONE_TIME:
            conn.commit()                      # no transaction is held during the provider call
            try:
                billing.reconcile(conn, uid, row['id'])
            except ApiError:
                pass                           # PayU unreachable: expire anyway; the sweep and webhook settle it later
            except Exception:                  # noqa: BLE001 - a broken answer never keeps the member stuck
                import contextlib
                with contextlib.suppress(Exception):
                    conn.rollback()
        with billing.transaction(conn, uid):
            fresh = billing.get(conn, row['id'])
            if fresh['payment_status'] == 'captured':
                return done                    # it went through: the member is paid
            if not _unconfirmed(fresh):
                continue                       # settled as failed/cancelled meanwhile: nothing blocks
            price = json.loads(fresh.get('price_json') or '{}')
            price.update(expired_at=now(), expired_by='support' if force else 'auto')
            if actor:
                price['expired_actor'] = str(actor)[:64]
            if reason:
                price['expired_reason'] = str(reason)[:1000]
            changes = {'price_json': json.dumps(price), 'last_outcome': EXPIRED,
                       'last_error_code': 'CLEARED_BY_SUPPORT' if force else 'PENDING_EXPIRED'}
            if fresh['status'] == 'creating' and not fresh['provider_id']:
                changes['status'] = 'create_failed'   # never reached PayU: no money can have moved
            elif fresh['status'] in ('creating', 'reconciling'):
                changes['status'] = 'checkout_ready'  # kept identified so a late confirmation still settles it
            billing.update(conn, fresh['id'], **changes)
            done.append(fresh['id'])
    return done


def _rows(conn, uid, product, scoped, providers=None):
    # One-time purchases of EVERY gateway count: switching gateways never hides an open order or a payment.
    providers = providers or (catalog.GURU_PROVIDERS if product == 'guru' else payment_gateway.ONE_TIME)
    rows = db.fetch_all(conn, 'BillingPurchase', user_id=uid, product=product, scope_id=scoped, mode=catalog.mode())
    return sorted((r for r in rows if r['provider'] in providers), key=lambda r: (r['created_at'], r['id']), reverse=True)


def both_paid(conn, uid, product, reference):
    """True when the member and (for pair products) their match both hold the entitlement,
    or the development bypass is on. The pair gates use this."""
    scoped = scope_for(conn, uid, product, reference)
    purpose = {'date_mechanics': 'availability'}.get(product, product)
    other = partner(conn, uid, product, reference)
    return all(billing.fee_satisfied(conn, who, purpose, scoped) for who in ([uid, other] if other else [uid]))


# ── Guru subscription access (active / grace / locked) ───────────────────────────────

GURU_TESTER_ID = re.compile(r'[A-Za-z0-9_:.-]{1,64}')


def guru_testers(env=None):
    """guru-testers: member ids in DHASHU_GURU_TESTERS (comma-separated, trimmed). Anything that is not
    a member id is ignored; empty means nobody. Only ever used in test billing (guru_access)."""
    raw = os.environ.get('DHASHU_GURU_TESTERS', '') if env is None else env.get('DHASHU_GURU_TESTERS', '')
    return {part.strip() for part in str(raw).split(',') if GURU_TESTER_ID.fullmatch(part.strip())}


def guru_access(conn, uid, at=None):
    """Owner decision: Rs 199 a month, auto-renewing; cancel anytime (access to the end of
    the paid month); a failed renewal gets 3 days of grace with a reminder, then Guru locks.
    The paywall applies only when real checkout runs (billing mode test or live)."""
    at = at or now()
    if catalog.payment_bypass() or os.getenv('DHASHU_BILLING_MODE', 'disabled') not in catalog.CHECKOUT_MODES:
        return {'required': False, 'state': 'open', 'locked': False}
    if launch_controls.GUIDED_GURU:
        # Existing subscriptions can still be managed and cancelled.
        if not has_guru_subscription(conn, uid, at):
            return {'required': False, 'state': 'open', 'locked': False}
        return _subscription_access(conn, uid, at)
    # guru-admin (owner, 2 Dec): rule order after verification (checked by the Guru routes, unchanged):
    # free for everyone -> an active free-access gift -> env tester (test mode) -> subscription.
    # The owner's switch and gifts apply in test AND live billing; neither is a purchase or a receipt.
    import guru_admin
    if guru_admin.access_mode(conn) == 'free_for_all':
        return {'required': False, 'state': 'free_for_all', 'locked': False, 'free_for_all': True}
    gift = guru_admin.active_grant(conn, uid, at)
    if gift:
        return {'required': False, 'state': 'free_access', 'locked': False, 'free_access': True, 'ends_at': gift['ends_at']}
    # guru-testers (owner, 2 Dec): listed members use Guru without a subscription, in TEST billing only.
    # Live billing ignores the list (and prod_guard refuses to start with both set). No purchase row.
    if catalog.mode() == 'test' and uid in guru_testers():
        return {'required': False, 'state': 'tester', 'locked': False, 'tester': True}
    # prd-pricing (Option A): ONE Guru entitlement whichever store sold it (earlier subscriptions
    # keep counting; Google Play / App Store purchases are recorded with their own provider later).
    return _subscription_access(conn, uid, at)


def _subscription_access(conn, uid, at):
    import guru_admin
    rows = [r for r in _rows(conn, uid, 'guru', uid, catalog.GURU_PROVIDERS) if r['payment_status'] == 'captured' and r['refund_status'] == 'none']
    base = {'required': not launch_controls.GUIDED_GURU}
    if not launch_controls.GUIDED_GURU:
        base['offer'] = offer('guru')
    if not rows:
        # guru-admin: just switched back from Free to Paid: a chat in progress finishes (no surprise lock).
        until = guru_admin.free_ending_until(conn, at)
        if until and guru_admin.used_since(conn, uid, until - guru_admin.FREE_ENDING_SECONDS - 3600):
            return {**base, 'state': 'free_ending', 'locked': False, 'free_ending_until': until,
                    'notice': 'Guru is now ₹199/month. You can finish this conversation.'}
        return {**base, 'state': 'not_subscribed', 'locked': True}
    row = max(rows, key=lambda r: r['paid_until'] or 0)
    paid_until = row['paid_until'] or 0
    cancelled = row['status'] == 'cancelled' or bool(row['cancel_requested'])
    info = {**base, 'purchase_id': row['id'], 'provider': row['provider'], 'paid_until': paid_until, 'cancel_requested': cancelled,
            'test_payment': row['mode'] != 'live'}
    if at < paid_until:
        return {**info, 'state': 'cancelled_active' if cancelled else 'active', 'locked': False,
                'next_renewal': None if cancelled else paid_until,
                'renewal_failed': row.get('subscription_status') == 'past_due'}
    grace_until = paid_until + catalog.GURU_GRACE_SECONDS
    if not cancelled and at < grace_until:
        return {**info, 'state': 'grace', 'locked': False, 'grace_until': grace_until,
                'reminder': 'Your Guru renewal did not go through. Renew before the grace period ends to keep Guru.'}
    return {**info, 'state': 'locked', 'locked': True, 'grace_until': None if cancelled else grace_until}


def subscription_state(conn, uid, at=None):
    """guru-admin: the member's own Guru subscription state ('active' / 'cancelled_active' / 'grace' /
    'locked'), or None when they never had one. Ignores gifts, the switch and the tester list."""
    at = at or now()
    rows = [r for r in _rows(conn, uid, 'guru', uid, catalog.GURU_PROVIDERS) if r['payment_status'] == 'captured' and r['refund_status'] == 'none']
    if not rows:
        return None
    row = max(rows, key=lambda r: r['paid_until'] or 0)
    paid_until = row['paid_until'] or 0
    cancelled = row['status'] == 'cancelled' or bool(row['cancel_requested'])
    if at < paid_until:
        return 'cancelled_active' if cancelled else 'active'
    return 'grace' if not cancelled and at < paid_until + catalog.GURU_GRACE_SECONDS else 'locked'


def has_guru_subscription(conn, uid, at=None):
    return subscription_state(conn, uid, at) in ('active', 'cancelled_active', 'grace')


def require_guru(conn, uid):
    access = guru_access(conn, uid)
    if access['locked']:
        raise ApiError('guru_subscription_required', 'Renew Guru to keep chatting.', 402)
    return access


# ── status ───────────────────────────────────────────────────────────────────────────

def status(conn, uid, product, reference=None):
    if product == 'guru' and launch_controls.GUIDED_GURU:
        return {'product': product, 'state': 'not_required', 'recurring': False, 'amount': 0, 'currency': 'INR'}
    base = offer(product)
    if catalog.payment_bypass():
        return {**base, 'state': 'not_required', 'payment_bypass': True}
    if os.getenv('DHASHU_BILLING_MODE', 'disabled') not in catalog.CHECKOUT_MODES:
        return {**base, 'state': 'unavailable'}
    scoped = scope_for(conn, uid, product, reference)
    other = partner(conn, uid, product, reference)
    purpose = {'date_mechanics': 'availability'}.get(product, product)
    mine = billing.fee_satisfied(conn, uid, purpose, scoped)
    theirs = billing.fee_satisfied(conn, other, purpose, scoped) if other else None
    rows = _rows(conn, uid, product, scoped)
    row = rows[0] if rows else None
    if product == 'late_cancellation':
        base['amount'] = billing.amount_due(conn, uid, product, reference)
    result = {**base, 'provider': row['provider'] if row else None, 'reference': reference, 'purchase_id': row['id'] if row else None,
              'partner_paid': theirs if other else None}
    if product == 'guru':
        access = guru_access(conn, uid)
        result['guru'] = access
        mine = not access['locked']
    if mine:
        state = 'paid' if not other or theirs else 'waiting_for_match'
    elif row and _stale(row):
        state = 'not_paid'                 # Fix 3: unconfirmed for 5 minutes: a fresh payment may start
        result['previous_attempt'] = EXPIRED
    elif row and (row['status'] in ('creating', 'reconciling') or row['payment_status'] == 'authorized' or row['last_outcome'] == 'pending'):
        state = 'pending'
        if _unconfirmed(row):
            result['expires_in'] = max(0, PENDING_EXPIRE_SECONDS - (now() - _started_at(row)))
    elif row and row['status'] == 'checkout_ready' and row['last_outcome'] in ('failed', 'cancelled'):
        state = row['last_outcome']
    elif row and row['last_outcome'] == EXPIRED and row['payment_status'] == 'unpaid':
        state = 'not_paid'
        result['previous_attempt'] = EXPIRED
    else:
        state = 'not_paid'
    if state in ('not_paid', 'failed', 'cancelled') and not launch_controls.payments_enabled(product):
        state = 'unavailable'
    result['state'] = state
    if row and state == 'failed':
        result['error_code'] = 'payment_failed'
    return result


# ── create order (idempotent) ────────────────────────────────────────────────────────

def _require_checkout():
    if catalog.payment_bypass():
        raise ApiError('payment_bypass', 'Test mode: payments are off, so there is nothing to pay.', 409)
    if catalog.mode() not in catalog.CHECKOUT_MODES:
        raise ApiError('billing_disabled', 'Payment checkout is not enabled.', 503)


def create_order(conn, uid, product, reference=None, idempotency_key=None):
    launch_controls.require_checkout(product)
    _require_checkout()
    if not isinstance(idempotency_key, str) or not IDEMPOTENCY.fullmatch(idempotency_key):
        raise ApiError('validation_error', 'A payment request id is required.')
    price = catalog.price(uid, product)
    scoped = scope_for(conn, uid, product, reference)
    if product == 'late_cancellation':
        if billing.charge(conn, uid, reference)['status'] not in ('pending', 'paid'):
            raise ApiError('not_found', 'There is no fee to pay for this date.', 404)
        price['amount'] = price['catalog_amount'] = billing.amount_due(conn, uid, product, reference)
    gateway = _settle_other_gateway(conn, uid, product, scoped, payment_gateway.active(product))   # credentials checked BEFORE anything is reserved
    expire_unconfirmed(conn, uid, product, scoped)     # Fix 3: a stuck earlier attempt never blocks a new one
    stamp = now()
    with billing.transaction(conn, uid):
        current = status(conn, uid, product, reference)
        if current['state'] in ('paid', 'waiting_for_match'):
            return {**current, 'state': 'already_paid' if current['state'] == 'paid' else current['state']}
        if product == 'verification':
            # Check under the member lock before reserving or reusing a checkout.
            import self_signup
            self_signup.require_profile_complete(conn, uid)
        if product == 'guru' and current.get('guru', {}).get('state') == 'grace':
            return {**current, 'state': 'already_paid'}
        rows = [r for r in _rows(conn, uid, product, scoped) if r['provider'] == gateway.name and r['last_outcome'] != EXPIRED]
        same = next((r for r in rows if r.get('idempotency_key') == idempotency_key), None)
        reuse = same or next((r for r in rows if r['status'] == 'checkout_ready' and r['provider_id']
                              and r['amount'] == price['amount'] and r['payment_status'] in ('unpaid', 'authorized')), None)
        if reuse and reuse['status'] == 'checkout_ready':
            if reuse['last_outcome'] == 'pending' or reuse['payment_status'] == 'authorized':
                return {**current, 'state': 'pending', 'purchase_id': reuse['id']}      # money may be moving: never open a second one
            return _checkout(conn, uid, reuse, gateway, product, reference)
        if reuse and reuse['status'] in ('creating', 'reconciling'):
            return {**current, 'state': 'pending', 'purchase_id': reuse['id']}
        if any(r['status'] == 'creating' for r in rows):
            return {**current, 'state': 'pending'}
        unpaid = sum(1 for r in db.fetch_all(conn, 'BillingPurchase', user_id=uid)
                     if r['payment_status'] == 'unpaid' and r['created_at'] > stamp - 86400 and r['status'] == 'checkout_ready')
        pid = uuid.uuid4().hex
        planning.save(conn, 'BillingPurchase', {
            'id': pid, 'user_id': uid, 'product': product, 'scope_id': scoped, 'reference_id': reference or uid,
            'mode': price['mode'], 'provider': gateway.name, 'amount': price['amount'], 'currency': price['currency'],
            'price_json': json.dumps(price), 'status': 'creating', 'payment_status': 'unpaid', 'refund_status': 'none',
            'idempotency_key': idempotency_key, 'created_at': stamp, 'updated_at': stamp, 'expires_at': stamp + 86400})
    import payment_guard
    if unpaid >= payment_guard.budget('order_unpaid')[0]:
        _security('order_unpaid', uid, conn)
    row = billing.get(conn, pid)
    try:
        provider_id = gateway.create_order(row)
    except ApiError:
        # An order or subscription nobody can see cannot be paid, so a failed create never
        # blocks a fresh attempt (no money moved). It is kept for the record.
        with billing.transaction(conn, uid):
            billing.update(conn, pid, status='create_failed')
        raise
    except Exception:
        with billing.transaction(conn, uid):
            billing.update(conn, pid, status='create_failed')
        raise ApiError('provider_unavailable', 'Payment provider response unavailable. Check status before retrying.', 503) from None
    with billing.transaction(conn, uid):
        billing.update(conn, pid, provider_id=provider_id, status='checkout_ready')
    return _checkout(conn, uid, billing.get(conn, pid), gateway, product, reference)


def _settle_other_gateway(conn, uid, product, scoped, gateway):
    """Kept for a future second gateway: with PayU the only one (ONE_TIME), no open order is ever on
    another gateway, so this returns the gateway it was given. Runs outside any transaction."""
    for row in _rows(conn, uid, product, scoped):
        if row['provider'] == gateway.name or row['status'] != 'checkout_ready' or not row['provider_id'] \
                or row['payment_status'] not in ('unpaid', 'authorized'):
            continue
        conn.commit()                      # end the read: no transaction is held during a provider call
        try:
            other = payment_gateway.by_name(row['provider'])
            billing.settle(conn, uid, row['id'], other.status(row))
        except ApiError:
            if row['payment_status'] == 'authorized' or row['last_outcome'] == 'pending':
                raise                      # money may be moving and we cannot tell: do not open another
            continue                       # the other gateway is off or down, and nothing was ever submitted
        fresh = billing.get(conn, row['id'])
        if fresh['payment_status'] != 'unpaid' or fresh['last_outcome'] == 'pending':
            return other
        if fresh['created_at'] > now() - SWITCH_SECONDS and fresh['last_outcome'] not in ('failed', 'cancelled'):
            return other
    return gateway


def _checkout(conn, uid, row, gateway, product, reference):
    options = gateway.build_checkout(row, json.loads(row['price_json'])['label'])
    current = status(conn, uid, product, reference)
    return {**current, 'state': 'checkout', 'purchase_id': row['id'], 'amount': row['amount'], 'provider': gateway.name,
            'checkout': options, 'checkout_path': '/pay/checkout/' + token(row['id'], uid)}


# ── hosted checkout token (in-app browser) ───────────────────────────────────────────

def _token_mac(body):
    return hmac.new(current_app.secret_key.encode(), ('pay-checkout:' + body).encode(), hashlib.sha256).hexdigest()[:32]


def token(pid, uid, at=None):
    """A short-lived capability for ONE purchase of ONE member's hosted checkout page."""
    expires = (at or now()) + TOKEN_SECONDS
    body = pid + '.' + str(expires) + '.' + hashlib.sha256(uid.encode()).hexdigest()[:16]
    return base64.urlsafe_b64encode(body.encode()).decode().rstrip('=') + '.' + _token_mac(body)


def from_token(conn, value, at=None, leeway=0):
    """(purchase row) for a valid, unexpired token, else ApiError 404 (no detail)."""
    missing = ApiError('not_found', 'This payment link has expired. Go back to the app and tap Pay again.', 404)
    if not isinstance(value, str) or len(value) > 200 or value.count('.') != 1:
        raise missing
    encoded, mac = value.split('.')
    try:
        body = base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)).decode()
        pid, expires, owner = body.split('.')
        expires = int(expires)
    except (ValueError, UnicodeDecodeError):
        raise missing from None
    if not hmac.compare_digest(_token_mac(body), mac) or expires + leeway < (at or now()):
        raise missing
    row = db.fetch_one(conn, 'BillingPurchase', id=pid)
    if not row or hashlib.sha256(row['user_id'].encode()).hexdigest()[:16] != owner:
        raise missing
    return row


# ── verify (signature + payment fetch) ───────────────────────────────────────────────

def _reference(row):
    return None if row['product'] in ('verification', 'guru') else row['reference_id']


def verify(conn, uid, pid, body):
    """The browser says the payment worked. The gateway checks who signed that, reads the payment
    itself, and only a captured payment of the exact amount grants anything (once)."""
    row = billing.get(conn, pid, uid)                       # another member's purchase -> 404
    if row['provider'] not in payment_gateway.ONE_TIME or row['mode'] != catalog.mode():
        raise ApiError('environment_mismatch', 'Use the original billing environment.', 409)
    settled = row['payment_status'] == 'captured' and row['refund_status'] == 'none'
    try:
        payment = payment_gateway.by_name(row['provider']).verify(row, body, settled=settled)
    except ApiError as refused:
        if getattr(refused, 'security', None):
            _security(refused.security, uid, conn)
        raise
    if payment is not None:
        billing.settle(conn, uid, pid, [payment])
    return {**status(conn, uid, row['product'], _reference(row)), 'purchase_id': pid}


# ── PayU hosted checkout (our page posts a signed form; PayU sends the browser back) ──

def _contact(conn, uid):
    """PayU needs an email and a phone. The member's own verified ones; without an email, PayU's receipt
    goes to support (DhaShu shows its own receipt in the app)."""
    import auth
    import brand
    account = db.fetch_one(conn, 'Account', user_id=uid) or {}
    phone = auth.normalize('phone', account.get('phone'), stored=True) or ''
    email = auth.normalize('email', account.get('email')) if account.get('email') else None
    return {'phone': phone[-10:], 'email': email if email and len(email) <= 50 else brand.SUPPORT_EMAIL}


def payu_launch(conn, row, return_url):
    """('form', url, fields) to open PayU, or ('state', status) when there is nothing to open because an
    earlier attempt of this same order already went through or is still being decided."""
    gateway = payment_gateway.by_name('payu')
    uid, pid = row['user_id'], row['id']
    opened = json.loads(row['price_json']).get('opened_at')
    if opened:
        billing.settle(conn, uid, pid, gateway.status(row))
        row = billing.get(conn, pid)
        if row['payment_status'] != 'unpaid' or row['last_outcome'] == 'pending':
            return 'state', {**status(conn, uid, row['product'], _reference(row)), 'purchase_id': pid}
    with billing.transaction(conn, uid):
        fresh = billing.get(conn, pid)
        if fresh['payment_status'] != 'unpaid' or fresh['status'] != 'checkout_ready':
            return 'state', {**status(conn, uid, row['product'], _reference(row)), 'purchase_id': pid}
        if fresh['product'] == 'verification':
            import self_signup
            self_signup.require_profile_complete(conn, uid)
        price = json.loads(fresh['price_json'])
        price['opened_at'] = now()
        billing.update(conn, pid, price_json=json.dumps(price), last_outcome=None, last_error_code=None)
    url, fields = gateway.form(row, price['label'], _contact(conn, uid), return_url)
    return 'form', (url, fields)


def payu_return(conn, row, fields):
    """PayU sent the browser back. Signed or not, the answer always comes from PayU's own API: the
    browser's fields decide nothing. An unsigned return is recorded and grants nothing."""
    uid, pid = row['user_id'], row['id']
    if row['provider'] != 'payu' or row['mode'] != catalog.mode():
        raise ApiError('environment_mismatch', 'Use the original billing environment.', 409)
    try:
        if fields.get('hash'):
            return verify(conn, uid, pid, fields)
        if row['payment_status'] != 'captured':
            billing.settle(conn, uid, pid, payment_gateway.by_name('payu').status(row))
            fresh = billing.get(conn, pid)
            if fresh['payment_status'] == 'unpaid' and fresh['last_outcome'] is None:
                return outcome(conn, uid, pid, {'outcome': 'cancelled'})          # came back without paying
    except ApiError as error:
        if error.code not in ('provider_unavailable', 'invalid_signature', 'payment_mismatch', 'gateway_configuration'):
            raise
        result = {**status(conn, uid, row['product'], _reference(row)), 'purchase_id': pid}
        # We could not confirm it, which is not the same as "it failed": the app keeps checking.
        return result if result['state'] in ('paid', 'waiting_for_match') else {**result, 'state': 'pending'}
    return {**status(conn, uid, row['product'], _reference(row)), 'purchase_id': pid}


def outcome(conn, uid, pid, body):
    """The checkout page reports a closed (cancelled) or failed attempt. Never grants;
    a paid purchase is left untouched. Only a provider error CODE is kept."""
    row = billing.get(conn, pid, uid)
    if not isinstance(body, dict) or body.get('outcome') not in ('cancelled', 'failed'):
        raise ApiError('validation_error', 'Unknown payment outcome.')
    with billing.transaction(conn, uid):
        fresh = billing.get(conn, pid)
        if fresh['payment_status'] != 'captured' and fresh['status'] == 'checkout_ready':
            billing.update(conn, pid, last_outcome=body['outcome'], last_error_code=billing._safe_code(body.get('code')))
            failed = body['outcome'] == 'failed'
        else:
            failed = False
    if failed:
        _security('payment_failed', uid, conn)
    return {**status(conn, uid, row['product'], _reference(row)), 'purchase_id': pid}


def refresh(conn, uid, pid):
    """Pending: ask PayU once (billing_service.reconcile), then return the state."""
    row = billing.get(conn, pid, uid)
    if _stale(row):
        expire_unconfirmed(conn, uid, row['product'], row['scope_id'])   # asks PayU first, then frees the member
    elif row['provider_id'] and row['payment_status'] != 'captured':
        billing.request_reconcile(conn, uid, pid)
    return {**status(conn, uid, row['product'], _reference(row)), 'purchase_id': pid}


def _security(kind, uid, conn=None):
    """A refused signature or tampered amount: a SecurityEvent (code only) and, past the
    member's budget, a payment_abuse alert (payment_guard)."""
    if conn is None:
        return
    import payment_guard
    payment_guard.record(conn, uid, kind)


# ── history, receipts, Guru cancel ───────────────────────────────────────────────────

def _public_status(row):
    if row['refund_status'] == 'processed':
        return 'refunded'
    if row['payment_status'] == 'captured':
        return 'cancelled' if row['product'] == 'guru' and row['status'] == 'cancelled' else 'paid'
    if row['payment_status'] == 'authorized' or row['status'] in ('creating', 'reconciling') or row['last_outcome'] == 'pending':
        return 'pending'
    if row['last_outcome'] in ('failed', 'cancelled'):
        return row['last_outcome']
    return 'checkout_ready'


def history(conn, uid):
    rows = [r for r in db.fetch_all(conn, 'BillingPurchase', user_id=uid)
            if r['status'] not in ('quoted', 'create_failed') and (r['payment_status'] != 'unpaid' or r['last_outcome'])]
    rows.sort(key=lambda r: (r['created_at'], r['id']), reverse=True)
    out = []
    for r in rows[:50]:
        state = _public_status(r)
        out.append({'id': r['id'], 'product': r['product'], 'label': catalog.PRODUCTS.get(r['product'], {}).get('label', r['product']),
                    'amount': r['amount'], 'currency': r['currency'], 'date': r['updated_at'], 'status': state,
                    'started_at': r['created_at'], 'paid_at': billing.paid_at(conn, r) if state in ('paid', 'refunded', 'cancelled') else None,
                    'status_label': STATUS_LABELS.get(state, 'Not completed'), 'test_payment': r['mode'] != 'live',
                    'receipt': state in ('paid', 'refunded', 'cancelled')})
    return {'payments': out, 'due': charges_due(conn, uid), 'guru': guru_access(conn, uid), 'links': links()}


def charges_due(conn, uid):
    """Late-cancellation fees this member still owes (Settings › Payments shows a Pay button for each)."""
    if catalog.payment_bypass() or os.getenv('DHASHU_BILLING_MODE', 'disabled') not in catalog.CHECKOUT_MODES:
        return []
    found = [r for r in db.fetch_all(conn, 'DateCharge', user_id=uid) if r['status'] == 'pending']
    return [{'product': 'late_cancellation', 'reference': r['dateplan_id'], 'label': catalog.PRODUCTS['late_cancellation']['label'],
             'amount': billing.amount_due(conn, uid, 'late_cancellation', r['dateplan_id']), 'currency': 'INR'} for r in found]


def receipt(conn, uid, pid):
    row = billing.get(conn, pid, uid)
    state = _public_status(row)
    if state not in ('paid', 'refunded', 'cancelled'):
        raise ApiError('receipt_unavailable', 'A receipt is ready once the payment is confirmed.', 409)
    return {'receipt_number': 'DS-' + row['id'][:10].upper(), 'product': row['product'],
            'label': catalog.PRODUCTS.get(row['product'], {}).get('label', row['product']),
            # Payments polish: paid_at = when the gateway confirmed it; started_at = when the order was created.
            'amount': row['amount'], 'currency': row['currency'], 'paid_at': billing.paid_at(conn, row), 'started_at': row['created_at'], 'status': state,
            'status_label': STATUS_LABELS.get(state), 'payment_reference': row['payment_id'],
            'paid_until': row['paid_until'] if row['product'] == 'guru' else None,
            'test_payment': row['mode'] != 'live', 'tax_invoice': False,
            'note': 'Payment receipt. Not a tax invoice.', 'links': links()}


def cancel_guru(conn, uid):
    access = guru_access(conn, uid)
    if not access.get('purchase_id') or access['state'] not in ('active', 'grace'):
        raise ApiError('subscription_unavailable', 'There is no active Guru subscription to cancel.', 409)
    if access.get('provider') in ('google_play', 'app_store'):
        # prd-pricing: a store-sold Guru subscription is cancelled in that store.
        raise ApiError('store_subscription', 'Manage this subscription in the app store you bought it from.', 409)
    billing.cancel_subscription(conn, uid, access['purchase_id'])
    return guru_access(conn, uid)
