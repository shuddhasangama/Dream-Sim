"""Which payment gateway is active, and the gateway credentials.

Active gateway: the owner's stored choice (Admin > Payments), else DHASHU_PAYMENT_PROVIDER, else
Razorpay. Guru (a subscription) always stays on Razorpay / the app stores, whatever is chosen here.

Credentials: a value the owner saved in Admin (encrypted with DHASHU_GATEWAY_ENCRYPTION_KEY) wins
over the environment variable. They are read here, on the server, and nowhere else: never logged,
never sent to the app and never shown again after they are saved.

Live and test credentials are separate slots. The billing mode picks the slot, so a test or
sandbox service can never reach a live credential and move real money:
    live, live_pilot -> live        test, sandbox -> test
"""
import logging
import os
import re

import billing_catalog as catalog
import platform_settings
from api_contract import ApiError

log = logging.getLogger('dhashu.gateway_settings')

GATEWAYS = ('razorpay', 'payu')
ENVIRONMENTS = ('live', 'test')
ENCRYPTION_KEY = 'DHASHU_GATEWAY_ENCRYPTION_KEY'
NAMES = {'razorpay': 'Razorpay', 'payu': 'PayU'}
# field: (label, required for a payment, format). Formats reject pasted labels, spaces and quotes.
_TOKEN = re.compile(r'[A-Za-z0-9_\-]{4,200}')
_PRINTABLE = re.compile(r'[\x21-\x7e]{8,4096}')
FIELDS = {
    'razorpay': {'key_id': ('Key ID', True, re.compile(r'rzp_(live|test)_[A-Za-z0-9]{6,60}')),
                 'key_secret': ('Key secret', True, _TOKEN),
                 'webhook_secret': ('Webhook secret', True, re.compile(r'[\x21-\x7e]{16,200}')),
                 'guru_plan_id': ('Guru plan ID', False, re.compile(r'plan_[A-Za-z0-9]{4,60}'))},
    'payu': {'merchant_key': ('Merchant key', True, _TOKEN),
             'salt': ('Salt', True, _PRINTABLE),
             'merchant_id': ('Merchant ID (MID)', False, re.compile(r'[0-9]{4,20}')),
             'client_id': ('Client ID', False, _PRINTABLE),
             'client_secret': ('Client secret', False, _PRINTABLE)},
}


def _from_environment(gateway, environment, field):
    if gateway == 'razorpay':     # one set of variables; the key id prefix says which environment it is for
        return {'key_id': os.environ.get('RAZORPAY_KEY_ID', ''), 'key_secret': os.environ.get('RAZORPAY_KEY_SECRET', ''),
                'webhook_secret': os.environ.get('RAZORPAY_WEBHOOK_SECRET', ''),
                'guru_plan_id': os.environ.get('RAZORPAY_GURU_PLAN_ID', '') or os.environ.get('RAZORPAY_GURU_TEST_PLAN_ID', '')}[field]
    if environment == 'live':
        return {'merchant_key': os.environ.get('PAYU_MERCHANT_KEY', ''), 'salt': os.environ.get('PAYU_MERCHANT_SALT', ''),
                'merchant_id': os.environ.get('PAYU_MERCHANT_ID', ''), 'client_id': os.environ.get('PAYU_CLIENT_ID', ''),
                'client_secret': os.environ.get('PAYU_CLIENT_SECRET', '')}[field]
    return {'merchant_key': os.environ.get('PAYU_TEST_MERCHANT_KEY', ''), 'salt': os.environ.get('PAYU_TEST_MERCHANT_SALT', ''),
            'merchant_id': '', 'client_id': '', 'client_secret': ''}[field]


def environment(mode=None):
    return 'live' if (mode or catalog.mode()) in catalog.LIVE_MONEY_MODES else 'test'


def cipher():
    import crypto_keys
    return crypto_keys.cipher('DHASHU_GATEWAY_ENCRYPTION_KEY')


def storage_ready():
    """True when credentials can be saved and read in Admin (the encryption key is set and valid)."""
    if not os.getenv('DHASHU_GATEWAY_ENCRYPTION_KEY'):
        return False
    try:
        cipher()
        return True
    except (KeyError, ValueError):
        return False


def value(gateway, field, where=None):
    """One credential for the current (or given) environment, '' when it is not set."""
    where = where or environment()
    if field not in FIELDS[gateway]:
        raise KeyError(field)
    saved = platform_settings.credentials().get((gateway, where, field))
    if saved:
        from cryptography.fernet import InvalidToken
        try:
            return cipher().decrypt(saved.encode('ascii')).decode('utf-8')
        except (InvalidToken, KeyError, ValueError):
            # Never fall back to another account's variable: the owner saved this one on purpose.
            log.error('saved gateway credential cannot be opened gateway=%s environment=%s field=%s', gateway, where, field)
            return ''
    return _from_environment(gateway, where, field).strip()


def source(gateway, field, where):
    """'admin' (saved by the owner), 'server' (environment variable) or None. Never the value."""
    if platform_settings.credentials().get((gateway, where, field)):
        return 'admin'
    found = _from_environment(gateway, where, field).strip()
    if gateway == 'razorpay' and found:
        prefix = 'rzp_live_' if where == 'live' else 'rzp_test_'
        if not _from_environment('razorpay', where, 'key_id').startswith(prefix):
            return None
    return 'server' if found else None


def missing(gateway, where=None):
    """Labels of the required credentials this environment does not have."""
    where = where or environment()
    absent = [label for field, (label, required, _) in FIELDS[gateway].items() if required and not value(gateway, field, where)]
    if gateway == 'razorpay' and not absent:
        if not value('razorpay', 'key_id', where).startswith('rzp_live_' if where == 'live' else 'rzp_test_'):
            absent.append('Key ID')
    return absent


def provider():
    """The gateway new one-time payments use."""
    stored = platform_settings.stored(platform_settings.PROVIDER_KEY)
    if stored in GATEWAYS:
        return stored
    configured = os.environ.get('DHASHU_PAYMENT_PROVIDER', 'razorpay').strip().lower()
    return configured if configured in GATEWAYS else 'razorpay'


def require_ready(gateway):
    """Refuse a switch that would leave members unable to pay."""
    if gateway not in GATEWAYS:
        raise ApiError('validation_error', 'Choose Razorpay or PayU.')
    mode = catalog.mode()
    if mode == 'disabled':
        return
    if gateway == 'payu' and mode == 'live_pilot':
        raise ApiError('gateway_configuration', 'PayU is not available in live pilot billing. Use live billing.', 409)
    absent = missing(gateway)
    if absent:
        raise ApiError('gateway_configuration', f'{NAMES[gateway]} has no {environment()} credentials for: ' + ', '.join(absent)
                       + '. Add them before switching.', 409)
