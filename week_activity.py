"""Read-only completion evidence for the current pair's week."""
import db
import planning_service


def completed(conn, uid, pair, plan, matches, *, week=None):
    result = {f'match_{m["slot"]}': 'Done' for m in matches if m['action'] in ('interest', 'pass')}
    for m in matches:
        if m['action'] in ('interest','pass'):
            result[f'match_{m["slot"]}_closes']='Done'
    if not pair:
        return result
    pair = db.fetch_one(conn, 'LockIn', id=pair['id'])
    if not pair:
        return result
    if plan or planning_service.slots(conn, pair['id'], uid, week):
        result['slots'] = 'Completed'
    if plan:
        result['calendar_closes'] = 'Completed'
    if plan and plan['status'] in ('confirmed','completed'):
        result['sign'] = 'Completed'
    if plan:
        if db.fetch_one(conn,'DateFeedback',dateplan_id=plan['id'],user_id=uid):
            feedback=db.fetch_one(conn,'DateFeedback',dateplan_id=plan['id'],user_id=uid)
            if db.load_json_field(feedback['payload_json'],{}).get('decision'):
                result['debrief']='Completed'
        if plan.get('display_status') == 'completed_awaiting_agreement':
            result['actual_date']='Completed'
        resolution = db.fetch_one(conn,'DateResolution',dateplan_id=plan['id'])
        if resolution and resolution['kind'] in ('keep_dating', 'both_relationship'):
            result['actual_date']='Completed'
    # Do not mark a date or Debrief completed merely because time has passed.
    return result
