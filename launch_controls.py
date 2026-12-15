"""Railway master switches. A missing switch preserves legacy provider configuration."""
import os

from api_contract import ApiError


def bgv_enabled():
    # A missing value preserves legacy signup and independent identity settings.
    # An explicit 0 pauses the full workflow, including the worker and approval.
    return os.getenv('DHASHU_BGV_APP_ENABLED', '1') == '1'


def bgv_app_configured():
    # Direct screening still requires explicit opt-in, just as before this release.
    return os.getenv('DHASHU_BGV_APP_ENABLED') == '1'


def payments_enabled(product=None):
    return os.getenv('DHASHU_PAYMENTS_ENABLED', '1') == '1' and (
        product != 'verification' or bgv_enabled()
    )


def require_checkout(product):
    if not payments_enabled(product):
        raise ApiError('checkout_paused', 'New payments for this service are paused.', 503)
