"""One interface for every payment gateway (Razorpay and PayU).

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
import re
from abc import ABC, abstractmethod

import billing_catalog as catalog
import billing_payu
import billing_razorpay
from api_contract import ApiError

PROVIDER_IDS = {'order': re.compile(r'order_[A-Za-z0-9]{6,40}'), 'subscription': re.compile(r'sub_[A-Za-z0-9]{6,40}'),
                'payment': re.compile(r'pay_[A-Za-z0-9]{6,40}')}
SIGNATURE = re.compile(r'[a-f0-9]{64}')
ONE_TIME = ('razorpay', 'payu')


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


class RazorpayGateway(PaymentGateway):
    name = 'razorpay'

    def __init__(self, client=None):
        self.client = client or billing_razorpay.Razorpay()

    def create_order(self, purchase):
        kind = 'subscription' if purchase['product'] == 'guru' else 'order'
        result = self.client.create_subscription(purchase) if kind == 'subscription' else self.client.create_order(purchase)
        provider_id = result.get('id') if isinstance(result, dict) else None
        if not isinstance(provider_id, str) or not PROVIDER_IDS[kind].fullmatch(provider_id):
            raise unavailable()
        if kind == 'order' and (result.get('amount'), result.get('currency')) != (purchase['amount'], purchase['currency']):
            raise unavailable()
        return provider_id

    def build_checkout(self, purchase, label):
        options = {'key': self.client.key, 'name': 'DhaShu', 'description': label, 'currency': purchase['currency'],
                   'theme': {'color': '#9E4F35'}, 'notes': {'purchase_id': purchase['id']}}
        if purchase['product'] == 'guru':
            options['subscription_id'] = purchase['provider_id']
        else:
            options.update(order_id=purchase['provider_id'], amount=purchase['amount'])
        return options

    @staticmethod
    def _field(fields, name, kind):
        value = fields.get(name) if isinstance(fields, dict) else None
        if not isinstance(value, str) or not PROVIDER_IDS[kind].fullmatch(value):
            raise ApiError('validation_error', 'Payment details are incomplete.')
        return value

    def verify(self, purchase, fields, settled=False):
        guru = purchase['product'] == 'guru'
        payment_id = self._field(fields, 'razorpay_payment_id', 'payment')
        provider_id = self._field(fields, 'razorpay_subscription_id' if guru else 'razorpay_order_id', 'subscription' if guru else 'order')
        signature = fields.get('razorpay_signature')
        if provider_id != purchase['provider_id']:
            raise mismatch()
        if not isinstance(signature, str) or not SIGNATURE.fullmatch(signature) or \
                not billing_razorpay.checkout_signature_valid(provider_id, payment_id, signature, subscription=guru):
            raise unsigned()
        if settled:
            return None
        payment = self.client.call('GET', 'payments/' + payment_id)
        if not isinstance(payment, dict) or payment.get('id') != payment_id:
            raise mismatch()
        if guru:
            invoice = self.client.call('GET', 'invoices/' + str(payment.get('invoice_id') or 'missing'))
            if invoice.get('subscription_id') != provider_id or invoice.get('payment_id') != payment_id:
                raise mismatch()
            end = self.client.call('GET', 'subscriptions/' + provider_id).get('current_end')
            payment = {**payment, 'paid_until': end if isinstance(end, int) else invoice.get('billing_end')}
        elif payment.get('order_id') != provider_id:
            raise mismatch()
        if (payment.get('amount'), payment.get('currency')) != (purchase['amount'], purchase['currency']):
            raise mismatch('payment_amount_mismatch')
        return payment

    def status(self, purchase):
        result = self.client.call('GET', 'orders/' + purchase['provider_id'] + '/payments')
        return [p for p in result.get('items', []) if p.get('order_id') == purchase['provider_id']]

    def refund(self, purchase, refund):
        # A full refund can only happen once, so its amount names it; a partial one also carries its token.
        token = {} if refund['amount'] == purchase['amount'] else {'refund_token': refund['token']}
        result = self.client.call('POST', 'payments/' + purchase['payment_id'] + '/refund',
                                  {'amount': refund['amount'], 'notes': {'purchase_id': purchase['id'], **token}})
        if not isinstance(result, dict) or result.get('payment_id') != purchase['payment_id'] or result.get('amount') != refund['amount']:
            raise ApiError('refund_mismatch', 'Refund does not match this purchase.', 409)
        return result

    def refund_status(self, purchase, refund):
        if refund['provider_refund_id']:
            return self.client.call('GET', 'refunds/' + refund['provider_refund_id'])
        listed = self.client.call('GET', 'payments/' + purchase['payment_id'] + '/refunds')
        full = refund['amount'] == purchase['amount']
        return next((r for r in listed.get('items', []) if (full and r.get('amount') == refund['amount']) or
                     (isinstance(r.get('notes'), dict) and r['notes'].get('refund_token') == refund['token'])), None)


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


def active(product):
    """The gateway a NEW order for this product uses. Guru is a subscription: always Razorpay."""
    if catalog.PRODUCTS.get(product, {}).get('recurring'):
        return RazorpayGateway()
    import gateway_settings
    return by_name(gateway_settings.provider())


def by_name(name):
    """The gateway that made an existing purchase, whichever one is active now."""
    if name == 'payu':
        return PayUGateway()
    if name.startswith('razorpay'):
        return RazorpayGateway()
    raise ApiError('gateway_configuration', 'This payment gateway is not available.', 503)
