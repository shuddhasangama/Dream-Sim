"""Canonical identity remains encrypted; only age and supported gender enter matching Stats."""
import json
from signzy import runtime
import db
from bgv_app import Protection


UNDERAGE_MESSAGE = 'You must be 18 or older to use DhaShu. If your date of birth is incorrect, contact support.'


def underage_result(conn,uid):
    """A reset or provider error cannot clear a minor's result. A newer confirmed adult ID can."""
    import auth_sessions
    rows=auth_sessions.sql(conn, """
        SELECT protected_result FROM "DigiLockerSession"
        WHERE user_id=? AND state IN ('needs_review','reset') AND protected_result IS NOT NULL
          AND created_at > COALESCE((SELECT MAX(created_at) FROM "DigiLockerSession"
              WHERE user_id=? AND state='complete' AND protected_result IS NOT NULL), '')
        ORDER BY created_at DESC
    """, (uid,uid))
    for row in rows:
        if Protection().open(row['protected_result']).get('adult') is False:
            return True
    return False


def owner_identity(conn,uid):
    user=db.fetch_one(conn,'User',id=uid)
    stats=json.loads(user.get('stats_json') or '{}') if user else {}
    sid=stats.get('identity_session_id')
    if not sid or underage_result(conn,uid):return None
    row=db.fetch_one(conn,'DigiLockerSession',id=sid)
    if not row or row['environment']!=runtime.environment() or row['user_id']!=uid or row['state']!='complete' or not row.get('protected_result'):return None
    identity=Protection().open(row['protected_result'])
    return {key:identity[key] for key in ('name','dob','age','age_as_of','gender') if key in identity}


def apply(conn,uid,sid,identity,environment):
    # Replaying an older successful session cannot restore a superseded identity.
    if underage_result(conn,uid):return
    user=db.fetch_one(conn,'User',id=uid)
    stats=json.loads(user['stats_json'] or '{}')
    if stats.get('declared_age') is not None:
        stats['identity_age_discrepancy']=stats['declared_age']!=identity['age']
    stats.update(age=identity['age'],age_band=__import__('onboarding').age_band_for(identity['age']),identity_session_id=sid,identity_environment=environment)
    if identity.get('gender') in ('male','female'):
        stats['gender']=identity['gender']
    # Name/DOB stay in the protected identity record. Never put them in public Stats.
    user['stats_json']=json.dumps(stats,ensure_ascii=False)
    # bug-age: the verified age opens the age filter in the stored preferences too (reads already
    # do this through generate_users.from_user_row; this keeps the stored row in step).
    if 'preferences_json' in user:
        import matching
        user['preferences_json']=json.dumps(matching.unlock_levers_for(json.loads(user['preferences_json'] or '{}'),stats),ensure_ascii=False)
    db.insert_row(conn,'User',user)
    set_name_index(conn,uid,identity.get('name'))


def set_name_index(conn,uid,name):
    """admin-fixes: keep Account.name_index (HMAC of the verified full name) in step, so the admin
    Users search finds the member by full name. Only the keyed hash is stored; no key, no index."""
    import member_crypto,auth_sessions
    import sqlite3
    try:
        auth_sessions.sql(conn,'UPDATE "Account" SET name_index=? WHERE user_id=?',(member_crypto.name_index(name),uid))
    except sqlite3.OperationalError as exc:   # slim test databases without the Account table only
        if 'no such table' not in str(exc):raise
