"""Signzy environment selection is independent of the Railway simulation clock."""
import os

from .client import Config


def environment():
    return os.getenv('SIGNZY_ENV', 'preproduction')


def production():
    return environment() == 'production'


def active():
    """Production verification requires explicit activation and a production credential."""
    if not production():
        return environment() == 'preproduction'
    try:
        Config.from_env().validate()
    except ValueError:
        return False
    return True


def effective_status(status, stats):
    """Never advertise an earlier test approval as a production approval, or vice versa."""
    source = stats.get('identity_environment')
    if status == 'verified' and (source or production()) and source != environment():
        return 'declared'
    return status


def full_flow_ready():
    """Use the existing opt-ins. Never fall back to a test key or simulated face approval."""
    return production() and active() and all(os.getenv(name) == '1' for name in (
        'DHASHU_DIGILOCKER_ENABLED', 'DHASHU_BGV_POLICY_ENABLED', 'DHASHU_BGV_APP_ENABLED',
        'DHASHU_FACE_MATCH_ENABLED', 'DHASHU_LIVENESS_SECURE_ENABLED',
        'DHASHU_IDENTITY_CAPTURE_ENABLED', 'DHASHU_AGREEMENT_SIGNZY_LIVE'))
