"""quick-fixes bug 3 (owner, 2 Dec): one rule for every reason an administrator gives.

The reason is optional: an empty or missing reason stores a sensible default for the action, so the owner
can simply confirm. There is no minimum length; at most 1,000 characters. Anything else (a non-text value,
or more than 1,000 characters) is refused with a plain message. The audit trail still records who, what,
when and this reason.
"""
from api_contract import ApiError

MAX = 1000
DEFAULTS = {
    'recheck': 'Re-check: collect the existing result',
    'satisfied': 'Satisfied after review',
    'not_satisfied': 'Not satisfied after review',
    'waived': 'Waived by the owner',
    'needs_review': 'Marked for another review',
    'reset': 'Reset after checking with the provider',
    'refund': 'Refund requested',
    'lock': 'Locked by the owner',
    'unlock': 'Unlocked by the owner',
    'session_revoke': 'Session revoked by the owner',
    'sessions_revoke': 'All sessions revoked by the owner',
    'guru_grant': 'Free Guru access given by the owner',
    'guru_revoke': 'Free Guru access removed by the owner',
    'guru_mode': 'Guru access changed by the owner',
    'readiness': 'City readiness changed by the owner',
    'approve': 'Approved by the owner after review',
    'rules': 'Verification rules changed by the owner',
    'provider': 'Payment gateway changed by the owner',
    'bgv_switch': 'Verification switch changed by the owner',
    'screen_protection': 'Screenshot blocking changed by the owner',
    'avatar_release': 'Avatar wait released after a support request',
    'payment_clear': 'Stuck payment cleared after a support request',
}
TOO_LONG = 'Keep the reason to 1,000 characters or fewer.'
NOT_TEXT = 'The reason must be text.'


def clean(reason, action):
    """The reason to store: the trimmed text, or the action's default when it is empty or missing."""
    if reason is None:
        return DEFAULTS[action]
    if not isinstance(reason, str):
        raise ApiError('validation_error', NOT_TEXT)
    text = reason.strip()
    if len(text) > MAX:
        raise ApiError('validation_error', TOO_LONG)
    return text or DEFAULTS[action]
