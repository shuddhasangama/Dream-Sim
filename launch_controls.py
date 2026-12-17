"""The one place that decides whether background verification (BGV) and new payments are open.

DHASHU_BGV_APP_ENABLED
    1       on: the configured checks run and only a verified member may match.
    0       paused: nothing new is checked or charged. A finished sign-up is saved and stays pending,
            and matching stays locked until approval. Any other unknown value pauses too.
    skip    off: sign-up needs no checks. A finished sign-up goes straight in as 'skipped', which is
            never 'verified'. Moving to 1 or 0 locks 'skipped' members until they verify.
    unset   legacy: on for sign-up and identity; direct screening still needs an explicit 1.
Admin > Payments > Gateways & switches stores the owner's live choice, which wins over the variable.

DHASHU_PAYMENTS_ENABLED
    0 pauses every new checkout, for every gateway. Started payments and refunds still finish.
"""
import os

import platform_settings
from api_contract import ApiError

ON, PAUSED, SKIP = MODES = ('on', 'paused', 'skip')
VERIFIED = 'verified'
SKIPPED = 'skipped'
# A check that came back 'unverifiable' is a result, not a missing step: it never lets a member in silently.
SKIPPABLE = ('declared', 'pending', 'partially_verified')


def environment_mode():
    value = os.getenv('DHASHU_BGV_APP_ENABLED', '1')
    return ON if value == '1' else SKIP if value.strip().lower() == SKIP else PAUSED


def bgv_mode():
    stored = platform_settings.stored(platform_settings.BGV_KEY)
    return stored if stored in MODES else environment_mode()


def bgv_enabled():
    # A missing value preserves legacy signup and independent identity settings.
    # A pause covers the full workflow, including the worker and approval.
    return bgv_mode() == ON


def bgv_app_configured():
    # Direct screening requires an explicit opt-in: the variable, or the owner's choice in Admin.
    return bgv_enabled() and (os.getenv('DHASHU_BGV_APP_ENABLED') == '1'
                              or platform_settings.stored(platform_settings.BGV_KEY) == ON)


def bgv_paused():
    return bgv_mode() == PAUSED


def checks_skipped():
    return bgv_mode() == SKIP


def cleared(status):
    """May a member with this bgv_status match, date and move through the journey?"""
    return status == VERIFIED or (status == SKIPPED and checks_skipped())


def refuse_when_skipped():
    """Never start (or charge for) a check that nobody needs."""
    if checks_skipped():
        raise ApiError('verification_off', 'Verification is not needed right now. You can use DhaShu without it.', 409)


# Release policy, independent of legacy AI, admin access and billing settings.
# Changing this requires a reviewed release of both client and server.
GUIDED_GURU = True


def payments_enabled(product=None):
    return os.getenv('DHASHU_PAYMENTS_ENABLED', '1') == '1' and (
        product != 'verification' or bgv_enabled()
    )


def require_checkout(product):
    # Existing transactions must still support status checks and refunds.
    if (product == 'guru' and GUIDED_GURU) or not payments_enabled(product):
        raise ApiError('checkout_paused', 'New payments for this service are paused.', 503)
