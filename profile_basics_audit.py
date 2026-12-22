"""Read-only counts for registered profiles. No personal data in the output."""
import json

import auth_sessions
from self_signup import VERSION, invalid_basics


def counts(conn):
    # One row per registered user, including disabled and reviewer accounts.
    rows = auth_sessions.sql(conn, """
        SELECT u.stats_json, u.bgv_status,
               EXISTS (SELECT 1 FROM "BillingPurchase" p WHERE p.user_id=u.id
                       AND p.product='verification' AND p.payment_status='captured') AS paid
        FROM "User" u
        WHERE EXISTS (SELECT 1 FROM "Account" a WHERE a.user_id=u.id)
    """, ())
    result = dict(registered=0, incomplete=0, age=0, gender=0, city=0,
                  incomplete_drafts=0, incomplete_after_stats=0,
                  incomplete_verified=0, incomplete_captured=0)
    for row in rows:
        result['registered'] += 1
        try:
            stats = json.loads(row['stats_json'] or '{}')
        except (ValueError, TypeError):
            stats = {}
        invalid = invalid_basics(stats if isinstance(stats, dict) else {})
        if not invalid:
            continue
        result['incomplete'] += 1
        for field in invalid:
            result[field] += 1
        draft = (isinstance(stats, dict) and stats.get('signup_version') == VERSION
                 and not stats.get('signup_stats_saved') and not stats.get('signup_submitted')
                 and row['bgv_status'] != 'verified' and not row['paid'])
        result['incomplete_drafts' if draft else 'incomplete_after_stats'] += 1
        result['incomplete_verified'] += int(row['bgv_status'] == 'verified')
        result['incomplete_captured'] += int(row['paid'])
    return result


def report(conn):
    print('Profile basics audit | ' + ' | '.join(f'{k}={v}' for k, v in counts(conn).items()), flush=True)
