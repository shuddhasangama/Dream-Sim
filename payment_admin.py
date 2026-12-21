"""Admin > Payments, the control side: the BGV switch, the PayU credentials and price list, payment
links (the owner's test payment), one payment's timeline and a check with PayU, and the webhook log. admin_payments has the list, receipts and
refunds. The admin app checks the owner role, CSRF, the authenticator code and writes the audit line.

Nothing here ever returns a saved credential, a payload, a hash or a card detail. A credential's state
is only: set or not, where it comes from, who saved it and when.
"""
import json
import logging
import time

import auth_sessions
import billing_catalog as catalog
import billing_refunds
import billing_service as billing
import db
import gateway_settings
import launch_controls
import payment_links
import platform_settings
from api_contract import ApiError

log = logging.getLogger('dhashu.payment_admin')
WEBHOOK_PATHS = {catalog.PROVIDER: '/api/v1/payments/payu/webhook'}
WEBHOOK_LIMIT = 200
LINK_LIMIT = 100


def _emails(conn):
    return {r['id']: r['email'] for r in auth_sessions.sql(conn, 'SELECT id, email FROM "AdminIdentity"').fetchall()}


def _by(emails, actor):
    return emails.get(actor, 'an administrator') if actor else None


def _setting(conn, key, emails):
    rows = platform_settings.history(conn, key)
    return [{'value': r['value'], 'previous': r['previous'], 'reason': r['reason'], 'changed_at': r['changed_at'], 'by': _by(emails, r['changed_by'])} for r in rows]


def settings(conn):
    """Everything the Settings tab shows (no secret, ever)."""
    platform_settings.refresh(conn, force=True)
    emails, mode = _emails(conn), catalog.mode()
    saved = {(r['gateway'], r['environment'], r['field']): r for r in db.fetch_all(conn, 'GatewayCredential')}
    origin = payment_links.origin()
    gateways = []
    for gateway in gateway_settings.GATEWAYS:
        slots = []
        for where in gateway_settings.ENVIRONMENTS:
            fields = []
            for field, (label, required, _) in gateway_settings.FIELDS[gateway].items():
                row = saved.get((gateway, where, field))
                fields.append({'field': field, 'label': label, 'required': required, 'source': gateway_settings.source(gateway, field, where),
                               'updated_at': row['updated_at'] if row else None, 'updated_by': _by(emails, row['updated_by']) if row else None})
            slots.append({'environment': where, 'in_use': where == gateway_settings.environment(mode), 'ready': not gateway_settings.missing(gateway, where), 'fields': fields})
        gateways.append({'gateway': gateway, 'name': gateway_settings.NAMES[gateway], 'active': gateway == gateway_settings.provider(), 'slots': slots,
                         'webhook_path': WEBHOOK_PATHS[gateway], 'webhook_url': origin + WEBHOOK_PATHS[gateway] if origin else None})
    return {'mode': mode, 'environment': gateway_settings.environment(mode), 'provider': gateway_settings.provider(),
            'payments_enabled': launch_controls.payments_enabled(), 'bgv_mode': launch_controls.bgv_mode(), 'bgv_source': 'admin' if platform_settings.stored(platform_settings.BGV_KEY) else 'server',
            'storage_ready': gateway_settings.storage_ready(), 'gateways': gateways, 'links_ready': bool(origin),
            'prices': prices(), 'bgv_history': _setting(conn, platform_settings.BGV_KEY, emails)}


def prices():
    """The price list as members are charged it (billing_catalog.amount: DHASHU_BILLING_PRICES_JSON applies).
    charged is what one checkout takes in the current mode (Rs 1 in the older sandbox / live pilot modes)."""
    tester_only = catalog.mode() in ('sandbox', 'live_pilot')
    return [{'product': name, 'label': item['label'], 'amount': item['amount'], 'catalogue_amount': catalog.PRODUCTS[name]['amount'],
             'overridden': item['amount'] != catalog.PRODUCTS[name]['amount'],
             'charged': catalog.SANDBOX_TEST_AMOUNT if tester_only else item['amount']}
            for name, item in catalog.catalogue().items()]


def _store(conn, key, value, actor, reason):
    with auth_sessions.transaction(conn):
        platform_settings.write(conn, key, value, actor, reason)
    platform_settings.clear()
    platform_settings.refresh(conn, force=True)


def set_bgv(conn, mode, reason, actor):
    """The owner's live choice for the one BGV switch (launch_controls). 'skip' lets members who finished
    sign-up in now ('skipped', never 'verified'); 'on' and 'paused' lock them again until they verify.
    Verified members are never changed."""
    if not isinstance(mode, str) or mode not in launch_controls.MODES:
        raise ApiError('validation_error', 'Choose on, paused or off.')
    platform_settings.refresh(conn, force=True)
    if mode == launch_controls.bgv_mode() and platform_settings.stored(platform_settings.BGV_KEY):
        raise ApiError('no_change', 'Verification is already ' + {'on': 'on.', 'paused': 'paused.', 'skip': 'off.'}[mode], 409)
    if mode == launch_controls.ON:
        _require_bgv_ready()
    _store(conn, platform_settings.BGV_KEY, mode, actor, reason)
    log.info('bgv master switch changed to %s', mode)
    return {'bgv_mode': launch_controls.bgv_mode(), 'members_admitted': _reconcile_members(conn)}


def _require_bgv_ready():
    """Never switch checks on when the sign-up's own encryption key is missing: every sign-up would stop."""
    import os
    if os.environ.get('DATABASE_URL') and not os.environ.get('SIGNZY_RECEIPT_ENCRYPTION_KEY'):
        raise ApiError('setting_missing', 'Set SIGNZY_RECEIPT_ENCRYPTION_KEY on dhashu-admin (the same value as the app server) before switching verification on.', 409)


def _reconcile_members(conn):
    import self_signup
    rows = auth_sessions.sql(conn, 'SELECT id, bgv_status FROM "User" WHERE bgv_status <> ? AND (journey_state = ? OR bgv_status = ?)',
                             ('verified', 'onboarding', 'skipped')).fetchall()
    conn.commit()
    admitted = 0
    for row in [dict(r) for r in rows]:
        try:
            self_signup.reconcile(conn, row['id'])
            admitted += int(row['bgv_status'] != 'skipped' and db.fetch_one(conn, 'User', id=row['id'])['bgv_status'] == 'skipped')
        except Exception as error:   # noqa: BLE001 - one member never stops the pass; their next sign-in repeats it
            log.warning('switch reconcile failed: %s', type(error).__name__)
    return admitted


# ── credentials ──────────────────────────────────────────────────────────────

def _slot(gateway, where):
    if gateway not in gateway_settings.GATEWAYS or where not in gateway_settings.ENVIRONMENTS:
        raise ApiError('validation_error', 'Choose a gateway, and live or test.')


def save_credentials(conn, gateway, where, values, actor):
    """Encrypt and store the fields that were typed; an empty field keeps what is there."""
    _slot(gateway, where)
    if not gateway_settings.storage_ready():
        raise ApiError('setting_missing', f'Set {gateway_settings.ENCRYPTION_KEY} (the same value on the admin, app and worker services) before saving keys here.', 409)
    fields = gateway_settings.FIELDS[gateway]
    if type(values) is not dict or set(values) - set(fields) or any(not isinstance(v, str) for v in values.values()):
        raise ApiError('validation_error', 'Check the key fields.')
    typed = {name: value.strip() for name, value in values.items() if value.strip()}
    if not typed:
        raise ApiError('validation_error', 'Enter at least one key.')
    for name, value in typed.items():
        if not fields[name][2].fullmatch(value):
            raise ApiError('validation_error', f'{fields[name][0]} does not look right. Copy it again from the {gateway_settings.NAMES[gateway]} dashboard.')
    platform_settings.refresh(conn, force=True)
    # A key from one account with a secret from another can never work: the required ones are saved together.
    absent = [label for name, (label, required, _) in fields.items()
              if required and name not in typed and gateway_settings.source(gateway, name, where) != 'admin']
    if any(fields[name][1] for name in typed) and absent:
        raise ApiError('validation_error', 'Enter these together the first time: ' + ', '.join(label for label, required, _ in fields.values() if required) + '.')
    if 'merchant_key' in typed:
        if typed['merchant_key'] == gateway_settings.value('payu', 'merchant_key', 'live' if where == 'test' else 'test'):
            raise ApiError('validation_error', 'The same Merchant key cannot be both live and test.')
    now, protect = int(time.time()), gateway_settings.cipher()
    with auth_sessions.transaction(conn):
        for name, value in typed.items():
            db.insert_row(conn, 'GatewayCredential', {'id': f'{gateway}:{where}:{name}', 'gateway': gateway, 'environment': where, 'field': name,
                          'protected_value': protect.encrypt(value.encode()).decode('ascii'), 'updated_by': actor, 'updated_at': now})
    platform_settings.clear()
    platform_settings.refresh(conn, force=True)
    return {'saved': [fields[name][0] for name in fields if name in typed]}


def remove_credentials(conn, gateway, where):
    """Forget the keys saved here; the server's environment variables (if any) apply again."""
    _slot(gateway, where)
    with auth_sessions.transaction(conn):
        removed = auth_sessions.sql(conn, 'DELETE FROM "GatewayCredential" WHERE gateway=? AND environment=?', (gateway, where)).rowcount
    platform_settings.clear()
    platform_settings.refresh(conn, force=True)
    if not removed:
        raise ApiError('no_change', 'No saved keys to remove.', 409)
    return {'removed': removed, 'still_ready': not gateway_settings.missing(gateway, where)}


def test_connection(conn, gateway, where):
    """One read with the real credentials. It creates nothing and moves no money."""
    _slot(gateway, where)
    platform_settings.refresh(conn, force=True)
    absent = gateway_settings.missing(gateway, where)
    if [a for a in absent if a != 'Webhook secret']:
        return {'status': 'not_configured', 'message': 'Missing: ' + ', '.join(absent) + '.'}
    started = time.monotonic()
    try:
        import billing_payu
        accepted = billing_payu.PayU(where).ping()
    except ApiError as error:
        if getattr(error, 'http_status', None) in (401, 403):
            accepted = False
        else:
            return {'status': 'unavailable', 'message': f'{gateway_settings.NAMES[gateway]} did not answer. Try again in a minute.'}
    name = gateway_settings.NAMES[gateway]
    return {'status': 'ok' if accepted else 'refused', 'latency_ms': int((time.monotonic() - started) * 1000),
            'message': (f'{name} accepted the {where} keys. Nothing was created or charged.' + (' Webhook secret is missing.' if absent else '')) if accepted
            else f'{name} refused the {where} keys. Check them in the {name} dashboard.'}


# ── one payment ──────────────────────────────────────────────────────────────

def detail(conn, purchase_id):
    """The payment, its refunds and what happened when, oldest first."""
    import admin_payments
    row = _row(conn, purchase_id)
    emails = _emails(conn)
    price = json.loads(row['price_json'] or '{}')
    state = admin_payments._status(row)
    refunds = [{'id': r['id'], 'amount': r['amount'], 'status': r['status'], 'reason': r['reason'],
                'by': 'the gateway dashboard' if r['actor'] == 'gateway' else _by(emails, r['actor']), 'reference': admin_payments.masked_reference(r['provider_refund_id']),
                'created_at': r['created_at'], 'updated_at': r['updated_at']} for r in billing_refunds.rows(conn, row['id'])]
    events = [{'at': row['created_at'], 'what': 'Payment started', 'tone': 'idle'}]
    if price.get('opened_at'):
        events.append({'at': price['opened_at'], 'what': 'Opened the PayU page', 'tone': 'idle'})
    if row['payment_status'] == 'captured':
        events.append({'at': billing.paid_at(conn, row), 'what': f'{gateway_name(row)} confirmed the payment', 'tone': 'ok'})
    elif row['last_outcome']:
        events.append({'at': row['updated_at'], 'what': {'failed': 'Payment failed', 'cancelled': 'Member cancelled', 'pending': 'Waiting for the bank'}.get(row['last_outcome'], 'Updated')
                       + (f' ({row["last_error_code"]})' if row['last_error_code'] else ''), 'tone': 'bad' if row['last_outcome'] == 'failed' else 'idle'})
    events += [{'at': e['received_at'], 'what': 'Webhook applied: ' + e['kind'], 'tone': 'idle'} for e in db.fetch_all(conn, 'BillingEvent', purchase_id=row['id'])]
    for r in refunds:
        events.append({'at': r['created_at'], 'what': f'Refund of ₹{r["amount"] / 100:,.2f} asked by {r["by"] or "an administrator"}', 'tone': 'idle'})
        if r['status'] in ('processed', 'failed'):
            events.append({'at': r['updated_at'], 'what': 'Refund completed' if r['status'] == 'processed' else 'Refund failed', 'tone': 'ok' if r['status'] == 'processed' else 'bad'})
    remaining = billing_refunds.remaining(conn, row) if row['product'] != 'guru' and row['provider'] == catalog.PROVIDER and row['mode'] == catalog.mode() else 0
    if any(r['status'] in billing_refunds.OPEN for r in refunds):
        remaining = 0
    return {'id': row['id'], 'member': row['user_id'], 'product': row['product'], 'amount': row['amount'], 'mode': row['mode'], 'status': state,
            'provider': row['provider'], 'provider_name': gateway_name(row), 'provider_reference': admin_payments.masked_reference(row['provider_id']),
            'payment_reference': admin_payments.masked_reference(row['payment_id']), 'refunds': refunds, 'refundable': remaining,
            'refunded': sum(r['amount'] for r in refunds if r['status'] == 'processed'), **_check(conn, row),
            'duplicate': row['last_error_code'] == 'DUPLICATE_PAYMENT', 'events': sorted((e for e in events if e['at']), key=lambda e: e['at'])}


def gateway_name(row):
    return catalog.provider_name(row['provider'])


def _row(conn, purchase_id):
    if not isinstance(purchase_id, str) or not 1 <= len(purchase_id) <= 64:
        raise ApiError('validation_error', 'Choose a payment.')
    row = db.fetch_one(conn, 'BillingPurchase', id=purchase_id)
    if not row:
        raise ApiError('not_found', 'Payment not found.', 404)
    return row


def _check(conn, row):
    """May the owner ask PayU about this payment now (check_now)? Reads only; rate-limited by the route."""
    if row['provider'] != catalog.PROVIDER:
        legacy = row['provider'] in catalog.LEGACY_PROVIDERS
        return {'can_refresh': False, 'check_note': 'Made with an earlier payment gateway (legacy): it cannot be checked or refunded here.' if legacy else ''}
    if catalog.mode() == 'disabled' or row['mode'] != catalog.mode() or not row['provider_id']:
        return {'can_refresh': False, 'check_note': ''}
    return {'can_refresh': True, 'check_note': ''}


def check_now(conn, purchase_id):
    """Ask PayU about one payment now, from its detail view (a read at PayU: nothing is charged or
    refunded). An unpaid order is read again; a paid one has its refunds read (and refunds made in
    PayU's dashboard picked up). Returns the refreshed detail."""
    row = _row(conn, purchase_id)
    if row['provider'] != catalog.PROVIDER:
        raise ApiError('legacy_gateway', 'This payment was made with an earlier payment gateway and cannot be checked here.', 409)
    if row['mode'] != catalog.mode():
        raise ApiError('environment_mismatch', f'Paid in {row["mode"]} mode; billing is now in {catalog.mode()} mode.', 409)
    if not row['provider_id']:
        raise ApiError('check_unavailable', 'This payment never reached PayU.', 409)
    conn.commit()                                   # no transaction is held while PayU is asked
    if row['payment_status'] == 'captured':
        billing_refunds.refresh(conn, row['id'])
    else:
        billing.settle(conn, row['user_id'], row['id'], billing.gateway_for(row).status(row))
    return detail(conn, purchase_id)


# ── payment links ────────────────────────────────────────────────────────────

def links(conn):
    emails, now = _emails(conn), int(time.time())
    rows = sorted(db.fetch_all(conn, 'PaymentLink'), key=lambda r: r['created_at'], reverse=True)[:LINK_LIMIT]
    out = []
    for r in rows:
        bought = db.fetch_one(conn, 'BillingPurchase', id=r['purchase_id']) if r['purchase_id'] else None
        state = 'paid' if bought and bought['payment_status'] == 'captured' else 'withdrawn' if r['revoked_at'] else 'expired' if r['expires_at'] < now \
            else 'opened' if bought else 'waiting'
        out.append({'id': r['id'], 'member': r['user_id'], 'product': r['product'], 'status': state, 'created_at': r['created_at'], 'expires_at': r['expires_at'],
                    'by': _by(emails, r['created_by']), 'purchase_id': r['purchase_id'], 'can_withdraw': state in ('waiting', 'opened')})
    return {'links': out, 'ready': bool(payment_links.origin()), 'hours': list(payment_links.HOURS),
            # The one price resolver (billing_catalog.amount): an override shows here exactly as it is charged.
            'products': [{'product': k, 'label': v['label'], 'amount': v['amount']} for k, v in catalog.catalogue().items()]}


# ── webhook log ──────────────────────────────────────────────────────────────

def webhooks(conn, provider='', outcome=''):
    """The webhook log (codes only). Rows from an earlier gateway stay listed, labelled as legacy."""
    if provider not in ('', *gateway_settings.GATEWAYS, *catalog.LEGACY_PROVIDERS) or outcome not in ('', 'ok', 'refused'):
        raise ApiError('validation_error', 'Unknown filter.')
    where, args = [], []
    if provider:
        where.append('provider = ?'); args.append(provider)
    if outcome:
        where.append('http_status < 400' if outcome == 'ok' else 'http_status >= 400')
    rows = auth_sessions.sql(conn, 'SELECT id, provider, kind, outcome, http_status, purchase_id, received_at FROM "PaymentWebhookLog"'
                             + (' WHERE ' + ' AND '.join(where) if where else '') + f' ORDER BY received_at DESC, id LIMIT {WEBHOOK_LIMIT}', tuple(args)).fetchall()
    origin = payment_links.origin()
    return {'events': [{**dict(r), 'provider_name': catalog.provider_name(r['provider'])} for r in rows],
            'endpoints': [{'gateway': g, 'name': gateway_settings.NAMES[g], 'url': (origin or '') + path} for g, path in WEBHOOK_PATHS.items()],
            'providers': [{'value': g, 'label': catalog.provider_name(g)} for g in (*gateway_settings.GATEWAYS, *catalog.LEGACY_PROVIDERS)],
            'limit': WEBHOOK_LIMIT}
