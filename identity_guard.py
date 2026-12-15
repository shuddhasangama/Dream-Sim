"""One person, one account: the same Aadhaar identity cannot verify two different phone numbers.

After DigiLocker returns an identity (BGV on), two keyed hashes of it are claimed for the member:
    person   name + date of birth + address, as Aadhaar spells them
    uid      the (masked) Aadhaar reference in the answer + name + date of birth, when there is one
The primary key makes the claim atomic, so two sign-ups finishing together cannot both win. Only HMACs
are stored: no name, birth date, address or Aadhaar digit can be read back. Deleting the account deletes
the claim, so the person can join again later. With BGV off nothing is collected and nothing is checked
(the phone / email duplicate rule still applies, auth.py).
"""
import hashlib
import hmac
import logging
import re
import time
import unicodedata

import auth_sessions
import db

log = logging.getLogger('dhashu.identity_guard')
MESSAGE = ('This Aadhaar is already used by another DhaShu account. Sign in with the phone number you joined with, '
           'or contact support if you no longer have that number.')
BATCH = 25


def _text(value):
    return ' '.join(re.sub(r'[\W_]+', ' ', unicodedata.normalize('NFKC', str(value or '')).casefold()).split())


def fingerprints(identity, environment, uid_reference=None):
    """[(kind, hash)] for one identity. Sandbox and production never mix."""
    from account_deletion import _index_key
    secret = _index_key()[1].encode('utf-8')
    name, born = _text(identity.get('name')), str(identity.get('dob') or '')
    address = _text(identity.get('document_address'))
    if not name or not born:
        return []

    def sealed(kind, *parts):
        return kind, hmac.new(secret, '|'.join(('identity', environment, kind, *parts)).encode('utf-8'), hashlib.sha256).hexdigest()
    out = [sealed('person', name, born, address)] if address else []
    reference = re.sub(r'[^0-9a-z]', '', str(uid_reference or '').lower())
    if len(reference) >= 4 and reference.strip('x*'):
        out.append(sealed('uid', reference, name, born))
    return out


def claim(conn, uid, prints):
    """Inside the caller's transaction. False when another account already holds this identity."""
    for _kind, value in prints:
        holder = db.fetch_one(conn, 'IdentityFingerprint', id=value)
        if holder and holder['user_id'] != uid:
            return False
    for kind, value in prints:
        auth_sessions.sql(conn, 'INSERT INTO "IdentityFingerprint" (id,user_id,kind,created_at) VALUES (?,?,?,?) ON CONFLICT (id) DO NOTHING',
                          (value, uid, kind, int(time.time())))
        if db.fetch_one(conn, 'IdentityFingerprint', id=value)['user_id'] != uid:      # another sign-up won the race
            auth_sessions.sql(conn, 'DELETE FROM "IdentityFingerprint" WHERE user_id=? AND id IN (' + ','.join('?' for _ in prints) + ')',
                              (uid, *(v for _, v in prints)))
            return False
    return True


def backfill(conn, limit=BATCH):
    """Worker: members verified before this rule existed get their claim too (oldest first). An older
    duplicate pair is only noted for the owner's logs: nobody who is already in is locked out."""
    import os
    from bgv_app import Protection
    if len(os.environ.get('DHASHU_BLIND_INDEX_KEY', '')) < 32:
        return 0          # the worker must hash with the app server's own key, or not at all
    rows = auth_sessions.sql(conn, '''SELECT d.id, d.user_id, d.environment, d.protected_result FROM "DigiLockerSession" d
        WHERE d.state='complete' AND d.protected_result IS NOT NULL AND NOT EXISTS (SELECT 1 FROM "IdentityFingerprint" f WHERE f.user_id=d.user_id)
        ORDER BY d.created_at LIMIT ?''', (limit,)).fetchall()
    conn.commit()
    done = 0
    for row in [dict(r) for r in rows]:
        try:
            prints = fingerprints(Protection().open(row['protected_result']), row['environment'])
        except Exception as error:   # noqa: BLE001 - one unreadable row never stops the pass
            log.warning('identity backfill skipped: %s', type(error).__name__)
            prints = []
        with auth_sessions.transaction(conn):
            claimed = bool(prints) and claim(conn, row['user_id'], prints)
            if not claimed:
                # Remember that this member was looked at, so the next pass moves on.
                auth_sessions.sql(conn, 'INSERT INTO "IdentityFingerprint" (id,user_id,kind,created_at) VALUES (?,?,?,?) ON CONFLICT (id) DO NOTHING',
                                  ('seen:' + row['user_id'], row['user_id'], 'duplicate' if prints else 'unreadable', int(time.time())))
                if prints:
                    log.warning('identity backfill: an existing account shares an identity with an earlier one')
        done += int(claimed)
    return done
