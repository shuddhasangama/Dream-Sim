"""provider-levels (owner, 2 Dec 12:16): when did the web service last send an OTP SMS successfully,
and did a send fail after that? The admin's Provider status reads this to tell "MSG91 only answers
the main server (IP whitelist), sending works" apart from "sending is broken".

Non-personal by design: one row per provider and outcome in "AuthThrottle" (no new table, no
migration), keyed 'provider-signal:<provider>:sent' / ':failed'. attempts = how many times (since
the row was created), expires_at = the time of the latest event + KEEP. No phone number, code, request
id or provider text is stored. AuthThrottle's own purge removes a row KEEP + 1 day after its last event.
"""
import time

import auth_sessions

KEEP = 86400
PROVIDERS = ('msg91', 'twilio')
DAY = 86400


def _key(provider, outcome):
    return f'provider-signal:{provider}:{outcome}'


def record(conn, provider, ok, now=None):
    """Called by the web service after each real OTP send. Never raises."""
    if provider not in PROVIDERS:
        return False
    now = int(now or time.time())
    try:
        with auth_sessions.transaction(conn):
            auth_sessions.sql(conn, '''INSERT INTO "AuthThrottle" (id, attempts, expires_at) VALUES (?, 1, ?)
                ON CONFLICT (id) DO UPDATE SET attempts = "AuthThrottle".attempts + 1, expires_at = excluded.expires_at''',
                              (_key(provider, 'sent' if ok else 'failed'), now + KEEP))
        return True
    except Exception:   # noqa: BLE001 - a signal must never stop an OTP from being sent
        return False


def last(conn, provider, now=None):
    """{'last_success': epoch|None, 'last_failure': epoch|None, 'failing': bool, 'recent_success': bool}"""
    now = int(now or time.time())
    out = {'last_success': None, 'last_failure': None}
    try:
        for outcome, field in (('sent', 'last_success'), ('failed', 'last_failure')):
            row = auth_sessions.sql(conn, 'SELECT expires_at FROM "AuthThrottle" WHERE id = ?', (_key(provider, outcome),)).fetchone()
            if row:
                out[field] = int(row['expires_at']) - KEEP
    except Exception:   # noqa: BLE001 - unreadable: unknown, never a guess
        pass
    success, failure = out['last_success'], out['last_failure']
    out['recent_success'] = bool(success and now - success <= DAY)
    out['failing'] = bool(failure and now - failure <= DAY and (not success or failure > success))
    return out
