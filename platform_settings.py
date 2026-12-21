"""Owner settings that change the running services without a deploy: the BGV master switch, the
active payment gateway, the app screenshot / screen-recording block and the gateway credentials.

Values live in AppSetting (who / when / why in AppSettingHistory) and GatewayCredential (encrypted).
Most readers are deep inside pure functions that hold no database connection, so each process
keeps a small snapshot, refreshed at most every REFRESH_SECONDS by refresh(conn): the member API
does that at the start of a request, the worker once per step and the admin on each request. With
nothing stored, or before the migration ran, the environment variables decide.
"""
import logging
import threading
import time

import db
import guru_admin

log = logging.getLogger('dhashu.platform_settings')

BGV_KEY = 'bgv_mode'           # on / paused / skip, read by launch_controls only
PROVIDER_KEY = 'payment_provider'
SCREEN_KEY = 'screen_protection'   # on / off, read by screen_protection only (app screenshot block)
KEYS = (BGV_KEY, PROVIDER_KEY, SCREEN_KEY)
REFRESH_SECONDS = 5
_EMPTY = {'settings': {}, 'credentials': {}}
_state = {'at': None, 'value': _EMPTY}
_lock = threading.Lock()


def clear():
    """Forget the snapshot (after a change, and between tests)."""
    with _lock:
        _state.update(at=None, value=_EMPTY)


def stored(key):
    """The owner's stored value in this process's snapshot, else None (use the environment)."""
    return _state['value']['settings'].get(key)


def credentials():
    """{(gateway, environment, field): encrypted value} from the snapshot."""
    return _state['value']['credentials']


def _rows(conn, query, parameters=()):
    import auth_sessions
    try:
        if db._is_postgres_connection(conn):
            with conn.transaction():          # a savepoint: a missing table never aborts the caller
                return [dict(r) for r in auth_sessions.sql(conn, query, parameters).fetchall()]
        return [dict(r) for r in auth_sessions.sql(conn, query, parameters).fetchall()]
    except Exception as error:   # noqa: BLE001 - before the migration ran: nothing is stored
        if guru_admin._missing_table(error):
            return []
        raise


def load(conn):
    marks = ','.join('?' for _ in KEYS)
    settings = {r['key']: r['value'] for r in _rows(conn, f'SELECT key, value FROM "AppSetting" WHERE key IN ({marks})', KEYS)}
    saved = {(r['gateway'], r['environment'], r['field']): r['protected_value']
             for r in _rows(conn, 'SELECT gateway, environment, field, protected_value FROM "GatewayCredential"')}
    return {'settings': settings, 'credentials': saved}


def refresh(conn, force=False):
    """Re-read the stored values when the snapshot is old. A database problem keeps the last known
    values: a blip must never flip the gateway or the BGV switch back to its default."""
    at = _state['at']
    if not force and at is not None and time.monotonic() - at < REFRESH_SECONDS:
        return
    try:
        value = load(conn)
    except Exception as error:   # noqa: BLE001
        log.warning('platform settings not refreshed code=%s', type(error).__name__)
        if force:
            raise
        return
    with _lock:
        _state.update(at=time.monotonic(), value=value)


def write(conn, key, value, actor, reason, at=None):
    """Store one owner setting with its history row. The caller owns the transaction, the role
    check and the audit line, and calls clear() after the commit."""
    if key not in KEYS:
        raise ValueError('unknown platform setting')
    return guru_admin._write_setting(conn, key, value, actor, reason, int(at or time.time()))


def history(conn, key, limit=10):
    return _rows(conn, 'SELECT value, previous, reason, changed_at, changed_by FROM "AppSettingHistory" WHERE key = ? '
                       'ORDER BY changed_at DESC LIMIT ' + str(int(limit)), (key,))
