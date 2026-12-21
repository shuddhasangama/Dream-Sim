"""One interface for the payment gateway. PayU is the only one (billing_catalog.PROVIDER).

pay_service and billing_service decide what is sold, to whom and what it unlocks. A gateway only
moves the money, always through the same steps:

    create_order    a provider order for a saved purchase -> its provider id
    build_checkout  what the app / hosted page is given to open that order
    verify          a browser's "it worked": check who signed it, then read the payment from the gateway
    status          read the payment(s) of an order from the gateway
    refund          ask for a refund, once (refund_status reads it back)

Payments come back in one shape: {'id', 'status', 'amount' (paise), 'currency', 'amount_refunded'},
with status captured / authorized / pending / started / failed. Only 'captured' ever grants anything,
and billing_service.apply_payment checks the amount again before it does.
"""
from abc import ABC, abstractmethod

import billing_catalog as catalog
import billing_payu
from api_contract import ApiError

# The gateways new one-time payments can be made with. Purchases from an earlier gateway
# (catalog.LEGACY_PROVIDERS) stay in history and keep what they unlocked; they are never reopened.
ONE_TIME = (catalog.PROVIDER,)


def mismatch(security=None):
    error = ApiError('payment_mismatch', 'Payment does not match the saved purchase.', 409)
    error.security = security
    return error


def unsigned():
    error = ApiError('invalid_signature', 'Payment could not be confirmed.', 400)
    error.security = 'payment_signature_invalid'
    return error


def unavailable():
    return ApiError('provider_unavailable', 'Payment provider response unavailable. Check status before retrying.', 503)


class PaymentGateway(ABC):
    name = ''

    @abstractmethod
    def create_order(self, purchase):
        """The provider id of a new order for this saved purchase."""

    @abstractmethod
    def build_checkout(self, purchase, label):
        """Public checkout options. Never a secret, a salt or a signed form."""

    @abstractmethod
    def verify(self, purchase, fields, settled=False):
        """Authenticate the browser's fields, then return the payment read from the gateway. With
        settled=True (already paid) only the authentication runs and None is returned."""

    @abstractmethod
    def status(self, purchase):
        """Every payment the gateway holds for this order."""

    @abstractmethod
    def refund(self, purchase, refund):
        """Ask for one refund: {'id', 'status': processed / pending / failed}."""

    @abstractmethod
    def refund_status(self, purchase, refund):
        """The gateway's record of one refund, or None when it has none."""


class PayUGateway(PaymentGateway):
    name = 'payu'

    def __init__(self, client=None):
        self.client = client or billing_payu.PayU()

    def create_order(self, purchase):
        # PayU has no order call: the transaction starts when the signed form is posted.
        return billing_payu.txnid(purchase['id'])

    def build_checkout(self, purchase, label):
        # The signed form is built only inside our own hosted page (form below), never for the app.
        return {'provider': self.name, 'description': label}

    def form(self, purchase, label, contact, return_url):
        return self.client.checkout_url, self.client.form(purchase, label, contact, return_url)

    def verify(self, purchase, fields, settled=False):
        if not self.client.authentic(fields):
            raise unsigned()
        if fields.get('txnid') != purchase['provider_id'] or fields.get('udf1') not in (None, '', purchase['id']):
            raise mismatch()
        if billing_payu.paise(fields.get('amount')) != purchase['amount']:
            raise mismatch('payment_amount_mismatch')
        if settled:
            return None
        found = self.status(purchase)
        return found[0] if found else {'status': 'started'}

    def status(self, purchase):
        payment = self.client.payment(purchase['provider_id'])
        if payment and payment['status'] in ('captured', 'authorized') and payment['amount'] != purchase['amount']:
            raise mismatch('payment_amount_mismatch')
        return [payment] if payment else []

    def refund(self, purchase, refund):
        result = self.client.refund(purchase['payment_id'], refund['token'], refund['amount'])
        if result['status'] == 'unknown':
            return self.refund_status(purchase, refund) or {'id': None, 'status': 'pending'}
        return result

    def refund_status(self, purchase, refund):
        return next((r for r in self.refunds(purchase) if r['token'] == refund['token']
                     or (refund['provider_refund_id'] and r['id'] == refund['provider_refund_id'])), None)

    def refunds(self, purchase):
        return self.client.refunds(purchase['payment_id'])


GURU_CLOSED = 'guru_checkout_unavailable'
GURU_CLOSED_MESSAGE = 'Guru subscriptions are not available right now. We will let you know when you can subscribe.'


def active(product):
    """The gateway a NEW order for this product uses: PayU. A Guru subscription cannot be sold
    (PayU here is one-time payments only), so it is refused with a clear message."""
    if catalog.PRODUCTS.get(product, {}).get('recurring'):
        raise ApiError(GURU_CLOSED, GURU_CLOSED_MESSAGE, 503)
    return PayUGateway()


def by_name(name):
    """The gateway that made an existing purchase. A legacy gateway's purchase can be read in
    history and Admin, but nothing can be asked of that gateway any more."""
    if name == catalog.PROVIDER:
        return PayUGateway()
    if name in catalog.LEGACY_PROVIDERS:
        raise ApiError('legacy_gateway', 'This payment was made with an earlier payment gateway and cannot be checked or refunded here.', 409)
    raise ApiError('gateway_configuration', 'This payment gateway is not available.', 503)
