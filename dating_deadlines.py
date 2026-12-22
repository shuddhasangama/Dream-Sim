"""End unfinished weekly first-date agreements at Friday 00:00, dating time."""
import uuid

import async_rehearsal
import auth_sessions
import db
import discovery

sql = auth_sessions.sql

_DUE = """
    SELECT l.id, l.user_a, l.user_b FROM "LockIn" l
    WHERE l.status='active' AND l.dates_completed=0 AND l.week<=?
      AND NOT EXISTS (SELECT 1 FROM "DatePlan" p WHERE p.lockin_id=l.id
                      AND p.status IN ('confirmed','completed'))
"""


def expire(conn, clock, uid=None):
    # Daily discovery and independent per-member rehearsals have no shared Thursday.
    if async_rehearsal.enabled() or discovery.enabled():
        return 0
    last = clock.week if clock.day_index >= 4 else clock.week - 1
    if last < 1:
        return 0
    query, args = _DUE, (last,)
    if uid is not None:
        query += ' AND (l.user_a=? OR l.user_b=?)'
        args += (uid, uid)
    count = 0
    for pair in sql(conn, query, args).fetchall():
        with auth_sessions.transaction(conn):
            # Same lock order as signing. A confirmation that won the race survives.
            db.lock_user_rows(conn, pair['user_a'], pair['user_b'])
            lid = pair['id']
            if not sql(conn, _DUE + ' AND l.id=?', (last, lid)).fetchone():
                continue
            for plan in db.fetch_all(conn, 'DatePlan', lockin_id=lid, status='pending_signatures'):
                sql(conn, """UPDATE "DatePlan" SET status='cancelled' WHERE id=?""", (plan['id'],))
                sql(conn, """INSERT INTO "DateResolution" (id,dateplan_id,kind,created_at)
                    VALUES (?,?,'agreement_expired',?) ON CONFLICT(dateplan_id) DO NOTHING""",
                    (uuid.uuid4().hex, plan['id'], str(clock)))
            sql(conn, """UPDATE "LockIn" SET status='released', release_reason='agreement_expired'
                WHERE id=?""", (lid,))
            count += 1
    return count
