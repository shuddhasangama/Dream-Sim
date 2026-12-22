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
    # Paying does not turn a pending check into verification. Even in a
    # checks-skipped market, skipped profiles are not verified profiles.
    return ((viewer or {}).get('bgv_status') != 'verified'
            or (candidate or {}).get('bgv_status') == 'verified')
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
    import week_service
    matches=week_service.visible_matches(conn,uid,db.fetch_all(conn,'Match',user_id=uid,week=clock.week))
    if not matches:
        return {'locked':False,'reason':None}
    first=min(clock_module.SimulationClock.parse(r['week'],r['revealed_at']) for r in matches)
    if clock<first:
        return {'locked':False,'reason':None}
    for row in matches:
        reveal=clock_module.SimulationClock.parse(row['week'],row['revealed_at'])
        # Do not unlock between the first and subsequent daily reveals.
        if clock<reveal:
            return {'locked':True,'reason':LOCK_REASON}
        candidate=row['candidate_id']
        if row['action']=='pass':
            continue
        their=db.fetch_one(conn,'Match',user_id=candidate,candidate_id=uid,week=row['week'])
        if their and their['action']=='pass':
            continue
        closes=clock_module.SimulationClock.parse(row['week'],row['window_closes_at'])
        status=cadence.match_status({'revealed_at':reveal,'window_closes_at':closes,'action':row['action']},clock)
        if status=='open' or (row['action']=='interest' and (clock<closes or async_rehearsal.enabled())):
            return {'locked':True,'reason':LOCK_REASON}
    return {'locked':False,'reason':None}
