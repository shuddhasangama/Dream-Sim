"""Opaque, revocable credentials shared by web and mobile authentication.

Uses real UTC epoch time, never the simulation clock. Authentication writes
use one transaction rather than db.insert_row's per-row commits.
"""
from contextlib import contextmanager
import os
import hashlib
import secrets
import time
import uuid

import db

ACCESS_SECONDS = 15 * 60
WEB_SECONDS = 12 * 60 * 60
REFRESH_SECONDS = 7 * 24 * 60 * 60


def refresh_grace_seconds():
    """feat-session: how long a just-rotated refresh token may be presented again because
    the client never received the rotation (network drop after the server answered).
    DHASHU_REFRESH_GRACE_SECONDS, 0-300. Default 0 = strict reuse detection (any replay,
    even an immediate or concurrent one, revokes the family); opt in only after weighing that
    a stolen token replayed within the window, before its successor is used, is not caught."""
    try:
        return max(0, min(300, int(os.environ.get('DHASHU_REFRESH_GRACE_SECONDS', '0'))))
    except ValueError:
        return 0
SESSION_SECONDS = 30 * 24 * 60 * 60


def now():
    return int(time.time())


def digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def valid_token(token):
    return isinstance(token, str) and 32 <= len(token) <= 128 and token.isascii()


_WRITE_TARGET = __import__('re').compile(r'^\s*(?:UPDATE|INSERT\s+INTO|DELETE\s+FROM)\s+"?(\w+)"?', __import__('re').IGNORECASE)


def sql(conn, statement, values=()):
    # signup-pay: a raw write to a table REACH counts from (Stats, preferences, verification
    # status...) clears the REACH cache too, exactly like db.insert_row does, so REACH never
    # shows counts or zero reasons from old data.
    target = _WRITE_TARGET.match(statement)
    if target:
        db.note_write(target.group(1))   # one write hook: REACH cache + this request's page values
    return conn.execute(statement.replace('?', db._placeholder(conn)), values)


@contextmanager
def transaction(conn):
    if db._is_postgres_connection(conn):
        # Existing DB helpers may have opened a read transaction. All callers
        # enter here with no pending writes; own the following commit boundary.
        conn.commit()
        with conn.transaction(), db.defer_commits(conn):
            yield
    else:
        conn.execute('BEGIN IMMEDIATE')
        try:
            with db.defer_commits(conn):
                yield
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


MAX_APP_SESSIONS = 5   # full-journey: live app sessions per member (oldest retired first)


def issue(conn, user_id, kind='mobile'):
    if kind not in ('mobile', 'web'):
        raise ValueError('Invalid session kind')
    with transaction(conn):
        return issue_in_transaction(conn, user_id, kind)


def request_device_hash():
    """security 3.3: the hash of this request's X-DhaShu-Device (a random install id), or None."""
    try:
        from flask import has_request_context, request
        if not has_request_context():
            return None
        import re as _re
        value = request.headers.get('X-DhaShu-Device', '')
        return digest('device:' + value) if _re.fullmatch(r'[A-Za-z0-9-]{16,64}', value) else None
    except Exception:   # noqa: BLE001
        return None


def issue_in_transaction(conn, user_id, kind='mobile', tester=False, harness=False):
    if tester and harness:
        raise ValueError('A session is either a tester or a local harness session')
    locked = sql(conn, 'SELECT locked_at FROM "Account" WHERE user_id = ?', (user_id,)).fetchone()
    if locked and locked['locked_at'] is not None:
        import member_lock   # feat-lock: no route can start a session for a locked member
        raise member_lock.AccountLocked(user_id)
    timestamp = now()
    prefix = 'tester_' if tester else 'harness_' if harness else ''
    sid, access = prefix + uuid.uuid4().hex, secrets.token_urlsafe(32)
    access_seconds = ACCESS_SECONDS if kind == 'mobile' else WEB_SECONDS
    expires = timestamp + (SESSION_SECONDS if kind == 'mobile' else WEB_SECONDS)
    device = request_device_hash()
    if device and not harness and not tester:
        # security 3.3: a sign-in from a phone this member has never used before is noted for
        # them (Settings › Security) and raises a security_event alert. Codes only.
        known = sql(conn, 'SELECT device_hash FROM "AuthSession" WHERE user_id = ? AND device_hash IS NOT NULL', (user_id,)).fetchall()
        if known and device not in {r['device_hash'] for r in known}:
            record_security_event(conn, user_id, 'new_device_sign_in')
    if kind == 'mobile' and not harness and not tester:
        # full-journey (admin fix 5): the same install signing in again replaces its older sessions,
        # and a member keeps at most MAX_APP_SESSIONS live app sessions (reinstalls get a new install
        # id, so their old sessions are retired oldest-first). Revoked, never deleted (audit trail).
        if device:
            sql(conn, '''UPDATE "AuthSession" SET revoked_at = ? WHERE user_id = ? AND kind = 'mobile'
                         AND device_hash = ? AND revoked_at IS NULL''', (timestamp, user_id, device))
        live = sql(conn, '''SELECT id FROM "AuthSession" WHERE user_id = ? AND kind = 'mobile' AND revoked_at IS NULL
                            AND expires_at > ? AND id NOT LIKE ? AND id NOT LIKE ? ORDER BY created_at DESC''',
                   (user_id, timestamp, 'tester_%', 'harness_%')).fetchall()   # patterns as values: '%' is a placeholder marker on PostgreSQL
        for old in live[MAX_APP_SESSIONS - 1:]:
            sql(conn, 'UPDATE "AuthSession" SET revoked_at = ? WHERE id = ?', (timestamp, old['id']))
    sql(conn, '''INSERT INTO "AuthSession"
        (id, user_id, access_hash, kind, created_at, access_expires_at, expires_at, device_hash)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (sid, user_id, digest(access), kind, timestamp, timestamp + access_seconds, expires, device))
    result = {'access_token': access, 'token_type': 'Bearer', 'expires_in': access_seconds,
              'session_id': sid, 'user_id': user_id}
    if kind == 'mobile':
        refresh = secrets.token_urlsafe(32)
        sql(conn, 'INSERT INTO "AuthRefresh" (id, session_id, expires_at) VALUES (?, ?, ?)',
            (digest(refresh), sid, timestamp + REFRESH_SECONDS))
        result['refresh_token'] = refresh
        result['refresh_expires_in'] = REFRESH_SECONDS
    return result


def tester_allowed(user_id):
    """Explicit operator allowlist; never inferred from phone or store access."""
    return (os.environ.get('DHASHU_TESTER_NO_OTP', '').lower() == 'true'
            and user_id in {v.strip() for v in os.environ.get('DHASHU_TESTER_USER_IDS', '').split(',') if v.strip()})


def session_allowed(row, harness=False):
    """Local harness sessions (local_harness.py) are valid only on the harness
    path and only while the harness is active; they are never accepted by the
    real sign-in path. Every other session is never accepted by the harness path."""
    if row['id'].startswith('harness_'):
        import local_harness
        return harness and local_harness.active()
    if harness:
        return False
    return not row['id'].startswith('tester_') or tester_allowed(row['user_id'])


def authenticate(conn, token, kind='mobile'):
    if not valid_token(token):
        return None
    row = sql(conn, '''SELECT s.* FROM "AuthSession" s JOIN "User" u ON u.id = s.user_id
        JOIN "Account" a ON a.user_id = s.user_id AND a.auth_enabled = 1 AND a.locked_at IS NULL
        WHERE s.access_hash = ? AND s.kind = ? AND s.revoked_at IS NULL
        AND s.access_expires_at > ? AND s.expires_at > ?''',
        (digest(token), kind, now(), now())).fetchone()
    return dict(row) if row and session_allowed(row) else None


def refresh(conn, token, harness=False):
    """harness=True: local_harness.py only. Seeded local users have no Account
    row, so the Account check is replaced by session_allowed(harness=True)."""
    if not valid_token(token):
        return None
    token_hash = digest(token)
    with transaction(conn):
        # Lock the stable session before reading consumed state. Concurrent
        # refresh/revoke operations therefore serialize on both databases.
        old = sql(conn, 'SELECT session_id FROM "AuthRefresh" WHERE id = ?', (token_hash,)).fetchone()
        if not old:
            return None
        suffix = ' FOR UPDATE' if db._is_postgres_connection(conn) else ''
        session = sql(conn, 'SELECT * FROM "AuthSession" WHERE id = ?' + suffix,
                      (old['session_id'],)).fetchone()
        old = sql(conn, 'SELECT * FROM "AuthRefresh" WHERE id = ?', (token_hash,)).fetchone()
        timestamp = now()
        if not session or not session_allowed(session, harness) or session['revoked_at'] is not None or session['expires_at'] <= timestamp:
            return None
        # security 3.3: a session started on one phone refreshes only from that phone.
        bound = dict(session).get('device_hash')
        if bound:
            if request_device_hash() != bound:
                record_security_event(conn, session['user_id'], 'refresh_wrong_device')
                return None
        account = (sql(conn, 'SELECT id FROM "User" WHERE id = ?', (session['user_id'],)).fetchone() if harness else
                   sql(conn, 'SELECT id FROM "Account" WHERE user_id = ? AND auth_enabled = 1 AND locked_at IS NULL', (session['user_id'],)).fetchone())
        if not account:
            return None
        graced = False
        if old['consumed_at'] is not None:
            # feat-session: a lost rotation response. The client presents the token it
            # still holds again, shortly after the server consumed it, and the token it
            # was rotated into has never been used. Rotate once more from that successor
            # (which is retired), so a dropped network never signs the member out.
            successors = sql(conn, 'SELECT id FROM "AuthRefresh" WHERE session_id = ? AND consumed_at IS NULL',
                             (session['id'],)).fetchall()
            # Only the most recently rotated token qualifies: if anything in this session was
            # consumed after it, its successor has been used, so this is a copy.
            used_later = sql(conn, 'SELECT 1 FROM "AuthRefresh" WHERE session_id = ? AND id <> ? AND consumed_at >= ?',
                             (session['id'], token_hash, old['consumed_at'])).fetchone()
            graced = (refresh_grace_seconds() > 0 and 0 <= timestamp - old['consumed_at'] <= refresh_grace_seconds() and len(successors) == 1
                      and not used_later and session['kind'] == 'mobile' and not harness)   # dev harness: strict
            if graced:
                token_hash = successors[0]['id']
            else:
                # sec-session: a refresh token used twice means it was copied. Revoke EVERY
                # session of this member (the thief may already hold a newer token) and
                # record a security event; the member signs in again.
                sql(conn, 'UPDATE "AuthSession" SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL',
                    (timestamp, session['user_id']))
                record_security_event(conn, session['user_id'], 'refresh_token_reuse', 'all sessions revoked')
                return None
            old = sql(conn, 'SELECT * FROM "AuthRefresh" WHERE id = ?', (token_hash,)).fetchone()
        if old['expires_at'] <= timestamp or session['kind'] != 'mobile':
            return None
        access, next_refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        access_expiry = min(timestamp + ACCESS_SECONDS, session['expires_at'])
        refresh_expiry = min(timestamp + REFRESH_SECONDS, session['expires_at'])
        # A successor retired by a lost-response retry is back-dated past the grace window:
        # the member never received it, so presenting it later can only be a copy.
        retired_at = timestamp - refresh_grace_seconds() - 1 if graced else timestamp
        sql(conn, 'UPDATE "AuthRefresh" SET consumed_at = ? WHERE id = ?', (retired_at, token_hash))
        sql(conn, 'UPDATE "AuthSession" SET access_hash = ?, access_expires_at = ? WHERE id = ?',
            (digest(access), access_expiry, session['id']))
        sql(conn, 'INSERT INTO "AuthRefresh" (id, session_id, expires_at) VALUES (?, ?, ?)',
            (digest(next_refresh), session['id'], refresh_expiry))
        return {'access_token': access, 'refresh_token': next_refresh,
                'token_type': 'Bearer', 'expires_in': access_expiry - timestamp,
                'refresh_expires_in': refresh_expiry - timestamp,
                'session_id': session['id'], 'user_id': session['user_id']}


def record_security_event(conn, user_id, kind, detail=None):
    """Persist a security event (inside the caller's transaction) and raise an alert."""
    sql(conn, 'INSERT INTO "SecurityEvent" (id, user_id, kind, detail, created_at) VALUES (?, ?, ?, ?, ?)',
        (uuid.uuid4().hex, user_id, kind, detail, now()))
    try:
        import alerts
        alerts.emit('security_event', kind=kind)
    except Exception:   # noqa: BLE001
        pass


def revoke(conn, session_id, user_id, all_sessions=False):
    with transaction(conn):
        if all_sessions:
            sql(conn, 'UPDATE "AuthSession" SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL',
                (now(), user_id))
        else:
            sql(conn, 'UPDATE "AuthSession" SET revoked_at = ? WHERE id = ? AND user_id = ?',
                (now(), session_id, user_id))


def throttle(conn, keys, limit=5, seconds=60):
    """Atomic per-key fixed-window limits shared across all workers.

    Callers pass hashes, not raw emails, phone numbers or IP addresses.
    Attempts count even when the account is unknown or delivery fails.
    """
    timestamp = now()
    allowed = True
    with transaction(conn):
        sql(conn, 'DELETE FROM "AuthThrottle" WHERE expires_at < ?', (timestamp - 86400,))
        for key in keys:
            row = sql(conn, '''INSERT INTO "AuthThrottle" (id, attempts, expires_at) VALUES (?, 1, ?)
                ON CONFLICT (id) DO UPDATE SET
                attempts = CASE WHEN "AuthThrottle".expires_at <= ? THEN 1 ELSE "AuthThrottle".attempts + 1 END,
                expires_at = CASE WHEN "AuthThrottle".expires_at <= ? THEN excluded.expires_at ELSE "AuthThrottle".expires_at END
                RETURNING attempts''', (key, timestamp + seconds, timestamp, timestamp)).fetchone()
            allowed = allowed and row['attempts'] <= limit
    return allowed

