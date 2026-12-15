"""Railway master switches. A missing switch preserves legacy provider configuration."""
import os

from api_contract import ApiError


def bgv_enabled():
    return os.getenv('DHASHU_BGV_ENABLED', '1') == '1'


def payments_enabled(product=None):
    return os.getenv('DHASHU_PAYMENTS_ENABLED', '1') == '1' and (
        product != 'verification' or bgv_enabled()
    )


def require_checkout(product):
    if not payments_enabled(product):
        raise ApiError('checkout_paused', 'New payments for this service are paused.', 503)
