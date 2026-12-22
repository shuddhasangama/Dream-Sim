"""Operator-controlled dating time. No device writes, timers or changes to member records."""
import argparse
import os
import time
import uuid
from datetime import datetime, timedelta

import auth_sessions
import clock
import dateplan
import db
import prod_guard

FORMAT = '%Y-%m-%dT%H:00'


def seed():
    return os.getenv('DHASHU_MANUAL_CLOCK_START', '').strip()


def enabled():
    return bool(seed()) and not prod_guard.production()


def parse(value):
    moment = datetime.strptime(value, FORMAT)
    if moment.strftime(FORMAT) != value or moment.date() < clock.WEEK_ONE_MONDAY:
        raise ValueError('Use YYYY-MM-DDTHH:00 in IST, from 2026-01-05 onward.')
    return moment


def key():
    # A new start has a fresh namespace. A restart with the same start resumes exactly.
    if not enabled():
        raise ValueError('Manual dating time is disabled.')
    return 'dating.manual.' + parse(seed()).strftime(FORMAT)


def read(conn):
    row = auth_sessions.sql(conn, 'SELECT value FROM "AppSetting" WHERE key=?', (key(),)).fetchone()
    return parse(row['value'] if row else seed())


def snapshot(conn):
    return clock.real_time_clock(read(conn))


def checkpoints(conn, now):
    monday = (now - timedelta(days=now.weekday())).replace(hour=0)
    points = {}
    def mark(at, label):
        if at > now:
            points.setdefault(at, set()).add(label)

    for day, hour, name in [(0,10,'REACH'), (0,11,'Reality Check closes'), (0,12,'Match 1'),
                            (1,12,'Match 2'), (2,12,'Match 3'), (2,18,'Availability'),
                            (3,12,'Overlap and planning'), (3,18,'Agreement'), (4,0,'Agreement deadline'),
                            (6,21,'Reality Check'), (7,10,'Next week')]:
        mark(monday + timedelta(days=day,hours=hour), name)
    # Every pair gets its own date and debrief checkpoint, including earlier dates.
    rows = auth_sessions.sql(conn, """
        SELECT datetime,meal FROM "DatePlan" WHERE datetime>=? AND datetime<?
        AND status IN ('pending_signatures','confirmed')""",
        ((monday+timedelta(days=4)).isoformat(), (monday+timedelta(days=7)).isoformat()))
    for row in rows:
        start = datetime.fromisoformat(row['datetime'])
        rounded = start.replace(minute=0,second=0,microsecond=0)
        mark(rounded + timedelta(hours=int(rounded < start)), 'Date')
        mark(rounded.replace(hour=dateplan.debrief_opens_hour(row['meal'])), 'Debrief')
    return sorted((at, ' + '.join(sorted(names))) for at, names in points.items())


def advance(conn, target=None, expected=None):
    with auth_sessions.transaction(conn):
        sql = auth_sessions.sql
        stamp = int(time.time())
        name = key()
        sql(conn, """INSERT INTO "AppSetting" (key,value,updated_at,updated_by)
            VALUES (?,?,?,?) ON CONFLICT(key) DO NOTHING""", (name,seed(),stamp,'manual-clock'))
        if db._is_postgres_connection(conn):
            sql(conn, 'SELECT key FROM "AppSetting" WHERE key=? FOR UPDATE', (name,)).fetchone()
        now = read(conn)
        if expected and parse(expected) != now:
            raise ValueError('Clock already changed. Run status again.')
        dest = parse(target) if target else checkpoints(conn, now)[0][0]
        if dest <= now:
            raise ValueError('Time can only move forward. No rows changed.')
        value = dest.strftime(FORMAT)
        sql(conn, 'UPDATE "AppSetting" SET value=?, updated_at=?, updated_by=? WHERE key=?',
            (value,stamp,'manual-clock',name))
        sql(conn, """INSERT INTO "AppSettingHistory"
            (id,key,value,previous,reason,changed_by,changed_at) VALUES (?,?,?,?,?,?,?)""",
            (uuid.uuid4().hex,name,value,now.strftime(FORMAT),'set' if target else 'next','manual-clock',stamp))
    import dating_deadlines
    dating_deadlines.expire(conn, clock.real_time_clock(dest))
    return dest


def main():
    parser = argparse.ArgumentParser(description='Shared dating clock, whole hours in India time.')
    parser.add_argument('action', choices=['status','next','set'])
    parser.add_argument('timestamp', nargs='?', help='For set only, e.g. 2027-06-10T12:00')
    parser.add_argument('--expect', help='Only advance if the current timestamp matches')
    args = parser.parse_args()
    if (args.action == 'set') != bool(args.timestamp):
        parser.error('Only set needs a timestamp.')
    try:
        key()
        conn = db.get_connection()
        try:
            moment = read(conn) if args.action == 'status' else advance(conn, args.timestamp, args.expect)
            print('Held at', moment.strftime(FORMAT), 'IST', moment.strftime('%a'), 'week', clock.real_time_clock(moment).week)
            for at, label in checkpoints(conn, moment):
                print(at.strftime('%a %Y-%m-%d %H:%M'), label)
        finally:
            conn.close()
    except ValueError as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
