"""Read-only REACH availability during a persisted matching/date cycle."""
import cadence
import clock as clock_module
import db
import async_rehearsal

LOCKED_STATES={'relationship','engaged','married'}


def visible(viewer, candidate):
    """Client answer 5 (2026-11-27), the one visibility rule for REACH counts, match lists
    and weekly matching: an unverified member sees verified AND unverified members; a
    verified member sees ONLY verified members."""
    import launch_controls   # BGV off: members whose checks were skipped count on both sides
    if launch_controls.cleared((viewer or {}).get('bgv_status')):
        return launch_controls.cleared((candidate or {}).get('bgv_status'))
    return True
LOCK_REASON='REACH is paused while matches are being reviewed or a date/debrief is in progress. It reopens when no candidates remain or you return to the pool.'

def state(conn,user,clock):
    uid=user['user_id']
    if user['journey_state'] in LOCKED_STATES:
        return {'locked':True,'reason':'REACH is closed after Dating.'}
    pairs=db.fetch_all(conn,'LockIn',user_a=uid)+db.fetch_all(conn,'LockIn',user_b=uid)
    if any(r['status']=='active' for r in pairs):
        return {'locked':True,'reason':LOCK_REASON}
    if __import__('discovery').enabled():
        return {'locked':False,'reason':None}
    matches=db.fetch_all(conn,'Match',user_id=uid,week=clock.week)
    if not matches:
        return {'locked':False,'reason':None}
    first=min(clock_module.SimulationClock.parse(r['week'],r['revealed_at']) for r in matches)
    if clock<first:
        return {'locked':False,'reason':None}
    all_active=db.fetch_all(conn,'LockIn',status='active')
    unavailable={member for pair in all_active for member in (pair['user_a'],pair['user_b'])}
    from generate_users import from_user_row
    import meeting_area
    owner = from_user_row(db.fetch_one(conn, 'User', id=uid))
    for row in matches:
        person = db.fetch_one(conn, 'User', id=row['candidate_id'])
        if not person or not meeting_area.shared(owner, from_user_row(person)):
            continue
        reveal=clock_module.SimulationClock.parse(row['week'],row['revealed_at'])
        # Do not unlock between the first and subsequent daily reveals.
        if clock<reveal:
            return {'locked':True,'reason':LOCK_REASON}
        candidate=row['candidate_id']
        closed_pair=any(r['week']==row['week'] and candidate in (r['user_a'],r['user_b']) and r['status'] in ('released','completed') for r in pairs)
        if closed_pair or row['action']=='pass' or candidate in unavailable:
            continue
        if not __import__('launch_controls').cleared(person['bgv_status']) or person['journey_state']!='dating':
            continue
        their=db.fetch_one(conn,'Match',user_id=candidate,candidate_id=uid,week=row['week'])
        if their and their['action']=='pass':
            continue
        closes=clock_module.SimulationClock.parse(row['week'],row['window_closes_at'])
        status=cadence.match_status({'revealed_at':reveal,'window_closes_at':closes,'action':row['action']},clock)
        if status=='open' or (row['action']=='interest' and (clock<closes or async_rehearsal.enabled())):
            return {'locked':True,'reason':LOCK_REASON}
    return {'locked':False,'reason':None}
