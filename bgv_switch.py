"""The ONE master switch for background verification (BGV).

    DHASHU_BGV_ENABLED   1 = on, anything else (or unset) = OFF. Default OFF for this release.
    Admin > Payments     the owner's live setting, which wins over the variable.

ON:  nothing changes. DHASHU_BGV_POLICY_ENABLED, DHASHU_BGV_APP_ENABLED and the verification rules
     decide exactly as before, and only a 'verified' member is cleared for matching and dating.
OFF: those flags are ignored. Sign-up never waits for Aadhaar, the face check, the background
     checks or the verification payment: a finished sign-up is admitted with bgv_status 'skipped'.
     'skipped' is never 'verified': no badge, no "Verified" label, separate in every admin count.

Switching back ON needs nothing else: 'skipped' members stop being cleared and are asked to verify.
"""
import os

import platform_settings

ENV = 'DHASHU_BGV_ENABLED'
VERIFIED = 'verified'
SKIPPED = 'skipped'
TRUTHY = ('1', 'true', 'yes', 'on')
# A check that came back 'unverifiable' is a result, not a missing step: switching BGV off never
# admits that member silently. They stay where they are until support or the owner decides.
SKIPPABLE = ('declared', 'pending', 'partially_verified')


def environment_default():
    return str(os.environ.get('DHASHU_BGV_ENABLED', '')).strip().lower() in TRUTHY


def enabled():
    stored = platform_settings.stored(platform_settings.BGV_KEY)
    return stored == 'on' if stored in ('on', 'off') else environment_default()


def cleared(status):
    """May a member with this bgv_status match, date and move through the journey?"""
    return status == VERIFIED or (status == SKIPPED and not enabled())


def require_on():
    """Refuse to START a check (and its provider cost) while the switch is off."""
    if not enabled():
        from api_contract import ApiError
        raise ApiError('verification_off', 'Verification is not needed right now. You can use DhaShu without it.', 409)
