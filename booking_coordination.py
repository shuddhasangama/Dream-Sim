"""Phase 3: owned pair/date preferences and immutable phase-4 handoffs."""
import hashlib
import json

import booking_markets
import calendar_dating
import date_alignment
import db
from neighbourhood_catalog import MAX_AREAS
import planning_service as planning
from api_contract import ApiError


def plan_summary(conn, pid):
    """Call only after checking plan ownership. Excludes internal routing fields."""
    row = db.fetch_one(conn, 'BookingSnapshot', dateplan_id=pid)
    if not row:
        return None
    payload = json.loads(row['payload_json'])
    return {k: payload[k] for k in ('city', 'currency', 'timezone', 'neighbourhoods', 'cuisines',
                                    'budget_bands', 'budget_basis', 'reservation_status')}


def scope(conn, active):
    plans = db.fetch_all(conn, 'DatePlan', lockin_id=active['id'])
    cycle = len(plans) + (0 if planning.current_plan(conn, active['id']) else 1)
    return f"{active['id']}|week:{active['week']}|cycle:{cycle}"


def _id(scope_id, uid):
    return hashlib.sha256(json.dumps([scope_id, uid]).encode()).hexdigest()


def view(conn, uid, lid, *, week=None, show_offers=False):
    active = planning.pair(conn, uid, lid)
    import manual_restaurants
    if manual_restaurants.modes():
        # Manual matching uses each member's saved preferences and admin rules.
        # Do not apply the provider adapter's mandatory shared-cuisine gate.
        return None
    if not booking_markets.enabled():
        return None
    plan = planning.current_plan(conn, lid)
    frozen = db.fetch_one(conn, 'BookingSnapshot', dateplan_id=plan['id']) if plan else None
    if frozen:
        snapshot = json.loads(frozen['payload_json'])
        return {'editable': False, 'state': 'frozen', 'message': 'Preferences agreed. Restaurant booking is pending.',
                'snapshot': snapshot, 'ready': True, 'mine': [], 'neighbourhoods': [], 'scope': frozen['scope_id']}
    if plan:
        return {'editable': False, 'state': 'legacy_plan', 'message': 'This date was arranged before neighbourhood planning was enabled.',
                'ready': False, 'mine': [], 'neighbourhoods': []}
    users = [active['user_a'], active['user_b']]
    stats = [db.load_json_field(db.fetch_one(conn, 'User', id=u)['stats_json'], {}) for u in users]
    markets = [booking_markets.for_city(s.get('city')) for s in stats]
    scope_id = scope(conn, active)
    base = {'scope': scope_id, 'editable': True, 'ready': False, 'mine': [], 'neighbourhoods': [], 'revision': 0}
    if any(m is None for m in markets):
        return {**base, 'state': 'unsupported_market', 'message': 'Neighbourhood planning is not available in this city yet.'}
    if markets[0]['id'] != markets[1]['id']:
        return {**base, 'state': 'different_cities', 'message': 'You need a shared dating city before choosing a neighbourhood.'}
    market = markets[0]
    rows = [db.fetch_one(conn, 'BookingPreference', id=_id(scope_id, u)) for u in users]
    # A market change invalidates earlier choices; do not reinterpret old IDs.
    choices = [json.loads(r['places_json']) if r and r['market_id'] == market['id'] else [] for r in rows]
    agreed = __import__('meeting_area').first_date(active)
    if agreed:
        market = {**market, 'neighbourhoods':[p for p in market['neighbourhoods'] if p['id']==agreed]}
        choices = [[agreed], [agreed]]
    index = users.index(uid)
    mine = rows[index]
    valid = {p['id'] for p in market['neighbourhoods']}
    choices = [[p for p in row if p in valid] for row in choices]
    shared_places = sorted(set(choices[0]) & set(choices[1]))
    cuisines = date_alignment.shared_cuisines(stats[0].get('cuisine'), stats[1].get('cuisine'))
    budgets = date_alignment.shared_budgets(stats[0].get('budget'), stats[1].get('budget'), market['city'])
    available = [planning.slots(conn, lid, u, week) for u in users]
    slots = calendar_dating.compute_overlap(*available)
    estimate = date_alignment.lower_budget(stats[0].get('budget'), stats[1].get('budget'), market['city'])
    if show_offers and all(available) and all(choices) and date_alignment.ready_for_pair(*stats):
        offered = planning.offered_slots(conn, lid, users[1-index], week)
        if offered:
            base['offered_neighbourhoods'] = choices[1-index]
            base['offered_slots'] = [{'day': d, 'meal_slot': m}
                                     for d, m in calendar_dating.compute_overlap(offered, offered)]
    if any(len(c) > MAX_AREAS for c in choices):
        state, message = 'too_many_neighbourhoods', f'Each partner needs to choose at most {MAX_AREAS} neighbourhoods.'
    elif not choices[index]:
        state, message = 'your_preferences', 'Choose neighbourhoods you are comfortable meeting in.'
    elif not choices[1-index]:
        state, message = 'waiting_partner', 'Your neighbourhoods are saved. Waiting for your match.'
    elif not date_alignment.ready_for_pair(*stats):
        state, message = 'preferences_needed', 'Both partners need to save diet, cuisine and budget.'
    elif not estimate:
        state, message = 'preferences_needed', 'Review your food budget for this city.'
    elif not shared_places:
        state, message = 'no_neighbourhood_overlap', 'No shared neighbourhood yet. Review your choices together.'
    elif not available[index]:
        state, message = 'your_slots', 'Choose and save your weekend times below.'
    elif not available[1-index]:
        state, message = 'waiting_slots', 'Your times are saved. You can still edit them.'
    elif not slots:
        state, message = 'no_slot_overlap', 'Select a time that works for both of you.'
    else:
        state, message = 'ready', 'Your times and areas overlap. Choose a plan together.'
    return {**base, 'market': {k: market[k] for k in ('id', 'country', 'city', 'currency', 'timezone')},
            'neighbourhoods': [{'id': p['id'], 'name': p['name']} for p in market['neighbourhoods']],
            'mine': choices[index], 'revision': mine['revision'] if mine else 0,
            'shared_neighbourhoods': shared_places, 'shared_cuisines': cuisines, 'shared_budgets': budgets,
            'suggested_budget': None if budgets else estimate,
            'state': state, 'message': message, 'ready': state == 'ready'}


def update(conn, uid, lid, body):
    with planning.transition(conn, uid, lid=lid):
        current = view(conn, uid, lid)
        if current is None:
            raise ApiError('not_found', 'Neighbourhood planning is not enabled.', 404)
        if not current['editable']:
            raise ApiError('state_conflict', 'Preferences are frozen for this date.', 409)
        if not current.get('market'):
            raise ApiError('market_unavailable', current['message'], 409)
        if body.get('scope') != current['scope'] or type(body.get('revision')) is not int or body['revision'] != current['revision']:
            raise ApiError('state_conflict', 'Refresh the calendar before saving.', 409)
        chosen = body.get('neighbourhoods')
        valid = {p['id'] for p in current['neighbourhoods']}
        if not isinstance(chosen, list) or not 1 <= len(chosen) <= MAX_AREAS or any(not isinstance(p, str) or p not in valid for p in chosen) or len(set(chosen)) != len(chosen):
            raise ApiError('validation_error', f'Choose 1 to {MAX_AREAS} listed neighbourhoods.')
        if sorted(chosen) == sorted(current['mine']):
            return
        planning.clear_proposal(conn, lid)
        planning.save(conn, 'BookingPreference', {'id': _id(current['scope'], uid), 'scope_id': current['scope'],
            'lockin_id': lid, 'user_id': uid, 'market_id': current['market']['id'],
            'places_json': json.dumps(sorted(chosen)), 'revision': current['revision'] + 1})


def validate_choice(conn, uid, lid, week, area, accept_offer):
    current = view(conn, uid, lid, week=week, show_offers=accept_offer)
    if current is None:
        import manual_restaurants
        if manual_restaurants.modes() == ('suggest',):
            areas = manual_restaurants.suggestion_areas(conn, planning.pair(conn, uid, lid))
            if not areas or (area and area not in {p['id'] for p in areas}):
                raise ApiError('state_conflict', 'Choose a shared date area before confirming.', 409)
            return None
        if area or accept_offer:
            raise ApiError('state_conflict', 'Refresh your calendar before choosing an area.', 409)
        return None
    if accept_offer:
        if (area not in current.get('offered_neighbourhoods', []) or
                current['state'] not in ('ready', 'no_slot_overlap', 'no_neighbourhood_overlap')):
            raise ApiError('state_conflict', 'This area is no longer offered. Refresh the calendar.', 409)
    elif not current['ready'] or (area and area not in current['shared_neighbourhoods']):
        raise ApiError('booking_preferences_required', current['message'], 409)
    return current


def freeze(conn, uid, lid, pid, day, meal, *, week=None, area=None, accept_offer=False):
    """Called inside the date-confirmation transaction, before saving DatePlan."""
    import manual_restaurants
    current = validate_choice(conn, uid, lid, week, area, accept_offer)
    if current is None:
        if manual_restaurants.modes():
            return manual_restaurants.snapshot(conn, uid, lid, pid, day, meal, area=area)
        return None
    places = [area] if area else current['shared_neighbourhoods']
    bands = current['shared_budgets'] or [current['suggested_budget']]
    market = next(m for m in booking_markets.markets() if m['id'] == current['market']['id'])
    active = planning.pair(conn, uid, lid)
    diets = [db.load_json_field(db.fetch_one(conn, 'User', id=u)['stats_json'], {}).get('diet')
             for u in (active['user_a'], active['user_b'])]
    payload = {**current['market'], 'lockin_id': lid, 'scope': current['scope'],
        'currency_exponent': market.get('currency_exponent', 2),
        'neighbourhoods': [p for p in market['neighbourhoods'] if p['id'] in places],
        'cuisines': current['shared_cuisines'] or ['Multi-cuisine'], 'budget_bands': bands,
        'budget_per_person_minor': market['budget_ranges_minor'][bands[0]],
        'additional_budget_ranges_minor': [market['budget_ranges_minor'][b] for b in bands[1:]],
        'dietary_requirements': sorted(set(diets)), 'budget_basis': 'per_person',
        'slot': {'day': day, 'meal_slot': meal}, 'provider_routes': market['providers']}
    payload = booking_markets.search_request(payload, pid)
    planning.save(conn, 'BookingSnapshot', {'id': pid, 'dateplan_id': pid, 'lockin_id': lid,
        'scope_id': current['scope'], 'payload_json': json.dumps(payload)})
    return payload
