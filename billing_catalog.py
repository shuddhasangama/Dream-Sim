"""Server-owned, versioned prices. Amounts are integer currency minor units."""
import json
import os
from api_contract import ApiError

# payments-verify (owner decision): the ONE place prices live. Each member pays their own
# share. Change an amount here (or with DHASHU_BILLING_PRICES_JSON) and every pay screen,
# order and receipt follows; the app never sends or stores an amount of its own.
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
# prd-pricing (Option A): one Guru entitlement, whatever store sold it. Today only Razorpay
# sells it; Google Play (Android user choice billing) and Apple in-app purchase plug in later.
GURU_PROVIDERS = ('razorpay', 'google_play', 'app_store')


def amount(product):
    """The catalogue amount in paise for a product (DHASHU_BILLING_PRICES_JSON applies)."""
    if product not in PRODUCTS:
        raise ApiError('unknown_product', 'Unknown product.')
    try:
        overrides = json.loads(os.getenv('DHASHU_BILLING_PRICES_JSON', '{}'))
    except ValueError:
        overrides = {}
    value = overrides.get(product) if isinstance(overrides, dict) else None
    return value if type(value) is int and value >= 100 else PRODUCTS[product]['amount']


GURU_GRACE_SECONDS = 3 * 86400          # owner decision: 3 days after a failed renewal
GURU_CYCLES = 120                        # Razorpay needs a cycle count; 10 years = "until you cancel"


MODES = ('disabled', 'sandbox', 'test', 'live_pilot', 'live')


def mode():
    """DHASHU_BILLING_MODE (default 'disabled' = no gateway). 'sandbox' = Razorpay test keys, testers only, Rs 1. 'live_pilot' = live
    keys, testers only, Rs 1. 'live' = owner decision 2026-11-25: real charges at the
    catalogue price for every member (live keys only; see docs/PAYMENTS_GO_LIVE.md).
    'test' = payments-verify owner decision: Razorpay TEST keys (rzp_test_...) for every
    member at the REAL catalogue price, labelled "Test payment"; no real money moves.
    Allowed in production. Switching to live = DHASHU_BILLING_MODE=live + live keys."""
    value = os.getenv('DHASHU_BILLING_MODE', 'disabled')
    if value not in MODES:
        raise ApiError('billing_configuration', 'Invalid billing mode.', 503)
    return value


LIVE_MONEY_MODES = ('live', 'live_pilot')
# Modes where a real Razorpay checkout runs for every member at the catalogue price.
CHECKOUT_MODES = ('test', 'live')
NO_BYPASS_MODES = LIVE_MONEY_MODES + ('test',)


def test_mode(value=None):
    return (value or mode()) == 'test'


def key_prefix(value=None):
    """The Razorpay key id prefix a billing mode requires."""
    return 'rzp_test_' if (value or mode()) in ('sandbox', 'test') else 'rzp_live_'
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
    """True when this member's payments go through Razorpay (never the simulation)."""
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
    try:
        overrides = json.loads(os.getenv('DHASHU_BILLING_PRICES_JSON', '{}'))
        if not isinstance(overrides,dict):
            raise ValueError()
    except (ValueError,TypeError):
        raise ApiError('billing_configuration','Invalid price catalogue JSON.',503) from None
    amount = overrides.get(product, PRODUCTS[product]['amount'])
    if type(amount) is not int or amount < 100:
        raise ApiError('billing_configuration', 'Invalid configured price.', 503)
    live = mode() == 'live'
    full = mode() in CHECKOUT_MODES     # test mode charges the REAL catalogue price (Razorpay test money)
    return {**PRODUCTS[product], 'product': product, 'country': market, 'currency': 'INR',
            'catalog_amount': amount, 'amount': amount if full else SANDBOX_TEST_AMOUNT, 'mode': mode(),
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
    return 'razorpay'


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


def startup_check(environ=None):
    """Refuse to start a web process with unsafe billing settings. Names only in the
    message, never values. Raises RuntimeError; returns None when fine.

    Every environment: a key id that does not match the mode is refused (rzp_live_ in
    'test' or 'sandbox', rzp_test_ in 'live' or 'live_pilot'), and the payment bypass is
    refused in 'test' and the live modes (validate_bypass).
    Production with billing on: 'sandbox' is refused; 'test' and the live modes need the
    matching key id, the key secret and a webhook secret of 16+ characters."""
    env = os.environ if environ is None else environ
    value = env.get('DHASHU_BILLING_MODE', 'disabled')
    validate_bypass(env)
    if value not in MODES:
        raise RuntimeError('Billing configuration refused: DHASHU_BILLING_MODE must be one of ' + ', '.join(MODES) + '.')
    if value == 'disabled':
        return None
    problems = []
    chosen = str(env.get('DHASHU_PAYMENT_PROVIDER', '')).strip().lower()
    if chosen not in ('', 'razorpay', 'payu'):
        problems.append('DHASHU_PAYMENT_PROVIDER must be razorpay or payu')
    if env.get('PAYU_TEST_MERCHANT_KEY') and env.get('PAYU_TEST_MERCHANT_KEY') == env.get('PAYU_MERCHANT_KEY'):
        problems.append('PAYU_TEST_MERCHANT_KEY must not be the live PayU key')
    key = env.get('RAZORPAY_KEY_ID', '')
    wanted = key_prefix(value)
    if key and not key.startswith(wanted):
        wrong = 'LIVE key (rzp_live_...)' if wanted == 'rzp_test_' else 'TEST key (rzp_test_...)'
        problems.append('a Razorpay ' + wrong + ' in RAZORPAY_KEY_ID is not allowed when DHASHU_BILLING_MODE is ' + value)
    if production(env):
        if value == 'sandbox':
            problems.append('Razorpay TEST keys / sandbox mode are not allowed in production (use DHASHU_BILLING_MODE=test)')
        # With PayU as the configured gateway Razorpay only sells Guru, so it may be left unset.
        if value in ('test', 'live', 'live_pilot') and (chosen != 'payu' or key):
            if not key:
                problems.append('RAZORPAY_KEY_ID must be a ' + ('test' if wanted == 'rzp_test_' else 'live') + ' key (' + wanted + '...)')
            if not env.get('RAZORPAY_KEY_SECRET'):
                problems.append('RAZORPAY_KEY_SECRET is missing')
            if len(env.get('RAZORPAY_WEBHOOK_SECRET', '')) < 16:
                problems.append('RAZORPAY_WEBHOOK_SECRET is missing or shorter than 16 characters')
    if problems:
        raise RuntimeError('Billing configuration refused: ' + '; '.join(problems) + '. See docs/PAYMENTS.md.')
    return None


def startup_notice(environ=None):
    """The line the web process logs at startup while the bypass is on (else None)."""
    return BYPASS_NOTICE if payment_bypass(environ) else None
