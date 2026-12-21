"""Server-owned, versioned prices. Amounts are integer currency minor units."""
import json
import logging
import os
from api_contract import ApiError

log = logging.getLogger('dhashu.billing_catalog')

# payments-verify (owner decision): the ONE place prices live. Each member pays their own
# share. Change an amount here (or with DHASHU_BILLING_PRICES_JSON) and every pay screen,
# order, receipt and the admin price list follows; the app never sends or stores an amount
# of its own. Read a price ONLY through amount() (or catalogue()), never PRODUCTS[...]['amount'].
# The late-cancellation PENALTY (2026-09-04 user rule, placeholder amount): charged after the
# fact, never a gate. It lives here so this file is the only price list.
LATE_CANCELLATION = 99900
PRODUCTS = {
    'verification': {'amount': 199900, 'label': 'Verification', 'scope': 'user',
                     'unlocks': 'Opens DigiLocker, the live face check and your background checks.'},
    'date_mechanics': {'amount': 99900, 'label': 'Date mechanics', 'scope': 'date', 'both_pay': True,
                       'unlocks': 'Opens date planning for this date once you have both paid.'},
    'relationship_entry': {'amount': 99900, 'label': 'Relationship entry', 'scope': 'pair', 'both_pay': True,
                           'unlocks': 'Opens the relationship entry agreement once you have both paid.'},
    'guru': {'amount': 19900, 'label': 'Guru', 'scope': 'user', 'recurring': True,
             'unlocks': 'Guru chat and guidance. Renews monthly; cancel anytime.'},
    'engagement_marriage': {'amount': 199900, 'label': 'Engagement + Marriage',
                            'scope': 'couple', 'both_pay': True, 'future_dependency': 'active_guru',
                            'unlocks': 'Opens the engagement and marriage checkpoints once you have both paid.'},
    # Payable only by the member who was charged (DateCharge), for that one cancelled date.
    'late_cancellation': {'amount': LATE_CANCELLATION, 'label': 'Late cancellation', 'scope': 'charge',
                          'unlocks': 'Settles the fee for a confirmed date you cancelled less than 24 hours before it.'},
}
# The older 'sandbox' / 'live_pilot' modes only (testers): a Rs 1 test charge. Never used in 'test' or 'live'.
SANDBOX_TEST_AMOUNT = 100
# The smallest price an override may set (Rs 1, PayU's minimum). Both readers below use it.
MINIMUM_PRICE = 100
PRICES_SETTING = 'DHASHU_BILLING_PRICES_JSON'

# PayU is the only payment gateway. Purchases saved before it was (provider values below) stay
# readable for history, receipts and Admin, always labelled as legacy; nothing new uses them.
PROVIDER = 'payu'
LEGACY_GATEWAY = 'razorpay'
LEGACY_PROVIDERS = {LEGACY_GATEWAY: 'Razorpay (legacy)', LEGACY_GATEWAY + '_verification_test_link': 'Razorpay test link (legacy)'}
# prd-pricing (Option A): one Guru entitlement, whatever store sold it. Guru checkout is closed
# (launch_controls.GUIDED_GURU); earlier subscriptions (legacy gateway) still count until they end.
GURU_PROVIDERS = (LEGACY_GATEWAY, 'google_play', 'app_store')


def provider_name(provider):
    """What Admin and receipts call a purchase's gateway (legacy ones say so)."""
    return {PROVIDER: 'PayU', 'google_play': 'Google Play', 'apple': 'App Store', 'app_store': 'App Store',
            **LEGACY_PROVIDERS}.get(provider, provider)


def _overrides(strict):
    try:
        found = json.loads(os.getenv('DHASHU_BILLING_PRICES_JSON', '{}') or '{}')
        if not isinstance(found, dict):
            raise ValueError
        return found
    except (ValueError, TypeError):
        if strict:
            raise ApiError('billing_configuration', 'Invalid price catalogue JSON.', 503) from None
        log.warning('%s is not a JSON object; catalogue prices apply', PRICES_SETTING)
        return {}


def amount(product, strict=False):
    """THE price of a product in paise: DHASHU_BILLING_PRICES_JSON (e.g. {"verification": 1000} = Rs 10)
    when it sets a whole number of paise >= MINIMUM_PRICE, else the catalogue amount above. Every
    reader (pay screens, orders sent to PayU, receipts, the admin price list) comes through here.
    strict=True (checkout) refuses a broken override instead of quietly using the catalogue amount."""
    if product not in PRODUCTS:
        raise ApiError('unknown_product', 'Unknown product.')
    value = _overrides(strict).get(product)
    if value is None:
        return PRODUCTS[product]['amount']
    if type(value) is int and value >= MINIMUM_PRICE:
        return value
    if strict:
        raise ApiError('billing_configuration', 'Invalid configured price.', 503)
    log.warning('%s has an invalid price for %s; the catalogue amount applies', PRICES_SETTING, product)
    return PRODUCTS[product]['amount']


def catalogue():
    """Every product with its current price (amount() applied): what the app and Admin list."""
    return {name: {**item, 'amount': amount(name)} for name, item in PRODUCTS.items()}


GURU_GRACE_SECONDS = 3 * 86400          # owner decision: 3 days after a failed renewal
GURU_CYCLES = 120                        # a subscription's cycle count; 10 years = "until you cancel"


MODES = ('disabled', 'sandbox', 'test', 'live_pilot', 'live')


def mode():
    """DHASHU_BILLING_MODE (default 'disabled' = no gateway). The mode picks the PayU keys and host
    (gateway_settings.environment) and what is charged:
      'test'       PayU TEST keys (PAYU_TEST_MERCHANT_KEY / PAYU_TEST_MERCHANT_SALT, test.payu.in) for every
                   member at the catalogue price (amount()), labelled "Test payment"; no real money moves.
      'live'       owner decision 2026-11-25: PayU LIVE keys (PAYU_MERCHANT_KEY / PAYU_MERCHANT_SALT,
                   secure.payu.in), real charges at the catalogue price (amount()) for every member.
      'sandbox'    older tester mode: test keys, DHASHU_BILLING_TESTERS only, a Rs 1 charge (SANDBOX_TEST_AMOUNT).
      'live_pilot' older tester mode: live keys, testers only, Rs 1. PayU refuses it (use 'live').
    The app's pay flow (pay_service) runs only in CHECKOUT_MODES ('test', 'live')."""
    value = os.getenv('DHASHU_BILLING_MODE', 'disabled')
    if value not in MODES:
        raise ApiError('billing_configuration', 'Invalid billing mode.', 503)
    return value


LIVE_MONEY_MODES = ('live', 'live_pilot')
# Modes where a real PayU checkout runs for every member at the catalogue price.
CHECKOUT_MODES = ('test', 'live')
NO_BYPASS_MODES = LIVE_MONEY_MODES + ('test',)


def test_mode(value=None):
    return (value or mode()) == 'test'


BYPASS_ON = ('1', 'true', 'yes', 'on')
BYPASS_OFF = ('', '0', 'false', 'no', 'off')
BYPASS_NOTICE = ('PAYMENT BYPASS ON (DHASHU_PAYMENT_BYPASS=1): every paid step is unlocked, '
                 'no checkout opens and nothing is charged. Development only; impossible in test and live billing modes.')


# sec-pay drafted the same switch as DHASHU_FEES_WAIVED. It is read only as a deprecated
# alias of DHASHU_PAYMENT_BYPASS, so there is ONE bypass rule (payment_bypass below).
BYPASS_SETTINGS = ('DHASHU_PAYMENT_BYPASS', 'DHASHU_FEES_WAIVED')


def _bypass_values(env):
    return {name: str(env.get(name, '')).strip().lower() for name in BYPASS_SETTINGS}


def payment_bypass_requested(environ=None):
    """DHASHU_PAYMENT_BYPASS (or its deprecated alias) as set (strict: ambiguous values
    count as off here and are refused by startup_check)."""
    env = os.environ if environ is None else environ
    return any(value in BYPASS_ON for value in _bypass_values(env).values())


def payment_bypass(environ=None):
    """Owner decision 2026-11-27: development bypass. True only when DHASHU_PAYMENT_BYPASS
    is on AND the billing mode moves no real money (never 'live' or 'live_pilot'; an
    invalid mode also counts as off). Every fee gate, the verification payment and
    checkout read this one function."""
    env = os.environ if environ is None else environ
    if not payment_bypass_requested(env):
        return False
    return env.get('DHASHU_BILLING_MODE', 'disabled') in ('disabled', 'sandbox')


def real_billing(uid):
    """True when this member's payments go through PayU (never the simulation)."""
    if payment_bypass():
        return False
    return mode() in CHECKOUT_MODES or pilot_user(uid)


def price(uid, product):
    if payment_bypass():
        raise ApiError('payment_bypass', 'Test mode: payments are off, so there is nothing to pay.', 409)
    if mode() == 'disabled':
        raise ApiError('billing_disabled', 'Payment checkout is not enabled.', 503)
    if mode() not in CHECKOUT_MODES and not pilot_user(uid):
        raise ApiError('billing_pilot_only', 'Checkout is currently limited to payment testers.', 403)
    if product not in PRODUCTS:
        raise ApiError('unknown_product', 'Unknown product.')
    # Deployment-owned market; never accept country, currency or amount from a client.
    market = os.getenv('DHASHU_BILLING_MARKET', 'IN')
    if market != 'IN':
        raise ApiError('market_unavailable', 'This market has no active billing adapter.', 409)
    listed = amount(product, strict=True)        # the one resolver; a broken override refuses checkout
    live = mode() == 'live'
    full = mode() in CHECKOUT_MODES     # test mode charges the REAL catalogue price (PayU test money)
    return {**PRODUCTS[product], 'product': product, 'country': market, 'currency': 'INR',
            'catalog_amount': listed, 'amount': listed if full else SANDBOX_TEST_AMOUNT, 'mode': mode(),
            'version': os.getenv('DHASHU_BILLING_PRICE_VERSION', 'india-v1'),
            'test_payment': not live,
            'tax_treatment': 'inclusive-total' if live else 'test-payment' if full else 'test-price-total',
            'recurring': product == 'guru'}


def pilot_user(uid):
    return mode() != 'disabled' and uid in set(os.getenv('DHASHU_BILLING_TESTERS','').replace(' ','').split(','))


def route(channel):
    # Native digital purchases cannot quietly fall through to an external gateway.
    if channel in ('ios', 'android'):
        raise ApiError('store_billing_required', 'Native digital purchases require the configured store billing integration.', 409)
    if channel != 'web':
        raise ApiError('invalid_channel', 'Unsupported billing channel.')
    return PROVIDER


def production(environ=None):
    env = os.environ if environ is None else environ
    return (env.get('RAILWAY_ENVIRONMENT_NAME') or env.get('RAILWAY_ENVIRONMENT') or env.get('DHASHU_ENVIRONMENT') or '').lower() == 'production'


def validate_bypass(environ=None):
    """Payment bypass: an ambiguous value, or the bypass while real money can move, is
    refused in every environment (member web and admin services). Names only."""
    env = os.environ if environ is None else environ
    value = env.get('DHASHU_BILLING_MODE', 'disabled')
    for name, raw_bypass in _bypass_values(env).items():
        if raw_bypass not in BYPASS_ON + BYPASS_OFF:
            raise RuntimeError(name + ' must be 1 or 0.')
        if raw_bypass in BYPASS_ON and value in NO_BYPASS_MODES:
            raise RuntimeError('Billing configuration refused: ' + name + ' cannot be on while '
                               'DHASHU_BILLING_MODE is ' + value + '. Remove ' + name + '.')


_provider_warned = False


def provider_setting(environ=None):
    """DHASHU_PAYMENT_PROVIDER. PayU is the only gateway: unset or 'payu' is fine; any other value
    (an old setting) is logged as a warning and PayU is used anyway. Never refuses to start."""
    global _provider_warned
    env = os.environ if environ is None else environ
    chosen = str(env.get('DHASHU_PAYMENT_PROVIDER', '')).strip().lower()
    if chosen not in ('', PROVIDER) and not _provider_warned:
        _provider_warned = True          # once per process, not on every payment
        log.warning('DHASHU_PAYMENT_PROVIDER is not payu; PayU is the only payment gateway and is used. Set it to payu or remove it.')
    return PROVIDER


def startup_check(environ=None):
    """Refuse to start a web process with unsafe billing settings. Names only in the
    message, never values. Raises RuntimeError; returns None when fine.

    Every environment: the payment bypass is refused in 'test' and the live modes
    (validate_bypass), and the PayU test key may never be the live key.
    Production with billing on: 'sandbox' is refused. DHASHU_PAYMENT_PROVIDER other than payu
    only logs a warning (provider_setting)."""
    env = os.environ if environ is None else environ
    value = env.get('DHASHU_BILLING_MODE', 'disabled')
    validate_bypass(env)
    if value not in MODES:
        raise RuntimeError('Billing configuration refused: DHASHU_BILLING_MODE must be one of ' + ', '.join(MODES) + '.')
    if value == 'disabled':
        return None
    provider_setting(env)
    problems = []
    if env.get('PAYU_TEST_MERCHANT_KEY') and env.get('PAYU_TEST_MERCHANT_KEY') == env.get('PAYU_MERCHANT_KEY'):
        problems.append('PAYU_TEST_MERCHANT_KEY must not be the live PayU key')
    if production(env) and value == 'sandbox':
        problems.append('sandbox mode is not allowed in production (use DHASHU_BILLING_MODE=test)')
    if problems:
        raise RuntimeError('Billing configuration refused: ' + '; '.join(problems) + '. See docs/PAYMENTS.md.')
    return None


def startup_notice(environ=None):
    """The line the web process logs at startup while the bypass is on (else None)."""
    return BYPASS_NOTICE if payment_bypass(environ) else None
