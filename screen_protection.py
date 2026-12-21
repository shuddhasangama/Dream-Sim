"""App screenshot / screen-recording block: one owner switch in Admin > Settings.

ON (the default, and whatever happens when nothing is stored or the value is unreadable): the app
blocks screenshots and screen recording while a member is signed in (Android FLAG_SECURE, the iOS
privacy cover). OFF: the app allows them on every screen. The value is stored in AppSetting
(platform_settings.SCREEN_KEY) with who / when / why in AppSettingHistory, so no variable or migration is
needed. The member app reads it from journey/status (`screen_protection`) at launch and on every resume;
an app that cannot read it keeps the block on.
"""
import logging

import auth_sessions
import platform_settings
from api_contract import ApiError

log = logging.getLogger('dhashu.screen_protection')

ON, OFF = 'on', 'off'


def enabled():
    """True (block) unless the owner has explicitly switched it off."""
    return platform_settings.stored(platform_settings.SCREEN_KEY) != OFF


def view(conn):
    platform_settings.refresh(conn, force=True)
    emails = {r['id']: r['email'] for r in auth_sessions.sql(conn, 'SELECT id, email FROM "AdminIdentity"').fetchall()}
    history = [{'value': h['value'], 'previous': h['previous'], 'reason': h['reason'], 'changed_at': h['changed_at'],
                'by': emails.get(h['changed_by'], 'an administrator') if h['changed_by'] else None}
               for h in platform_settings.history(conn, platform_settings.SCREEN_KEY)]
    return {'screen_protection': enabled(),
            'source': 'admin' if platform_settings.stored(platform_settings.SCREEN_KEY) else 'default',
            'history': history}


def set_enabled(conn, on, reason, actor):
    if type(on) is not bool:
        raise ApiError('validation_error', 'Choose on or off.')
    platform_settings.refresh(conn, force=True)
    value = ON if on else OFF
    if platform_settings.stored(platform_settings.SCREEN_KEY) == value:
        raise ApiError('no_change', 'Screenshot blocking is already ' + value + '.', 409)
    with auth_sessions.transaction(conn):
        platform_settings.write(conn, platform_settings.SCREEN_KEY, value, actor, reason)
    platform_settings.clear()
    platform_settings.refresh(conn, force=True)
    log.info('screen protection changed to %s', value)
    return {'screen_protection': enabled()}
