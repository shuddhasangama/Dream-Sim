"""Aggregate counters only. Existing YYYY-MM-DD rows remain the daily authority."""
from datetime import timedelta
import os

import auth_sessions
import db
import places_search as places

MONTHLY = {'search': 6000, 'details': 30000}
EVENTS = ('blocked', 'provider_error', 'empty', 'invalid_input')


def daily_limit():
    try:
        return min(750, max(0, int(os.getenv('DHASHU_PLACES_DAILY_LIMIT', '180'))))
    except ValueError:
        return 0


def _increment(conn, key, ceiling=None):
    stmt = """
        INSERT INTO "PlacesDailyUsage" (id, attempts) VALUES (?, 1)
        ON CONFLICT (id) DO UPDATE SET attempts = "PlacesDailyUsage".attempts + 1
    """
    params = (key,)
    if ceiling is not None:
        stmt += ' WHERE "PlacesDailyUsage".attempts < ?'
        params += (ceiling,)
    return auth_sessions.sql(conn, stmt, params).rowcount == 1


def _prune(conn, now):
    # IST calendar days including today. Daily and monthly counts are never pruned.
    cutoff = (now.date() - timedelta(days=89)).isoformat()
    auth_sessions.sql(conn, 'DELETE FROM "PlacesDailyUsage" WHERE id >= ? AND id < ?',
                      ('hour:', 'hour:' + cutoff))


def charge(conn, now, kind):
    """Serialize the daily and SKU reservations. A denial rolls back both."""
    limit = daily_limit()
    month_limit = MONTHLY[kind]
    day = now.date().isoformat()
    with auth_sessions.transaction(conn):
        if not limit or not _increment(conn, day, limit):
            raise places.Unavailable('daily_limit')
        if not _increment(conn, day[:7] + ':' + kind, month_limit):
            raise places.Unavailable('monthly_limit')
        _increment(conn, day + ':' + kind)
        _increment(conn, 'hour:' + now.strftime('%Y-%m-%dT%H') + ':' + kind)
        _prune(conn, now)


def record(conn, now, event):
    """Outcome counts are separate from paid-attempt counters."""
    if event not in EVENTS:
        raise ValueError(event)
    with auth_sessions.transaction(conn):
        _increment(conn, now.date().isoformat() + ':' + event)


def report(conn, now):
    day = now.date().isoformat()
    cutoff = (now.date() - timedelta(days=89)).isoformat()
    monday = (now.date() - timedelta(days=now.weekday())).isoformat()
    counts = {r['id']: r['attempts'] for r in db.fetch_all(conn, 'PlacesDailyUsage')}

    def snapshot(key):
        return {kind: counts.get(key + ':' + kind, 0) for kind in MONTHLY}

    def daily(key):
        row = snapshot(key)
        row['total'] = counts.get(key, 0)
        row['unknown'] = max(0, row['total'] - sum(row[k] for k in MONTHLY))
        row.update({k: counts.get(key + ':' + k, 0) for k in EVENTS})
        return row

    def rollup(rows):
        return {k: sum(r[k] for r in rows) for k in daily(day)}

    def quota(key, limit):
        used = counts.get(key, 0)
        return dict(used=used, limit=limit, remaining=max(0, limit-used))

    days = {day}
    hours = {}
    for key in counts:
        if key.startswith('hour:'):
            hour = key.split(':')[1]
            if hour[:10] >= cutoff:
                hours[hour] = snapshot('hour:' + hour)
        elif len(key.split(':')[0]) == 10:
            days.add(key[:10])
    history = {date: daily(date) for date in sorted(days, reverse=True)}
    months = {}
    for date, row in history.items():
        bucket = months.setdefault(date[:7], dict.fromkeys(row, 0))
        for field, value in row.items():
            bucket[field] += value
    return dict(as_of=now.isoformat(timespec='seconds'), hourly_from=cutoff,
                daily=quota(day, daily_limit()),
                **{k: quota(day[:7] + ':' + k, v) for k, v in MONTHLY.items()},
                week=rollup([r for d, r in history.items() if monday <= d <= day]),
                days=history, months=months, hours=hours)
