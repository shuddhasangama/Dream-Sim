"""Opt-in daily discovery. Views and likes never reserve a person.

Two confirmations allocate an exclusive existing LockIn, under the same
database lock used by legacy matching. Default off until the combined mobile
release and founder city-readiness review are complete.
"""
import os
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import Counter

import db
import launch_cities
import matching
from paging import page_number
import match_checks
import onboarding
import week_service
import meeting_area
from api_contract import ApiError
from generate_users import from_user_row

QUOTA = 2
INTEREST_SECONDS = 7 * 86400
PROPOSAL_SECONDS = 86400


def enabled():
    return os.getenv('DHASHU_DAILY_DISCOVERY', '0') == '1'


def cycle_for(clock):
    # Wednesday onward: keep discovery open, plan for the following weekend.
    return clock.week + (1 if clock.day_index >= 2 else 0)


def day():
    return datetime.fromtimestamp(time.time(), ZoneInfo('Asia/Kolkata')).date().isoformat()


def event(conn, uid, candidate, action):
    db.insert_row(conn, 'DiscoveryEvent', dict(id=uuid.uuid4().hex, user_id=uid,
        candidate_id=candidate, action=action, created_at=int(time.time())))


def market(conn, city):
    entry = launch_cities.find(city)
    if not entry:
        return dict(discovery=0, ready=False, paused=1)
    result = db.fetch_one(conn, 'DiscoveryMarket', id=entry['code'])
    if not result:
        result = dict(id=entry['code'], discovery=int(entry['enabled']), verification=0,
            payments=0, restaurants=0, support=0, paused=0)
    return {**result, 'ready': bool(result['discovery'] and not result['paused'] and
        all(result[k] for k in ('verification', 'payments', 'restaurants', 'support')))}


READINESS_FIELDS = ('discovery', 'verification', 'payments', 'restaurants', 'support', 'paused')
NEEDED = ('discovery', 'verification', 'payments', 'restaurants', 'support')
HISTORY_PREFIX = 'market_readiness:'


def flags(row):
    return {k: bool(row.get(k)) for k in READINESS_FIELDS}


def status(row):
    """City readiness (owner, 2 Dec): 'live' (weekly matches and dates run), 'paused' (emergency stop:
    no new matches or dates, existing dates continue) or 'not_ready' with the switches still needed.
    The same rule as market()['ready']: discovery + the four readiness switches on, not paused."""
    f = flags(row)
    if f['paused']:
        return 'paused', []
    needs = [k for k in NEEDED if not f[k]]
    return ('not_ready', needs) if needs else ('live', [])


def impactful(before, after):
    """A change that starts or stops weekly matches and dates: turning a city Live, pausing it, or
    un-pausing it. These need a confirm and a reason; any other switch saves at once (with undo)."""
    was, now = status(before)[0], status(after)[0]
    return bool(flags(before)['paused'] != flags(after)['paused'] or (now == 'live' and was != 'live'))


def configure_market(conn, code, values, actor=None, reason=None):
    fields = set(READINESS_FIELDS)
    if code not in {c['code'] for c in launch_cities.CITIES} or type(values) is not dict or set(values)!=fields or any(type(v) is not bool for v in values.values()):
        raise ApiError('validation_error', 'Choose a known city and all readiness switches.')
    with week_service.transition(conn, serialize='discovery-market:'+str(code)):   # admin only
        city = next(c for c in launch_cities.CITIES if c['code'] == code)
        before = flags(market(conn, city['name']))
        now = int(time.time())
        db.insert_row(conn, 'DiscoveryMarket', dict(id=code, **{k:int(v) for k,v in values.items()}, updated_at=now))
        if actor is not None and before != flags(values):
            # City readiness history: who, when, city, before -> after, reason. Switch values and the
            # owner's own reason only; no member data. (AppSettingHistory, added in 0019.)
            import json
            db.insert_row(conn, 'AppSettingHistory', dict(id='%020d%s' % (time.time_ns(), uuid.uuid4().hex[:8]), key=HISTORY_PREFIX + code,   # time-ordered id: ties in the same second keep their order
                value=json.dumps(flags(values), sort_keys=True), previous=json.dumps(before, sort_keys=True),
                reason=(reason or '').strip(), changed_by=str(actor), changed_at=now))
    return before


def readiness_history(conn, limit=20):
    """The last `limit` readiness changes, newest first: city, what changed, reason, who id, when."""
    import json
    names = {c['code']: c['name'] for c in launch_cities.CITIES}
    out = []
    for r in db.fetch_all(conn, 'AppSettingHistory'):
        if not str(r['key']).startswith(HISTORY_PREFIX):
            continue
        code = r['key'][len(HISTORY_PREFIX):]
        try:
            after, before = json.loads(r['value']), json.loads(r['previous'] or '{}')
        except ValueError:
            continue
        changes = [{'switch': k, 'before': bool(before.get(k)), 'after': bool(after.get(k))} for k in READINESS_FIELDS if bool(before.get(k)) != bool(after.get(k))]
        out.append({'code': code, 'city': names.get(code, code), 'changes': changes,
                    'status_before': status(before)[0], 'status_after': status(after)[0],
                    'reason': r['reason'] or None, 'changed_by': r['changed_by'], 'changed_at': int(r['changed_at']), '_id': str(r['id'])})
    out.sort(key=lambda x: (x['changed_at'], x['_id']), reverse=True)
    for x in out:
        x.pop('_id')
    return out[:limit]


def member(conn, uid):
    row = db.fetch_one(conn, 'User', id=uid)
    if not row:
        raise ApiError('not_found', 'Profile not found.', 404)
    result=match_checks.attach(conn, [from_user_row(row)])[0]
    result['skills']=db.load_json_field(row['skills_json'],{})
    return result


def members_from_rows(conn, rows):
    """member() for many User rows at once (one match_checks.attach call instead of one each)."""
    people=match_checks.attach(conn, [from_user_row(row) for row in rows])
    for person,row in zip(people,rows):
        person['skills']=db.load_json_field(row['skills_json'],{})
    return people


def complete(user):
    stats = user.get('stats', {})
    if user['journey_state'] not in ('onboarding', 'dating'):
        return False
    return bool(user.get('gender') and user.get('city') and stats.get('age') and user.get('visions') and
        (stats.get('signup_version') != 3 or (stats.get('signup_stats_saved') and
         len(user.get('skills', {}).get('activities', {})) >= onboarding.MIN_SORTED)))


def decision(conn, uid, candidate):
    return db.fetch_one(conn, 'DiscoveryDecision', user_id=uid, candidate_id=candidate)


def unavailable(conn, uid, cycle):
    return bool(week_service.active_for(conn, uid) or db.fetch_one(conn, 'DiscoveryAllocation', user_id=uid, cycle=cycle))


def excluded(conn, a, b):
    for x, y in ((a,b),(b,a)):
        if db.fetch_one(conn, 'DiscoveryBlock', user_id=x, candidate_id=y):
            return True
        pick = decision(conn, x, y)
        if pick and pick['action'] in ('pass', 'block'):
            return True
        # Adopt legacy pre-date passes as exclusions; only explicit reset can
        # reopen them. Prior date-cycle pairings remain separate and protected.
        legacy = db.fetch_all(conn, 'Match', user_id=x, candidate_id=y, action='pass')
        if legacy and not (pick and pick['action'] == 'reset'):
            return True
    return bool(db.fetch_one(conn, 'LockIn', user_a=a, user_b=b)
                or db.fetch_one(conn, 'LockIn', user_a=b, user_b=a))


def excluded_ids(conn, a):
    """speed-verify: everyone excluded(conn, a, b) is True for, in a few queries instead of
    several per candidate. Same rules, both directions: a block, a pass/block decision, a
    legacy pre-date pass not reopened by 'reset', or any lock-in the two ever shared."""
    out = set()
    for mine, theirs in (('user_id', 'candidate_id'), ('candidate_id', 'user_id')):
        picks = {r[theirs]: r['action'] for r in db.fetch_all(conn, 'DiscoveryDecision', **{mine: a})}
        out |= {r[theirs] for r in db.fetch_all(conn, 'DiscoveryBlock', **{mine: a})}
        out |= {b for b, action in picks.items() if action in ('pass', 'block')}
        out |= {r[theirs] for r in db.fetch_all(conn, 'Match', **{mine: a}, action='pass') if picks.get(r[theirs]) != 'reset'}
    for r in auth_sessions_sql(conn, 'SELECT user_a, user_b FROM "LockIn" WHERE user_a = ? OR user_b = ?', (a, a)):
        out.add(r['user_b'] if r['user_a'] == a else r['user_a'])
    return out


def auth_sessions_sql(conn, statement, values):
    import auth_sessions
    return auth_sessions.sql(conn, statement, values).fetchall()


class Batch:
    """adithya-merge (scale, found in review): prepare() checked every member (~1,600) with five
    or six queries each, about 10,000 queries on one Week visit (2.7 s p50 on the 1,600-member
    seed). A Batch reads the same facts ONCE per prepare() call; compatible() applies exactly the
    same rules to them (excluded_ids is the tested batch form of excluded())."""

    def __init__(self, conn, uid, cycle):
        import account_deletion
        self.conn, self.uid = conn, uid
        self.hidden = account_deletion.hidden_ids(conn)
        active = db.fetch_all(conn, 'LockIn', status='active')
        self.busy = ({r['user_a'] for r in active} | {r['user_b'] for r in active}
                     | {r['user_id'] for r in db.fetch_all(conn, 'DiscoveryAllocation', cycle=cycle)})
        self.excluded = excluded_ids(conn, uid)
        self._markets = {}

    def market(self, city):
        if city not in self._markets:
            self._markets[city] = market(self.conn, city)
        return self._markets[city]


def compatible(conn, a, b, cycle, batch=None):
    if batch is not None and batch.uid != a['user_id']:
        batch = None   # a batch holds one member's exclusions only
    if a['user_id']==b['user_id'] or not complete(a) or not complete(b):
        return False
    import account_deletion   # feat-delete: never offered once deletion is requested
    if b['user_id'] in (batch.hidden if batch else account_deletion.hidden_ids(conn)):
        return False
    city_market = batch.market if batch else (lambda city: market(conn, city))
    if not city_market(a['city'])['discovery'] or not city_market(b['city'])['discovery']:
        return False
    import reach_access   # client answer 5: one visibility rule
    if not reach_access.visible(a,b):
        return False
    if batch:
        if b['user_id'] in batch.busy or b['user_id'] in batch.excluded:
            return False
    elif unavailable(conn,b['user_id'],cycle) or excluded(conn,a['user_id'],b['user_id']):
        return False
    return matching.mutual_open(a,b)


def require_date_ready(conn, a, b, cycle):
    if not compatible(conn,a,b,cycle) or not compatible(conn,b,a,cycle) or unavailable(conn,a['user_id'],cycle):
        raise ApiError('pair_unavailable', 'This pairing is no longer available. Explore other profiles.', 409)
    import date_preferences   # client answer 3: the member's own preferences, before accepting
    date_preferences.require(conn, a['user_id'], 'accept a match')
    import signup_verification, verification_payment
    for user in (a,b):
        if not __import__('launch_controls').cleared(user['bgv_status']) or user['journey_state']!='dating':
            raise ApiError('verification_required', 'Both profiles must complete verification before a date.', 409)
        if not market(conn,user['city'])['ready']:
            raise ApiError('city_not_ready', 'Discovery is open. Dates will open when local services are ready.', 409)
        if not signup_verification.matching_satisfied(db.fetch_one(conn,'Account',user_id=user['user_id'])):
            raise ApiError('verification_required', 'Contact verification is required.', 409)
        if user['stats'].get('signup_version')==3 and not verification_payment.view(conn,user['user_id'])['can_begin']:
            raise ApiError('payment_required', 'Complete registration and verification before confirming.', 409)


def preview(user):
    # Deliberately no name, photo, phone, exact DOB or BGV evidence here.
    return dict(id=user['user_id'], age=user['stats'].get('age'), city=user.get('city'),
        verification='Verified' if user['bgv_status']=='verified' else 'Unverified',matchable=__import__('launch_controls').cleared(user['bgv_status']),
        pillars=[v['key'] for v in user.get('visions',[])])


def snapshot(conn, uid, cycle, passed_page=1, proposals_page=1):
    passed_result = db.fetch_page(conn, 'DiscoveryDecision', page=passed_page, page_size=20,
        order_by=('candidate_id', 'id'), user_id=uid, action='pass')
    if type(proposals_page) is not int or not 1 <= proposals_page <= 10000:
        raise ValueError('proposals_page must be between 1 and 10000')
    user = member(conn,uid)
    status = market(conn,user.get('city'))
    profiles = []
    if complete(user) and status['discovery'] and not unavailable(conn,uid,cycle):
        for row in db.fetch_page(conn,'DiscoveryExposure',page_size=QUOTA,
                                 order_by=('created_at','id'),user_id=uid,day=day())['rows']:
            other=member(conn,row['candidate_id'])
            if compatible(conn,user,other,cycle):
                pick=decision(conn,uid,other['user_id'])
                profiles.append({**preview(other),'action':pick['action'] if pick else 'none'})
    proposals=[]
    p = db._placeholder(conn)
    proposal_sql = (f'SELECT * FROM "DiscoveryProposal" WHERE state={p} AND cycle={p} '
                    f'AND expires_at>{p} AND (user_a={p} OR user_b={p}) '
                    f'ORDER BY created_at DESC,id DESC LIMIT {p} OFFSET {p}')
    proposal_rows = [db._row_to_dict(row) for row in db._execute(conn, proposal_sql,
        ('proposed', cycle, time.time(), uid, uid, 21, (proposals_page - 1) * 20)).fetchall()]
    for row in proposal_rows[:20]:
        other=row['user_b'] if uid==row['user_a'] else row['user_a']
        if compatible(conn,user,member(conn,other),cycle):
            peer = member(conn,other)
            confirmed = bool(row['confirm_a'] if uid==row['user_a'] else row['confirm_b'])
            area = row.get('meeting_area')
            prompt = meeting_area.prompt(user, peer, area if confirmed else None, None if confirmed else area)
            proposals.append(dict(id=row['id'],profile=preview(peer),expires_at=row['expires_at'],
                confirmed=confirmed, **({'meeting_area':prompt} if prompt else {})))
    code='signup_incomplete' if not complete(user) else 'city_waitlist' if not status['discovery'] else 'allocated' if unavailable(conn,uid,cycle) else 'city_not_ready' if not status['ready'] else 'verification_pending' if not __import__('launch_controls').cleared(user['bgv_status']) else 'ready'
    messages={'signup_incomplete':'Complete Vision, age, gender, city and Chemistry to explore.',
        'city_waitlist':'Your city is on the waitlist. We will open discovery when it is ready.',
        'allocated':'You already have a date-cycle allocation. Continue with your date preferences and availability.',
        'city_not_ready':'Explore now. Local verification, payments, restaurant and support readiness must be confirmed before dates open.',
        'verification_pending':'You can explore verified and unverified profiles. Complete verification to express interest and arrange dates.',
        'ready':'Up to two profiles each day. Only mutual interest followed by both confirmations creates a pairing.'}
    passed=[r['candidate_id'] for r in passed_result['rows']]
    return dict(mode='discovery', passed=passed, profiles=profiles, proposals=proposals, status=code,message=messages[code],
        passed_page=passed_page, passed_has_more=passed_result['has_more'],
        proposals_page=proposals_page, proposals_has_more=len(proposal_rows)>20,
        empty_message='No mutual match this time. We will check again when new compatible people become available.',
        cycle=cycle,quota=QUOTA,reset_timezone='Asia/Kolkata',date_ready=status['ready'] and __import__('launch_controls').cleared(user['bgv_status']),
        prepare_request={'path':'/api/v1/discovery/prepare','body':{}} if code not in ('signup_incomplete','city_waitlist','allocated') else None)


def prepare(conn, uid, cycle):
    with week_service.transition(conn, uid, serialize=f'discovery-generation:{cycle}'):   # perf-rowlock: allocation, once per member per cycle
        user=member(conn,uid)
        import reviewer_accounts   # client answer 9: a store reviewer is never offered a real member
        if (reviewer_accounts.is_reviewer(conn,uid) or not complete(user) or not market(conn,user.get('city'))['discovery']
                or unavailable(conn,uid,cycle)):
            return snapshot(conn,uid,cycle)
        seen=db.fetch_all(conn,'DiscoveryExposure',user_id=uid)
        today=[r for r in seen if r['day']==day()]
        candidates=[]
        all_exposures=db.fetch_all(conn,'DiscoveryExposure')
        pending=db.fetch_all(conn,'DiscoveryDecision',action='interest')
        # adithya-merge (scale): every fact below is read once (see Batch); the rules are unchanged.
        batch=Batch(conn,uid,cycle)
        rows=db.fetch_all(conn,'User')
        people=members_from_rows(conn,rows)
        my_picks={r['candidate_id']:r for r in db.fetch_all(conn,'DiscoveryDecision',user_id=uid)}
        answered={(r['user_id'],r['candidate_id']) for r in auth_sessions_sql(conn,'SELECT user_id, candidate_id FROM "DiscoveryDecision"',())}
        created={r['user_id']:r['created_at'] for r in auth_sessions_sql(conn,'SELECT user_id, created_at FROM "Account"',())}
        shown=Counter(r['candidate_id'] for r in all_exposures)
        for row,other in zip(rows,people):
            if any(r['candidate_id']==row['id'] for r in today):
                continue
            prior=[r for r in seen if r['candidate_id']==row['id']]
            pick=my_picks.get(row['id'])
            if prior and not (pick and pick['action']=='reset' and pick['updated_at']>=max(r['created_at'] for r in prior)):
                continue
            if compatible(conn,user,other,cycle,batch):
                count=shown[row['id']]
                unanswered=sum(d['candidate_id']==row['id'] and d['updated_at']>time.time()-INTEREST_SECONDS and (row['id'],d['user_id']) not in answered for d in pending)
                candidates.append((meeting_area.priority(user,other),count+unanswered,str(created.get(row['id']) or ''),row['id']))
        for _,_,_,candidate in sorted(candidates)[:max(0,QUOTA-len(today))]:
            db.insert_row(conn,'DiscoveryExposure',dict(id=uuid.uuid4().hex,user_id=uid,candidate_id=candidate,day=day(),created_at=int(time.time())))
            event(conn,uid,candidate,'shown')
        return snapshot(conn,uid,cycle)


def act(conn, uid, candidate, action, cycle):
    if action == 'block' and isinstance(candidate, str):
        import member_safety
        member_safety.submit(conn, uid, {'context':'discovery', 'context_id':candidate,
            'action':'block', 'reason':'', 'details':'', 'request_id':'discovery-block:'+candidate})
        return snapshot(conn, uid, cycle)
    if action not in ('interest','pass','reset','block') or not isinstance(candidate,str):
        raise ApiError('validation_error','Choose interest, pass, reset or block.')
    with week_service.transition(conn, uid, candidate):   # perf-rowlock: these two members only
        user=member(conn,uid);other=member(conn,candidate)
        old=decision(conn,uid,candidate)
        if action=='reset':
            legacy=db.fetch_all(conn,'Match',user_id=uid,candidate_id=candidate,action='pass')
            if not (old and old['action']=='pass' or legacy):
                raise ApiError('state_conflict','Only your own pre-date passes can be reconsidered.',409)
            if db.fetch_one(conn,'DiscoveryBlock',user_id=uid,candidate_id=candidate):
                raise ApiError('state_conflict','Blocked profiles cannot be reconsidered here.',409)
        elif not db.fetch_all(conn,'DiscoveryExposure',user_id=uid,candidate_id=candidate):
            raise ApiError('not_found','Profile not shown to you.',404)
        elif action=='interest':
            require_date_ready(conn,user,other,cycle)
        if action=='block':
            db.insert_row(conn,'DiscoveryBlock',dict(id=f'{uid}:{candidate}',user_id=uid,candidate_id=candidate))
        db.insert_row(conn,'DiscoveryDecision',dict(id=f'{uid}:{candidate}',user_id=uid,candidate_id=candidate,action=action,updated_at=int(time.time())))
        import reach_cache; reach_cache.invalidate(uid, candidate)   # speed-verify: both REACH pools recompute
        event(conn,uid,candidate,action)
        if action in ('pass','block','reset'):
            for row in db.fetch_all(conn,'DiscoveryProposal',state='proposed'):
                if {row['user_a'],row['user_b']}=={uid,candidate}:
                    row['state']='declined';db.insert_row(conn,'DiscoveryProposal',row)
        reciprocal=decision(conn,candidate,uid)
        if action=='interest' and reciprocal and reciprocal['action']=='interest' and reciprocal['updated_at']>time.time()-INTEREST_SECONDS:
            prior=[r for r in db.fetch_all(conn,'DiscoveryProposal',state='proposed') if {r['user_a'],r['user_b']}=={uid,candidate} and r['cycle']==cycle and r['expires_at']>time.time()]
            if not prior:
                a,b=sorted((uid,candidate))
                db.insert_row(conn,'DiscoveryProposal',dict(id=uuid.uuid4().hex,user_a=a,user_b=b,cycle=cycle,state='proposed',expires_at=int(time.time())+PROPOSAL_SECONDS,created_at=int(time.time())))
                event(conn,uid,candidate,'proposed')
        return snapshot(conn,uid,cycle)


def confirm(conn, uid, proposal_id, clock, area=None):
    # perf-rowlock: lock the actor and both members of this proposal. Competing
    # proposals that share a member queue on that member's row.
    peek=db.fetch_one(conn,'DiscoveryProposal',id=proposal_id) if isinstance(proposal_id,str) else None
    with week_service.transition(conn, uid, *((peek['user_a'],peek['user_b']) if peek else ())):
        row=db.fetch_one(conn,'DiscoveryProposal',id=proposal_id)
        if not row or uid not in (row['user_a'],row['user_b']):
            raise ApiError('not_found','Pairing not found.',404)
        import member_safety
        member_safety.require_unblocked(conn, row['user_a'], row['user_b'])
        if row['state']=='confirmed':
            return {'confirmed':True}
        if row['state']!='proposed' or row['expires_at']<=time.time() or row['cycle']!=cycle_for(clock):
            raise ApiError('proposal_expired','This proposal has ended. Explore available profiles.',409)
        a,b=member(conn,row['user_a']),member(conn,row['user_b'])
        require_date_ready(conn,a,b,cycle_for(clock))
        for x,y in ((a,b),(b,a)):
            pick=decision(conn,x['user_id'],y['user_id'])
            if not pick or pick['action']!='interest' or pick['updated_at']<=time.time()-INTEREST_SECONDS:
                raise ApiError('pair_unavailable','This pairing is no longer available.',409)
        choice = meeting_area.check(a,b,area,row.get('meeting_area'))
        if choice != row.get('meeting_area'):
            row['confirm_a'] = row['confirm_b'] = 0
            row['meeting_area'] = choice
        row['confirm_a' if uid==row['user_a'] else 'confirm_b']=1
        if row['confirm_a'] and row['confirm_b']:
            for person in (row['user_a'],row['user_b']):
                db.insert_row(conn,'DiscoveryAllocation',dict(id=f'{person}:{row["cycle"]}',user_id=person,cycle=row['cycle'],proposal_id=row['id']))
            import lockin
            pair=lockin.on_mutual_interest(row['user_a'],row['user_b'],row['cycle'],clock)
            db.insert_row(conn,'LockIn',dict(id='discovery:'+row['id'],meeting_area=choice,**pair))
            row['state']='confirmed'
            event(conn,uid,row['user_b'] if uid==row['user_a'] else row['user_a'],'confirmed')
            import push_service   # push batch: the other member learns it on their phone (no names)
            push_service.notify(conn,row['user_b'] if uid==row['user_a'] else row['user_a'],'mutual_interest','discovery:'+row['id'])
        db.insert_row(conn,'DiscoveryProposal',row)
        return {'confirmed':row['state']=='confirmed'}


def register(api, get_db, get_clock):
    from flask import g,jsonify,request
    from api_contract import json_object
    def ready():
        if not enabled():raise ApiError('not_available','Daily discovery is not enabled.',404)
        return g.api_user['user_id']
    @api.get('/discovery')
    def read_discovery():
        def page_arg(name):
            value=request.args.get(name,'1')
            try:
                return page_number(value)
            except ValueError:
                raise ApiError('validation_error',name+' must be between 1 and 10000.',400)
        return jsonify(snapshot(get_db(),ready(),cycle_for(get_clock()),
            passed_page=page_arg('passed_page'),proposals_page=page_arg('proposals_page')))
    @api.post('/discovery/prepare')
    def prepare_discovery():
        json_object()
        return jsonify(prepare(get_db(),ready(),cycle_for(get_clock())))
    @api.post('/discovery/decision')
    def decide_discovery():
        body=json_object(required={'candidate_id','action'})
        return jsonify(act(get_db(),ready(),body['candidate_id'],body['action'],cycle_for(get_clock())))
    @api.post('/discovery/confirm')
    def confirm_discovery():
        body=json_object(required={'proposal_id'},optional={'meeting_area'})
        if not isinstance(body['proposal_id'],str):raise ApiError('validation_error','Choose a pairing.')
        return jsonify(confirm(get_db(),ready(),body['proposal_id'],get_clock(),body.get('meeting_area')))
