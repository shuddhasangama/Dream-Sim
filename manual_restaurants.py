"""Manual inventory adapter. No provider calls, deposits, timed holds or releases.

One inventory unit is a table for two. Allocation is atomic across couples;
the first member selects for the pair. Policy and restaurant details are frozen
on allocation. Future provider/hold adapters can replace allocation separately.
"""
import json
import os
import time
import uuid
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import auth_sessions
import calendar_dating
import date_alignment
import db
import launch_cities
import locale_defaults
import neighbourhood_catalog
import planning_service as planning
from api_contract import ApiError
from restaurant_preferences import CUISINES, DIETS, identifiers, preferred_cuisines

TZ = ZoneInfo('Asia/Kolkata')
FIELDS = ('neighbourhood', 'budget', 'cuisine')
DEFAULTS = {'neighbourhood': 'optional', 'budget': 'required', 'cuisine': 'optional',
            'priorities': {f'{d}|{m}': (10 if m == 'lunch' else 20 if m == 'coffee' else 30 if m == 'breakfast' else 40)
                           for d, m in calendar_dating.valid_slots()}}
HOURS = {'breakfast': '09:00', 'lunch': '13:00', 'coffee': '17:00', 'dinner': '19:30'}


def modes():
    # The simulator can never be combined with real inventory or suggestions.
    values = tuple(v.strip() for v in os.getenv('DHASHU_RESTAURANT_MODE', '').split(','))
    return values if values in (('manual',), ('suggest',), ('manual', 'suggest')) else ()


def enabled():
    return 'manual' in modes()


def now():
    return datetime.now(TZ)


def fail(message, conflict=False):
    raise ApiError('state_conflict' if conflict else 'validation_error', message, 409 if conflict else 400)


def array(value):
    return value if isinstance(value, list) else [value] if value else []


def scope(city, area=''):
    if not isinstance(area, str):
        fail('Choose a neighbourhood in this city.')
    item = launch_cities.find(city)
    if not item or item['code'] not in ('BLR', 'DEL', 'BOM'):
        fail('Choose Bangalore, Delhi or Mumbai.')
    if area and area not in {p['id'] for p in neighbourhood_catalog.choices(item['name'], 'booking')}:
        fail('Choose a neighbourhood in this city.')
    return item['code'] + (':' + area if area else '')


def policy(conn, city, area=''):
    key = scope(city, area)
    row = db.fetch_one(conn, 'ManualBookingRule', id=key)
    if not row and area:
        row = db.fetch_one(conn, 'ManualBookingRule', id=scope(city))
    return {'scope': row['id'] if row else scope(city), 'revision': row['revision'] if row else 0,
            'rules': json.loads(row['payload_json']) if row else json.loads(json.dumps(DEFAULTS))}


def save_rules(conn, actor, body):
    key = scope(body.get('city'), body.get('neighbourhood', ''))
    rules = body.get('rules')
    if not isinstance(rules, dict) or set(rules) != {*FIELDS, 'priorities'}:
        fail('Supply all booking rules and slot priorities.')
    if any(rules[k] not in ('required', 'optional', 'off') for k in FIELDS):
        fail('Choose Required, Optional or Off.')
    ranks = rules['priorities']
    if not isinstance(ranks, dict) or ranks.keys() != DEFAULTS['priorities'].keys() or any(type(v) is not int or not 0 <= v <= 999 for v in ranks.values()):
        fail('Every slot needs a priority from 0 to 999. Lower numbers appear first.')
    revision = body.get('revision')
    if type(revision) is not int:
        fail('Refresh the rules before saving.')
    with auth_sessions.transaction(conn):
        # Ensure a lockable row for first save, also under PostgreSQL concurrency.
        auth_sessions.sql(conn, 'INSERT INTO "ManualBookingRule" (id,revision,payload_json) VALUES (?,0,?) ON CONFLICT(id) DO NOTHING',
                          (key, json.dumps(DEFAULTS)))
        updated = auth_sessions.sql(conn, 'UPDATE "ManualBookingRule" SET revision=revision+1,payload_json=? WHERE id=? AND revision=?',
                                    (json.dumps(rules), key, revision))
        if updated.rowcount != 1:
            fail('Rules changed. Refresh before saving.', True)
        planning.save(conn, 'ManualBookingHistory', {'id': uuid.uuid4().hex, 'scope_id': key, 'revision': revision + 1,
            'payload_json': json.dumps(rules), 'created_by': actor, 'created_at': int(time.time())})


def map_url(value):
    if not isinstance(value, str) or len(value) > 1500:
        fail('Enter a Google Maps HTTPS link.')
    try:
        u = urlsplit(value)
        port = u.port
    except ValueError:
        fail('Enter a Google Maps HTTPS link.')
    allowed = u.hostname in ('maps.app.goo.gl', 'maps.google.com', 'maps.google.co.in') or (
        u.hostname in ('google.com', 'www.google.com', 'google.co.in', 'www.google.co.in') and u.path.startswith('/maps'))
    if u.scheme != 'https' or not allowed or u.username or u.password or port not in (None, 443):
        fail('Enter a Google Maps HTTPS link.')
    return value


def validate_slot(body):
    city = scope(body.get('city')).split(':')[0]
    area = body.get('neighbourhood')
    scope(city, area)
    if not area:
        fail('Choose a neighbourhood.')
    result = {'city': city, 'neighbourhood': area}
    for key, limit in (('name', 100), ('address', 300), ('notes', 300)):
        value = body.get(key, '')
        if not isinstance(value, str) or len(value.strip()) > limit or (key != 'notes' and not value.strip()):
            fail(f'Enter {key}, up to {limit} characters.')
        result[key] = value.strip()
    result['maps_url'] = map_url(body.get('maps_url'))
    for key, vocabulary in (('cuisines', CUISINES), ('diets', DIETS)):
        values = body.get(key)
        if not isinstance(values, list) or not values:
            fail(f'Choose {key}.')
        try:
            result[key] = sorted(identifiers(values, vocabulary))
        except ValueError:
            fail(f'Choose supported {key}.')
    meal = body.get('meal_slot')
    try:
        date = datetime.strptime(body.get('date', ''), '%Y-%m-%d')
    except (ValueError, TypeError):
        fail('Choose a valid date.')
    day = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')[date.weekday()]
    if (day, meal) not in calendar_dating.valid_slots():
        fail('Choose an available Friday–Sunday meal slot.')
    stamp = date.strftime('%Y-%m-%d') + 'T' + HOURS[meal]
    if datetime.fromisoformat(stamp).replace(tzinfo=TZ) <= now():
        fail('Choose a future restaurant slot.')
    result.update(date_time=stamp, day=day, meal_slot=meal)
    for key, minimum, maximum in (('estimate_minor', 1, 10000000), ('capacity', 1, 1000), ('priority', 0, 999)):
        value = body.get(key)
        if type(value) is not int or not minimum <= value <= maximum:
            fail(f'Enter a valid {key}.')
        result[key] = value
    if body.get('status') not in ('draft', 'published'):
        fail('Choose Draft or Published.')
    result['status'] = body['status']
    return result


def save_slot(conn, actor, body):
    value = validate_slot(body)
    sid = body.get('id') or uuid.uuid4().hex
    revision = body.get('revision', 0)
    if not isinstance(sid, str) or len(sid) > 64 or type(revision) is not int:
        fail('Refresh this restaurant option.')
    with auth_sessions.transaction(conn):
        old = db.fetch_one(conn, 'ManualRestaurantSlot', id=sid)
        if old and old['allocated']:
            frozen = json.loads(old['payload_json'])
            if any(value[k] != frozen[k] for k in value if k not in ('capacity', 'priority', 'status')):
                fail('This option has selections. Only capacity, priority and visibility can change.', True)
        if old:
            changed = auth_sessions.sql(conn, 'UPDATE "ManualRestaurantSlot" SET payload_json=?,capacity=?,revision=revision+1 WHERE id=? AND revision=? AND allocated<=? AND allocated=?',
                (json.dumps(value), value['capacity'], sid, revision, value['capacity'], old['allocated']))
            if changed.rowcount != 1:
                fail('Option changed or capacity is below selected tables. Refresh.', True)
        else:
            if revision:
                fail('Option no longer exists.', True)
            planning.save(conn, 'ManualRestaurantSlot', {'id': sid, 'revision': 1, 'capacity': value['capacity'], 'allocated': 0, 'payload_json': json.dumps(value)})
        planning.save(conn, 'ManualBookingHistory', {'id': uuid.uuid4().hex, 'scope_id': sid,
            'revision': revision + 1, 'payload_json': json.dumps(value), 'created_by': actor, 'created_at': int(time.time())})
    return sid


def flexible_areas(conn, active):
    """An Any match preview is one possible area, not a restaurant selection."""
    if modes()!=('suggest',):
        return None
    selections=[]
    flexible=False
    for uid in (active['user_a'],active['user_b']):
        row=db.fetch_one(conn,'User',id=uid)
        stats=db.load_json_field(row['stats_json'],{})
        prefs=db.load_json_field(row.get('preferences_json'),{})
        profile=stats.get('neighbourhoods') or []
        reach=(prefs.get('date_areas') or []) if not active.get('dates_completed') else []
        if profile==['Any'] or reach==['Any']:
            flexible=True
        # A date-specific save wins. REACH Any cannot widen concrete Stats.
        override=stats.get('date_area_selection') or {}
        selected=(override.get('places') if override and override.get('scope')==planning.availability_scope(conn,active['id'])
                  else None)
        if not selected:
            selected=(reach if reach and reach!=['Any'] else profile or reach)
        if not selected:
            return None
        selections.append((stats.get('city'),selected))
    if not flexible or all(places==['Any'] for _,places in selections):
        return None
    city=launch_cities.code(selections[0][0])
    if not city or city!=launch_cities.code(selections[1][0]):
        return []
    common=neighbourhood_catalog.date_ids(city)
    for _,places in selections:
        if places!=['Any']:
            common=common.intersection(places)
    return sorted(common)


def pair_preferences(conn, active):
    stats = [db.load_json_field(db.fetch_one(conn, 'User', id=u)['stats_json'], {}) for u in (active['user_a'], active['user_b'])]
    agreed = __import__('meeting_area').first_date(active)
    shared = flexible_areas(conn,active)
    for member in stats:
        if shared is not None:
            member.update(neighbourhoods=shared,meeting_area=None)
        elif agreed:
            member.update(neighbourhoods=[agreed], meeting_area=agreed)
        elif member.get('neighbourhoods') == ['Any']:
            member['neighbourhoods'] = (planning.date_areas_for_plan(conn, active['id'], member)
                                        or sorted(neighbourhood_catalog.date_ids(member.get('city'))))
    return stats


def suggestion_areas(conn, active):
    """Only shared bookable areas, respecting a locked first date and scoped Any."""
    import places_search
    prefs = pair_preferences(conn, active)
    city = launch_cities.code(prefs[0].get('city'))
    if not city or city != launch_cities.code(prefs[1].get('city')):
        return []
    areas = places_search.shared_areas({'preferences': prefs, 'city_code': city})
    return [{'id': p['id'], 'name': p['name']} for p in areas]


def snapshot(conn, uid, lid, pid, day, meal, *, area=None):
    active = planning.pair(conn, uid, lid)
    stats = pair_preferences(conn, active)
    cities = [launch_cities.code(s.get('city')) for s in stats]
    if not cities[0] or cities[0] != cities[1]:
        fail('Choose a shared city before arranging your date.', True)
    scope(cities[0])
    city = launch_cities.display(cities[0])
    chosen = []
    if area:
        chosen = [p for p in suggestion_areas(conn, active) if p['id'] == area]
        if not chosen:
            fail('Review your shared meeting area.', True)
        for member in stats:
            member.update(neighbourhoods=[area], meeting_area=area)
    # Keep each original answer for filtering. Display concrete preferences first.
    def combined(key):
        union = set(array(stats[0].get(key)) + array(stats[1].get(key)))
        return sorted(union - {'Any'}) or sorted(union)
    cuisines = combined('cuisine')
    if modes() == ('suggest',):
        import places_search
        bands = places_search.suggestion_bands(*stats)
        left, right = (member.get('cuisine') for member in stats)
        if left and right and cuisines != ['Any']:
            cuisines = date_alignment.shared_cuisines(left, right) or ['Multi-cuisine']
    else:
        bands = date_alignment.shared_budgets(stats[0].get('budget'), stats[1].get('budget'), city)
    payload = {'mode': 'manual', 'city': city, 'city_code': cities[0], 'currency': 'INR', 'timezone': 'Asia/Kolkata',
        'preferences': stats, 'neighbourhoods': chosen, 'cuisines': cuisines,
        'budget_bands': bands or combined('budget'),
        'budget_basis': 'per_person', 'reservation_status': 'not_requested', 'slot': {'day': day, 'meal_slot': meal}}
    # Do not retain unrelated profile fields in the booking snapshot.
    payload['preferences'] = [{k: s.get(k) for k in ('city', 'neighbourhoods', 'budget', 'diet', 'cuisine', 'meeting_area')} for s in stats]
    planning.save(conn, 'BookingSnapshot', {'id': pid, 'dateplan_id': pid, 'lockin_id': lid, 'scope_id': pid, 'payload_json': json.dumps(payload)})
    return payload


def compare(option, prefs, rules):
    try:
        offered = identifiers(option['diets'], DIETS)
        if any(not (identifiers([s.get('diet')], DIETS) - {'unrestricted'}) <= offered for s in prefs):
            return None
        cuisines = identifiers(option['cuisines'], CUISINES)
        cuisine_ok = all(bool(preferred_cuisines(array(s.get('cuisine'))) & cuisines) for s in prefs)
    except ValueError:
        return None
    amount = option['estimate_minor']
    bands = locale_defaults.budget_bands_for('Bangalore')
    band = bands[0 if amount < 80000 else 1 if amount < 200000 else 2 if amount < 450000 else 3]
    matches = {'neighbourhood': all(option['neighbourhood'] in array(s.get('neighbourhoods')) for s in prefs),
               'budget': all(date_alignment.accepts_budget(s.get('budget'), band) for s in prefs), 'cuisine': cuisine_ok}
    if any(rules[k] == 'required' and not matches[k] for k in FIELDS):
        return None
    return {k: ('not_checked' if rules[k] == 'off' else 'match' if matches[k] else 'different') for k in FIELDS}


def options(conn, prefs, stamp, meal):
    cities = [launch_cities.code(s.get('city')) for s in prefs]
    if not cities or not cities[0] or len(set(cities)) != 1:
        return []
    if datetime.fromisoformat(stamp).replace(tzinfo=TZ) <= now():
        return []
    found = []
    areas = {p['id']:p['name'] for p in neighbourhood_catalog.choices(cities[0], 'booking', conn)}
    for row in db.fetch_all(conn, 'ManualRestaurantSlot'):
        o = json.loads(row['payload_json'])
        if o['status'] != 'published' or o['city'] != cities[0] or o['date_time'] != stamp or o['meal_slot'] != meal or row['allocated'] >= row['capacity']:
            continue
        if o['neighbourhood'] not in areas or any(p.get('meeting_area') and p['meeting_area']!=o['neighbourhood'] for p in prefs):
            continue
        rule = policy(conn, o['city'], o['neighbourhood'])
        matched = compare(o, prefs, rule['rules'])
        if matched is None:
            continue
        area = areas[o['neighbourhood']]
        found.append({**o, 'quote_id': row['id'] + ':' + str(row['revision']), 'slot_id': row['id'],
            'remaining': row['capacity'] - row['allocated'], 'neighbourhood_label': area,
            'matches': matched, 'rule': rule, 'revision': row['revision']})
    return sorted(found, key=lambda o: (o['priority'], sum(v == 'different' for v in o['matches'].values()), o['name'], o['slot_id']))


def rank_slots(conn, active, items, slot_datetime):
    prefs = pair_preferences(conn, active)
    if any(launch_cities.code(s.get('city')) not in ('BLR', 'DEL', 'BOM') for s in prefs):
        return items
    ranks = policy(conn, prefs[0]['city'])['rules']['priorities']
    result = []
    for item in items:
        stamp = slot_datetime(active['week'], item['day'], item['meal_slot'])
        available = options(conn, prefs, stamp, item['meal_slot'])
        key = item['day'] + '|' + item['meal_slot']
        priority = min((o['rule']['rules']['priorities'][key] for o in available), default=ranks[key])
        result.append({**item, 'restaurant_options': len(available), 'recommended': bool(available), 'priority': priority})
    return sorted(result, key=lambda s: (not s['recommended'], s['priority'], -s['restaurant_options']))


def view(conn, uid, pid):
    from restaurant_service import owned
    active, plan = owned(conn, uid, pid)
    row = db.fetch_one(conn, 'ManualRestaurantAllocation', id=pid)
    saved = db.fetch_one(conn, 'BookingSnapshot', dateplan_id=pid)
    snap = json.loads(saved['payload_json']) if saved else {}
    compatible = snap.get('mode') == 'manual'
    date_open = plan['status'] in ('pending_signatures', 'confirmed') and active['status'] == 'active' and not db.fetch_one(conn, 'DateResolution', dateplan_id=pid)
    selected = json.loads(row['payload_json']) if row else None
    state = row['state'] if row else 'options'
    choices = options(conn, snap['preferences'], plan['datetime'], plan['meal']) if compatible and date_open and not row else []
    role = 'a' if active['user_a'] == uid else 'b'
    votes = db.load_json_field(plan.get('manual_votes_json'), {})
    available = {o['quote_id'] for o in choices[:3]}
    mine = votes.get(role)
    partner = votes.get('b' if role == 'a' else 'a')
    if mine not in available:
        mine = None
    if partner not in available:
        partner = None
    if mine or partner:
        state = 'different' if mine and partner else 'waiting'
    return {'my_approval':mine, 'partner_approval':partner, 'mode': 'manual', 'revision': row['revision'] if row else 0, 'state': state, 'selected': selected,
        'options': [{k: v for k, v in o.items() if k not in ('rule', 'capacity', 'priority', 'revision')} for o in choices[:3]],
        'date_open': bool(date_open and compatible), 'reference': row['reference'] if row else '',
        'message': ('This date needs team assistance.' if not compatible else
            'Restaurant confirmed.' if state == 'confirmed' else 'Selected. Team confirmation pending.' if row else
            'Different choices. Accept your match’s choice or pick again.' if state == 'different' else
            'Waiting for your match.' if mine else 'Your match has chosen. Review their choice.' if partner else
            'Choose one restaurant together.' if choices else 'We’re arranging options. Check back soon.')}


def select(conn, uid, pid, body):
    if body.get('action') != 'select':
        fail('Choose a restaurant option.')
    with planning.transition(conn, uid, pid=pid):
        active, plan = planning.owned_plan(conn, uid, pid)
        if db.fetch_one(conn, 'DateResolution', dateplan_id=pid):
            fail('This date has ended.', True)
        existing = db.fetch_one(conn, 'ManualRestaurantAllocation', id=pid)
        if existing:
            if json.loads(existing['payload_json'])['quote_id'] == body.get('quote_id'):
                return view(conn, uid, pid)
            fail('Your date already has a selection. Refresh to see it.', True)
        import suggest_restaurants
        if suggest_restaurants.committed(conn, pid):
            fail('You already started choosing a restaurant together. Refresh the date.', True)
        if body.get('revision') != 0:
            fail('Refresh the restaurant options.', True)
        saved = db.fetch_one(conn, 'BookingSnapshot', dateplan_id=pid)
        snap = json.loads(saved['payload_json']) if saved else {}
        if snap.get('mode') != 'manual':
            fail('This date needs team assistance.', True)
        chosen = next((o for o in options(conn, snap['preferences'], plan['datetime'], plan['meal'])[:3] if o['quote_id'] == body.get('quote_id')), None)
        if not chosen:
            fail('Option changed or taken. Refresh for available choices.', True)
        role = 'a' if uid == active['user_a'] else 'b'
        votes = db.load_json_field(plan.get('manual_votes_json'), {})
        votes[role] = chosen['quote_id']
        if votes.get('a') != votes.get('b'):
            auth_sessions.sql(conn, 'UPDATE "DatePlan" SET manual_votes_json=? WHERE id=?', (json.dumps(votes), pid))
            return view(conn, uid, pid)
        auth_sessions.sql(conn, 'UPDATE "DatePlan" SET manual_votes_json=NULL WHERE id=?', (pid,))
        # Conditional write, not a read-then-decrement: safe across different pairs.
        updated = auth_sessions.sql(conn, 'UPDATE "ManualRestaurantSlot" SET allocated=allocated+1 WHERE id=? AND revision=? AND allocated<capacity',
                                    (chosen['slot_id'], chosen['revision']))
        if updated.rowcount != 1:
            fail('This option was just taken or changed. Refresh for available choices.', True)
        planning.save(conn, 'ManualRestaurantAllocation', {'id': pid, 'slot_id': chosen['slot_id'], 'selected_by': uid,
            'state': 'selected', 'revision': 1, 'payload_json': json.dumps(chosen), 'reference': '', 'created_at': int(time.time())})
        # Do not rewrite a signed playbook; restaurant choice is a separate record.
    return view(conn, uid, pid)


def confirm_reservation(conn, actor, body):
    pid, reference = body.get('id'), body.get('reference')
    if not isinstance(reference, str) or not 1 <= len(reference.strip()) <= 100:
        fail('Enter the restaurant confirmation reference.')
    if not isinstance(pid, str) or type(body.get('revision')) is not int:
        fail('Refresh the booking queue.')
    with planning.transition(conn, pid=pid):
        plan = db.fetch_one(conn, 'DatePlan', id=pid)
        active = db.fetch_one(conn, 'LockIn', id=plan['lockin_id']) if plan else None
        if not plan or not active or active['status'] != 'active' or plan['status'] not in ('pending_signatures', 'confirmed') or db.fetch_one(conn, 'DateResolution', dateplan_id=pid):
            fail('Date closed. Contact the restaurant; allocation is retained for reconciliation.', True)
        updated = auth_sessions.sql(conn, 'UPDATE "ManualRestaurantAllocation" SET state=?,reference=?,revision=revision+1 WHERE id=? AND revision=? AND state=?',
            ('confirmed', reference.strip(), pid, body.get('revision'), 'selected'))
        if updated.rowcount != 1:
            fail('Selection changed. Refresh the booking queue.', True)
        planning.save(conn, 'ManualBookingHistory', {'id': uuid.uuid4().hex, 'scope_id': pid, 'revision': body['revision'] + 1,
            'payload_json': json.dumps({'state': 'confirmed', 'reference': reference.strip()}), 'created_by': actor, 'created_at': int(time.time())})


def report(conn):
    cities = [{**c, 'neighbourhoods': neighbourhood_catalog.choices(c['name'], 'booking')} for c in launch_cities.active() if c['code'] in ('BLR', 'DEL', 'BOM')]
    allocations = []
    for row in db.fetch_all(conn, 'ManualRestaurantAllocation'):
        plan = db.fetch_one(conn, 'DatePlan', id=row['id'])
        pair = db.fetch_one(conn, 'LockIn', id=plan['lockin_id']) if plan else None
        allocations.append({**row, 'option': json.loads(row['payload_json']), 'date_status': plan['status'] if plan else 'missing',
                            'members': [pair['user_a'], pair['user_b']] if pair else [],
                            'needs_followup': not plan or not pair or pair['status'] != 'active' or plan['status'] not in ('pending_signatures', 'confirmed') or bool(db.fetch_one(conn, 'DateResolution', dateplan_id=row['id']))})
        allocations[-1].pop('payload_json')
    allocated = {r['id'] for r in allocations}
    demand = []
    import suggest_restaurants
    allocated.update(row['id'] for row in db.fetch_all(conn, 'RestaurantSuggestion')
                     if suggest_restaurants.has_choice(json.loads(row['payload_json'])))
    for saved in db.fetch_all(conn, 'BookingSnapshot'):
        snap = json.loads(saved['payload_json'])
        if snap.get('mode') != 'manual' or saved['dateplan_id'] in allocated:
            continue
        plan = db.fetch_one(conn, 'DatePlan', id=saved['dateplan_id'])
        active = db.fetch_one(conn, 'LockIn', id=saved['lockin_id'])
        if not plan or not active or active['status'] != 'active' or plan['status'] not in ('pending_signatures', 'confirmed') or db.fetch_one(conn, 'DateResolution', dateplan_id=plan['id']):
            continue
        demand.append({'id': plan['id'], 'city': snap['city_code'], 'date_time': plan['datetime'], 'meal_slot': plan['meal'],
            'members': [active['user_a'], active['user_b']], 'preferences': snap['preferences'],
            'available_options': len(options(conn, snap['preferences'], plan['datetime'], plan['meal']))})
    import places_usage
    usage = places_usage.report(conn, now())
    return {'mode': os.getenv('DHASHU_RESTAURANT_MODE', 'disabled'), 'cities': cities, 'defaults': DEFAULTS,
        'places_attempts_today': usage['daily']['used'], 'places_usage': usage,
        'rules': [{**r, 'rules': json.loads(r['payload_json'])} for r in db.fetch_all(conn, 'ManualBookingRule')],
        'slots': [{**r, **json.loads(r['payload_json'])} for r in db.fetch_all(conn, 'ManualRestaurantSlot')],
        'allocations': allocations, 'demand': demand, 'cuisines': CUISINES, 'diets': DIETS,
        'history': sorted(db.fetch_all(conn, 'ManualBookingHistory'), key=lambda r: r['created_at'], reverse=True)[:50],
        'generated_at': int(time.time())}
