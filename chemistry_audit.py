"""Read-only aggregate. Never print profile data or change member status."""
import json

import auth_sessions
import db
from self_signup import chemistry_done


def counts(conn):
    rows = auth_sessions.sql(conn, """
        SELECT u.stats_json, u.skills_json FROM "User" u
        JOIN "Account" a ON a.user_id=u.id
        WHERE u.bgv_status='verified' AND a.auth_enabled=1 AND a.locked_at IS NULL
          AND a.deletion_due_at IS NULL AND a.reviewer=0
    """, ())
    total = incomplete = 0
    for row in rows:
        total += 1
        stats = json.loads(row['stats_json'] or '{}')
        skills = json.loads(row['skills_json'] or '{}')
        if not chemistry_done(stats, skills):
            incomplete += 1
    return total, incomplete


def report(conn):
    total, incomplete = counts(conn)
    print(f'Chemistry audit | verified active={total} | incomplete={incomplete}', flush=True)


if __name__ == '__main__':
    connection = db.get_connection()
    try:
        report(connection)
    finally:
        connection.close()
