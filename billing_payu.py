"""PayU India: hosted checkout, verify, refund and refund status. A small client: the only payment gateway.

Nothing the browser brings back is ever believed on its own. The reverse hash shows the message came
from PayU; the payment itself is always read again with PayU's verify API before anything is granted.
No key, salt, hash or provider text is logged or returned in an error.

PayU has no test keys for this account today, so real keys work in DHASHU_BILLING_MODE=live only.
Any other mode reads the separate PAYU_TEST_* slot and PayU's test hosts.
"""
import hashlib
import hmac
import json
import re
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation
from urllib.error import HTTPError, URLError

import billing_catalog as catalog
import gateway_settings
import resilience
from api_contract import ApiError

HOSTS = {'live': ('https://secure.payu.in/_payment', 'https://info.payu.in/merchant/postservice.php?form=2'),
         'test': ('https://test.payu.in/_payment', 'https://test.payu.in/merchant/postservice.php?form=2')}
PAYMENT_ID = re.compile(r'[0-9]{4,30}')
REQUEST_ID = re.compile(r'[A-Za-z0-9]{1,40}')
CANCELLED = ('usercancelled', 'dropped')
RESPONSE_BYTES = 1_000_000


def txnid(purchase_id):
    """The PayU transaction id of a purchase (25 characters, PayU's limit). Always the same one for a
    purchase, so PayU itself refuses a second successful payment for it."""
    return 'ds' + purchase_id[:23]


def rupees(paise_value):
    """Paise to PayU's decimal rupees, with integers only (no floating point)."""
    return f'{paise_value // 100}.{paise_value % 100:02d}'


def paise(value):
    """PayU's decimal rupees to paise, or None for anything that is not a plain amount in whole paise."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    text = str(value).strip()
    if not re.fullmatch(r'[0-9]{1,12}(\.[0-9]{1,6})?', text):
        return None
    try:
        amount = Decimal(text) * 100
    except InvalidOperation:
        return None
    return int(amount) if amount == amount.to_integral_value() else None


def _sha512(*parts):
    return hashlib.sha512('|'.join(parts).encode('utf-8')).hexdigest()


def _text(value):
    return value if isinstance(value, str) else ''


def request_hash(fields, salt):
    """key|txnid|amount|productinfo|firstname|email|udf1..udf5||||||salt"""
    return _sha512(*(_text(fields.get(name)) for name in ('key', 'txnid', 'amount', 'productinfo', 'firstname', 'email',
                                                          'udf1', 'udf2', 'udf3', 'udf4', 'udf5')), '', '', '', '', '', salt)


def response_hash(fields, salt):
    """salt|status||||||udf5..udf1|email|firstname|productinfo|amount|txnid|key, with the additional
    charges in front and the split information after the status when PayU sends them."""
    charges = _text(fields.get('additional_charges')) or _text(fields.get('additionalCharges'))
    split = _text(fields.get('splitInfo'))
    return _sha512(*([charges] if charges else []), salt, _text(fields.get('status')), *([split] if split else []), '', '', '', '', '',
                   *(_text(fields.get(name)) for name in ('udf5', 'udf4', 'udf3', 'udf2', 'udf1', 'email', 'firstname', 'productinfo',
                                                          'amount', 'txnid', 'key')))


def _unavailable():
    return ApiError('provider_unavailable', 'Payment provider response unavailable. Check status before retrying.', 503)


class PayU:
    def __init__(self, environment=None):
        # environment is given only by Admin's connection test (a read); everything else follows the billing mode.
        mode = catalog.mode()
        self.environment = environment or gateway_settings.environment(mode)
        self.key = gateway_settings.value('payu', 'merchant_key', self.environment)
        self.salt = gateway_settings.value('payu', 'salt', self.environment)
        if not self.key or not self.salt or (mode == 'live_pilot' and not environment):
            raise ApiError('gateway_configuration', 'Matching PayU credentials are required.', 503)
        if self.environment == 'test' and self.key == gateway_settings.value('payu', 'merchant_key', 'live'):
            raise ApiError('gateway_configuration', 'A live PayU key cannot be used outside live billing.', 503)
        self.checkout_url, self.api_url = HOSTS[self.environment]

    # ── browser checkout ─────────────────────────────────────────────────────

    def form(self, purchase, label, contact, return_url):
        """The signed fields our page posts to PayU. The amount is the saved purchase's own."""
        fields = {'key': self.key, 'txnid': purchase['provider_id'], 'amount': rupees(purchase['amount']),
                  'productinfo': ' '.join(re.sub(r'[^A-Za-z0-9 ]+', ' ', label).split())[:100] or 'DhaShu', 'firstname': 'Member',
                  'email': contact['email'], 'phone': contact['phone'], 'surl': return_url, 'furl': return_url, 'curl': return_url,
                  'udf1': purchase['id'], 'udf2': '', 'udf3': '', 'udf4': '', 'udf5': ''}
        return {**fields, 'hash': request_hash(fields, self.salt)}

    def authentic(self, fields):
        """True when a browser return or a webhook really was signed by PayU for this merchant."""
        supplied = fields.get('hash')
        if not isinstance(supplied, str) or not re.fullmatch(r'[A-Fa-f0-9]{128}', supplied):
            return False
        if not hmac.compare_digest(_text(fields.get('key')).encode(), self.key.encode()):
            return False
        return hmac.compare_digest(response_hash(fields, self.salt), supplied.lower())

    # ── server API ───────────────────────────────────────────────────────────

    def call(self, command, *variables):
        fields = {'key': self.key, 'command': command, 'hash': _sha512(self.key, command, str(variables[0]), self.salt)}
        fields.update({f'var{n}': str(value) for n, value in enumerate(variables, 1)})
        request = urllib.request.Request(self.api_url, data=urllib.parse.urlencode(fields).encode(), method='POST',
                                         headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json',
                                                  'User-Agent': 'DhaShuBilling/1.0'})
        try:
            with resilience.call('payu', urllib.request.urlopen, request, timeout=20) as response:
                body = json.loads(response.read(RESPONSE_BYTES))
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as failure:      # a circuit-open error is a ConnectionError
            # A failed answer to a refund is ambiguous: the caller checks, it never repeats blindly.
            error = _unavailable()
            error.http_status = getattr(failure, 'code', None)
            raise error from None
        if not isinstance(body, dict):
            raise _unavailable()
        return body

    def payment(self, transaction):
        """What PayU says about one transaction id: the payment in our own shape, or None when PayU has
        no such transaction. 'captured' needs both PayU statuses to say so."""
        details = self.call('verify_payment', transaction).get('transaction_details')
        found = details.get(transaction) if isinstance(details, dict) else None
        if not isinstance(found, dict):
            raise _unavailable()
        status, detail = _text(found.get('status')).lower(), _text(found.get('unmappedstatus')).lower()
        if status == 'not found':
            return None
        if found.get('txnid') not in (None, '', transaction):
            raise ApiError('payment_mismatch', 'Payment does not match the saved purchase.', 409)
        if status == 'success' and detail == 'captured':
            state = 'captured'
        elif status == 'success' and detail == 'auth':
            state = 'authorized'
        elif status == 'failure' or detail in CANCELLED:
            state = 'failed'
        elif detail == 'initiated':
            state = 'started'           # PayU's page was opened; nothing was submitted yet
        else:
            state = 'pending'
        payment_id = str(found.get('mihpayid') or '')
        if state in ('captured', 'authorized') and not PAYMENT_ID.fullmatch(payment_id):
            raise _unavailable()
        amount = paise(found.get('transaction_amount'))
        code = _text(found.get('error_code')).upper()
        return {'id': payment_id, 'status': state, 'amount': amount if amount is not None else paise(found.get('amt')), 'currency': 'INR',
                'amount_refunded': 0, 'cancelled': detail in CANCELLED,
                'error_code': code if re.fullmatch(r'[A-Z0-9_]{1,64}', code) else None}

    def refund(self, payment_id, token, amount):
        """{'id', 'status'}: 'pending' once PayU queued it, 'failed' when PayU refused it, 'unknown' when
        the token was already used (an earlier answer was lost: ask for the status)."""
        body = self.call('cancel_refund_transaction', payment_id, token, rupees(amount))
        reference = str(body.get('request_id') or body.get('txn_update_id') or '')
        if str(body.get('status')) == '1' or str(body.get('error_code')) == '102':
            return {'id': reference if REQUEST_ID.fullmatch(reference) else None, 'status': 'pending'}
        if 'token already used' in _text(body.get('msg')).lower():
            return {'id': None, 'status': 'unknown'}
        if str(body.get('status')) != '0':
            raise _unavailable()          # not an answer we understand: check, never assume it was refused
        return {'id': None, 'status': 'failed'}

    def refunds(self, payment_id):
        """Every refund PayU holds for a payment: [{'id', 'token', 'amount', 'status'}]."""
        details = self.call('check_action_status', payment_id, 'payuid').get('transaction_details')
        if not isinstance(details, dict):
            raise _unavailable()
        found = details.get(str(payment_id))
        if not isinstance(found, dict):
            return []                     # PayU answers with the text "No action status found"
        out = []
        for item in found.values():
            if not isinstance(item, dict) or _text(item.get('action')).lower() not in ('refund', 'cancel'):
                continue
            state = _text(item.get('status')).lower()
            out.append({'id': str(item.get('request_id') or '') or None, 'token': _text(item.get('token')), 'amount': paise(item.get('amt')),
                        'status': 'processed' if state == 'success' else 'failed' if state in ('failure', 'failed') else 'pending'})
        return out

    def ping(self):
        """A read for a transaction that cannot exist: proves the key and salt, moves no money."""
        probe = 'ds' + '0' * 23
        details = self.call('verify_payment', probe).get('transaction_details')
        return isinstance(details, dict) and probe in details
