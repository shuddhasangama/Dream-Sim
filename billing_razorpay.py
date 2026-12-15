"""Small provider adapter. No secrets or provider payloads in error responses."""
import resilience
import base64
import hashlib
import hmac
import json
import os
import urllib.request
from urllib.error import HTTPError, URLError
from api_contract import ApiError
import billing_catalog
import gateway_settings


class Razorpay:
    def __init__(self):
        self.key = gateway_settings.value('razorpay', 'key_id')      # saved in Admin, else the environment
        self.secret = gateway_settings.value('razorpay', 'key_secret')
        prefix = billing_catalog.key_prefix()
        if not self.key.startswith(prefix) or not self.secret:
            raise ApiError('gateway_configuration', 'Matching Razorpay credentials are required.', 503)
        if billing_catalog.mode() == 'live_pilot' and os.getenv('DHASHU_BILLING_LIVE_ACK') != 'charge-real-money':
            raise ApiError('live_disabled', 'Live pilot is not activated.', 503)

    def call(self, method, path, body=None):
        request = urllib.request.Request('https://api.razorpay.com/v1/' + path,
            data=None if body is None else json.dumps(body).encode(), method=method,
            headers={'Authorization': 'Basic '+base64.b64encode((self.key+':'+self.secret).encode()).decode(),
                     'Content-Type': 'application/json', 'User-Agent': 'DhaShuBilling/1.0'})
        try:
            with resilience.call('razorpay', urllib.request.urlopen, request, timeout=20) as response:
                return json.load(response)
        except (HTTPError, URLError, TimeoutError, ValueError, resilience.CircuitOpen) as failure:
            # A failed response to a write is ambiguous: do not automatically repeat it.
            error = ApiError('provider_unavailable', 'Payment provider response unavailable. Check status before retrying.', 503)
            error.http_status = getattr(failure, 'code', None)     # for read-only callers (never shown to members)
            raise error from None

    def create_order(self, purchase):
        return self.call('POST', 'orders', {'amount': purchase['amount'], 'currency': purchase['currency'],
            'receipt': purchase['id'], 'notes': {'purchase_id': purchase['id']}})

    def create_subscription(self, purchase):
        # full-journey (owner, 1 Dec): Razorpay Subscriptions is OFF on the account today (the plans
        # API answers 401). That, a missing plan or no plan setting means Guru cannot be sold yet: a
        # clear "opening soon" for the member, never a provider error. The plan read is safe to make.
        try:
            plan_id = plan_setting()
        except ApiError:
            raise ApiError(GURU_CLOSED, GURU_CLOSED_MESSAGE, 503) from None
        plan = self.read_plan(plan_id)
        item = plan.get('item', {})
        if (plan.get('period'), plan.get('interval'), item.get('amount'), item.get('currency')) != ('monthly', 1, purchase['amount'], purchase['currency']):
            raise ApiError('plan_mismatch', 'Guru provider plan must match the quoted monthly price.', 409)
        return self.call('POST', 'subscriptions', {'plan_id': plan_id, 'total_count': billing_catalog.GURU_CYCLES,
            'quantity': 1, 'customer_notify': 1, 'notes': {'purchase_id': purchase['id']}})


def ping(environment):
    """Admin's connection test: one read with the live or the test keys. Nothing is created or charged."""
    client = Razorpay.__new__(Razorpay)
    client.key = gateway_settings.value('razorpay', 'key_id', environment)
    client.secret = gateway_settings.value('razorpay', 'key_secret', environment)
    return isinstance(client.call('GET', 'orders?count=1').get('items'), list)


GURU_CLOSED = 'guru_subscriptions_closed'
GURU_CLOSED_MESSAGE = 'Guru subscriptions are opening soon. We will let you know as soon as you can subscribe.'


def _read_plan(self, plan_id):
    try:
        return self.call('GET', 'plans/' + plan_id)
    except ApiError as error:
        if getattr(error, 'http_status', None) in (400, 401, 404):   # Subscriptions off / plan missing
            raise ApiError(GURU_CLOSED, GURU_CLOSED_MESSAGE, 503) from None
        raise


Razorpay.read_plan = _read_plan


def plan_setting():
    """RAZORPAY_GURU_PLAN_ID: the Razorpay plan for Guru (monthly, interval 1, the catalogue
    amount in INR). RAZORPAY_GURU_TEST_PLAN_ID is read as the older name for the same thing."""
    plan_id = gateway_settings.value('razorpay', 'guru_plan_id')
    if not plan_id.startswith('plan_') or not plan_id.replace('_', '').isalnum():
        raise ApiError('plan_required', 'Configure the monthly Guru plan.', 503)
    return plan_id


def _hmac(secret, message):
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


def checkout_signature_valid(provider_id, payment_id, signature, subscription=False):
    """Razorpay Standard Checkout signature, checked with the KEY secret in constant time.
    Orders sign "order_id|payment_id"; subscriptions sign "payment_id|subscription_id"."""
    secret = gateway_settings.value('razorpay', 'key_secret')
    if not secret or not isinstance(signature, str) or not signature:
        return False
    message = (payment_id + '|' + provider_id) if subscription else (provider_id + '|' + payment_id)
    return hmac.compare_digest(_hmac(secret, message), signature)


def verify_webhook(raw, signature):
    secret = gateway_settings.value('razorpay', 'webhook_secret')
    if not secret or not signature or not hmac.compare_digest(
            hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), signature):
        raise ApiError('invalid_signature', 'Invalid payment notification.', 401)
