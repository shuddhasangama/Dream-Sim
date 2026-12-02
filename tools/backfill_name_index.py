"""Fill Account.name_index for members whose identity DigiLocker already confirmed (admin-fixes).
DRY RUN by default.

    python tools/backfill_name_index.py            count members whose index is missing or stale
    python tools/backfill_name_index.py --apply    write the index

Needs DHASHU_BLIND_INDEX_KEY (the phone_index key) and the DigiLocker evidence key
(SIGNZY_RECEIPT_ENCRYPTION_KEY) that the app already uses. Run once after the 0017 migration;
new confirmations write the index themselves (verified_identity.apply). Each confirmed member's
encrypted record is opened once here, never at search time. Prints counts and the database
host only: never a name, member id or index value.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import db  # noqa: E402
import member_crypto  # noqa: E402
import verified_identity  # noqa: E402


def run(conn, apply=False, out=print):
    p = db._placeholder(conn)
    rows = conn.execute('SELECT user_id, name_index FROM "Account"').fetchall()
    confirmed = missing = filled = unreadable = 0
    for row in rows:
        try:
            identity = verified_identity.owner_identity(conn, row['user_id'])
        except Exception:   # noqa: BLE001 - evidence the current key cannot open: counted, never printed
            unreadable += 1
            continue
        if not identity:
            continue
        confirmed += 1
        index = member_crypto.name_index(identity.get('name'))
        if index and row['name_index'] != index:
            missing += 1
            if apply:
                filled += conn.execute(f'UPDATE "Account" SET name_index = {p} WHERE user_id = {p}', (index, row['user_id'])).rowcount or 0
    conn.commit()
    out(f'Confirmed identities: {confirmed} · name_index missing or stale: {missing}'
        + (f' -> filled {filled}' if apply else '') + (f' · unreadable records: {unreadable}' if unreadable else ''))
    return {'confirmed': confirmed, 'missing': missing, 'filled': filled, 'unreadable': unreadable}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args(argv)
    if len(os.environ.get('DHASHU_BLIND_INDEX_KEY', '')) < 32:
        parser.error('DHASHU_BLIND_INDEX_KEY (32+ characters) must be set first')
    url = os.environ.get('DATABASE_URL', '')
    host = url.split('@', 1)[1].split('/', 1)[0] if '@' in url else ('sqlite:' + str(db.DEFAULT_DB_PATH))
    print(f'Database host: {host}   mode: {"APPLY" if args.apply else "dry run"}')
    conn = db.get_connection()
    try:
        run(conn, apply=args.apply)
    finally:
        conn.close()


if __name__ == '__main__':
    main()
