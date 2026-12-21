"""The payment gateway credentials. PayU is the only gateway (billing_catalog.PROVIDER).

Credentials: a value the owner saved in Admin (encrypted with DHASHU_GATEWAY_ENCRYPTION_KEY) wins
over the environment variable. They are read here, on the server, and nowhere else: never logged,
never sent to the app and never shown again after they are saved.

Live and test credentials are separate slots. The billing mode picks the slot, so a test or
sandbox service can never reach a live credential and move real money:
    live, live_pilot -> live  (PAYU_MERCHANT_KEY, PAYU_MERCHANT_SALT; secure.payu.in)
    test, sandbox    -> test  (PAYU_TEST_MERCHANT_KEY, PAYU_TEST_MERCHANT_SALT; test.payu.in)
"""
import logging
import os
import re

import billing_catalog as catalog
import platform_settings
from api_contract import ApiError

log = logging.getLogger('dhashu.gateway_settings')

GATEWAYS = (catalog.PROVIDER,)
ENVIRONMENTS = ('live', 'test')
ENCRYPTION_KEY = 'DHASHU_GATEWAY_ENCRYPTION_KEY'
NAMES = {catalog.PROVIDER: 'PayU'}
# field: (label, required for a payment, format). Formats reject pasted labels, spaces and quotes.
_TOKEN = re.compile(r'[A-Za-z0-9_\-]{4,200}')
_PRINTABLE = re.compile(r'[\x21-\x7e]{8,4096}')
FIELDS = {
    'payu': {'merchant_key': ('Merchant key', True, _TOKEN),
             'salt': ('Salt', True, _PRINTABLE),
             'merchant_id': ('Merchant ID (MID)', False, re.compile(r'[0-9]{4,20}')),
             'client_id': ('Client ID', False, _PRINTABLE),
             'client_secret': ('Client secret', False, _PRINTABLE)},
}


def _from_environment(gateway, environment, field):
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
    return 'server' if _from_environment(gateway, where, field).strip() else None


def missing(gateway, where=None):
    """Labels of the required credentials this environment does not have."""
    where = where or environment()
    return [label for field, (label, required, _) in FIELDS[gateway].items() if required and not value(gateway, field, where)]


def provider():
    """The gateway new payments use: always PayU. An old DHASHU_PAYMENT_PROVIDER value only logs a warning."""
    return catalog.provider_setting()


def require_ready(gateway=catalog.PROVIDER):
    """Refuse a payment setup that would leave members unable to pay."""
    if gateway not in GATEWAYS:
        raise ApiError('validation_error', 'PayU is the only payment gateway.')
    mode = catalog.mode()
    if mode == 'disabled':
        return
    if mode == 'live_pilot':
        raise ApiError('gateway_configuration', 'PayU is not available in live pilot billing. Use live billing.', 409)
    absent = missing(gateway)
    if absent:
        raise ApiError('gateway_configuration', f'{NAMES[gateway]} has no {environment()} credentials for: ' + ', '.join(absent) + '.', 409)
