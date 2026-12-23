"""Pair-scoped suggestions. No reservations, payments or stored Google content beyond IDs."""
import json
import os
import time

from flask import g, jsonify, request

import places_usage
from places_usage import daily_limit
import db
import manual_restaurants as manual
import member_crypto
import places_search as places
import planning_service as planning
from api_contract import ApiError, json_object

COOLDOWN = 600
DETAIL_LEASE = 20  # longer than one Places detail request including its retry


def coordinated():
    return manual.modes() == ('suggest',)


def enabled():
    return 'suggest' in manual.modes()


def details_enabled():
    return (os.getenv('DHASHU_PLACES_DETAILS') == 'pro' and bool(places.tier())
            and bool(os.getenv('GOOGLE_PLACES_API_KEY', '').strip()) and daily_limit() > 0)


def charge(conn, kind='search'):
    places_usage.charge(conn, manual.now(), kind)


def failure(conn, exc):
    code = str(exc)
    if code in ('daily_limit', 'monthly_limit'):
        kind = 'blocked'
    elif code in ('no_shared_area', 'invalid_budget', 'configuration') or isinstance(exc, ValueError):
        kind = 'invalid_input'
    else:
        kind = 'provider_error'
    places_usage.record(conn, manual.now(), kind)
    return code if kind == 'blocked' else kind


def branch_link(place):
    return places.maps_url('Place ID ' + place, place)


def agreement_venue(conn, plan):
    """Read only a mutual choice. Do not copy live Google fields into the document."""
    data = load(conn, plan['id'])
    place = data.get('selected')
    if not place or data['state'] not in ('chosen', 'booked'):
        return None
    saved = db.fetch_one(conn, 'BookingSnapshot', dateplan_id=plan['id'])
    snap = json.loads(saved['payload_json']) if saved else {}
    when = places.local_time(plan['datetime'], snap.get('timezone') or 'Asia/Kolkata')
    area = ', '.join(p['name'] for p in snap.get('neighbourhoods', []) if isinstance(p, dict) and p.get('name'))
    location = ', '.join(filter(None, [area, snap.get('city')]))
    return f"{when:%a %d %b %Y, %I:%M %p %Z} · {plan['meal']} · {location}. Google Place ID {place}. Google Maps {branch_link(place)}"


def load(conn, pid):
    row = db.fetch_one(conn, 'RestaurantSuggestion', id=pid)
    if not row:
        return {'revision': 0, 'searched_at': 0, 'state': 'ready', 'ids': [], 'votes': {}}
    return {**json.loads(row['payload_json']), 'revision': row['revision'], 'searched_at': row['searched_at']}


def save(conn, pid, data):
    planning.save(conn, 'RestaurantSuggestion', {
        'id': pid, 'revision': data['revision'], 'searched_at': data['searched_at'],
        'payload_json': json.dumps({k: v for k, v in data.items() if k not in ('revision', 'searched_at')})})


def has_choice(data):
    return bool(data.get('votes')) or data['state'] in ('chosen', 'booked')


def committed(conn, pid):
    return has_choice(load(conn, pid))


def suggestion_snapshot(snap):
    """Read existing simulator plans without rewriting their agreed preferences."""
    if snap.get('mode') == 'manual':
        return snap
    if not (snap.get('schema_version') == 1 and snap.get('neighbourhoods') and snap.get('budget_bands')):
        return None
    import launch_cities
    common = {'neighbourhoods':[p['id'] for p in snap['neighbourhoods']],
              'budget':snap['budget_bands'], 'cuisine':snap.get('cuisines') or ['Any']}
    diets = list(snap.get('dietary_requirements') or ['Everything'])
    return {**snap, 'mode':'manual', 'combined_preferences':True, 'city_code':launch_cities.code(snap['city']),
            'preferences':[{**common, 'diet':diet} for diet in (diets + diets)[:2]]}


def context(conn, uid, pid):
    pair, plan = planning.owned_plan(conn, uid, pid)
    saved = db.fetch_one(conn, 'BookingSnapshot', dateplan_id=pid)
    snap = suggestion_snapshot(json.loads(saved['payload_json'])) if saved else None
    if (not snap or pair['status'] != 'active' or plan['status'] not in ('pending_signatures', 'confirmed')
            or db.fetch_one(conn, 'DateResolution', dateplan_id=pid)):
        manual.fail('Suggestions are unavailable for this date.', True)
    when = places.local_time(plan['datetime'], snap['timezone'])
    if when <= manual.now() or db.fetch_one(conn, 'ManualRestaurantAllocation', id=pid):
        manual.fail('Refresh your date plan.', True)
    data = load(conn, pid)
    if manual.enabled() and not has_choice(data) and manual.options(conn, snap['preferences'], plan['datetime'], plan['meal']):
        manual.fail('A table is available. Refresh to see it.', True)
    return data, snap, when, 'a' if uid == pair['user_a'] else 'b'


def view(data, snap, role, cards=()):
    state = data['state']
    remaining = max(0, data['searched_at'] + COOLDOWN - int(time.time()))
    if state == 'searching' and not remaining:
        state = 'unavailable'
    selected = data.get('selected')
    review = None
    if state == 'empty' and not snap.get('combined_preferences'):
        mine = snap['preferences'][0 if role == 'a' else 1]
        review = {key: mine.get(key) for key in ('cuisine', 'budget', 'diet')}
    fresh = {c['place_id']: c for c in cards}
    def option(pid):
        last = data.get('lookups', {}).get(role, {}).get(pid, 0)
        return {'can_load': details_enabled() and (coordinated() or last + COOLDOWN <= int(time.time())),
                'place_id': pid, 'number': data['ids'].index(pid) + 1,
                'maps_url': branch_link(pid), **fresh.get(pid, {})}
    return {'mode': 'suggest', 'state': state, 'revision': data['revision'],
            'partner_choice': data['votes'].get('b' if role == 'a' else 'a'),
            'areas': [p['name'] for p in places.shared_areas(snap)],
            'my_choice': data['votes'].get(role), 'selected': option(selected) if selected else None,
            'options': [] if selected else [option(pid) for pid in data['ids']],
            'note': member_crypto.open_quiet(data.get('note', ''), ''), 'tier': data.get('tier', places.tier()),
            'maps_url': '', 'retry_after': remaining, 'my_date_preferences': review,
            'relaxed_filters': data.get('relaxed_filters', []),
            'details_unavailable': bool(coordinated() and data['ids'] and not fresh and not details_enabled()),
            'unavailable_reason': data.get('unavailable_reason'),
            'can_search': bool(not (coordinated() and data['ids']) and not remaining and not has_choice(data) and places.tier()
                               and os.getenv('GOOGLE_PLACES_API_KEY', '').strip() and daily_limit())}


def for_client(conn, uid, pid):
    """Preserve allocated tables, then prefer admin stock until the first vote."""
    prior = manual.view(conn, uid, pid)
    if prior['selected']:
        return prior
    if manual.enabled() and prior['options'] and not committed(conn, pid):
        return prior
    try:
        data, snap, _, role = context(conn, uid, pid)
    except ApiError as exc:
        if exc.status == 409:
            return None
        raise
    return view(data, snap, role)


def check_revision(data, body):
    if type(body['revision']) is not int or body['revision'] != data['revision']:
        manual.fail('Your options changed. Refresh the date plan.', True)


def search(conn, uid, pid, body, *, automatic=False):
    # Claim before I/O. Network calls never hold the couple or quota locks.
    with planning.transition(conn, uid, pid=pid):
        data, snap, when, role = context(conn, uid, pid)
        # The second phone may request the same search while the first
        # is in flight. Return the pair's current list, including any votes.
        if (coordinated() and type(body['revision']) is int and 0 <= body['revision'] < data['revision']
                and (data['state'] == 'searching' or data['ids'] or body['revision'] == 0)):
            return view(data, snap, role)
        check_revision(data, body)
        if coordinated() and data['ids']:
            return view(data, snap, role)
        if has_choice(data):
            manual.fail('Finish choosing from your shared list.', True)
        now = int(time.time())
        if now < data['searched_at'] + COOLDOWN:
            raise ApiError('rate_limited', 'A search was already made. Refresh your shared list.', 429)
        level = places.tier()
        version = data['revision'] + 1
        data = {'revision': version, 'searched_at': now, 'state': 'searching',
                'tier': level, 'ids': [], 'votes': {}}
        save(conn, pid, data)
    cards = []
    relaxed = []
    reason = None
    try:
        areas = [a for a in places.shared_areas(snap) if a['lat'] is not None and a['lon'] is not None]
        if not areas:
            raise places.Unavailable('no_shared_area')
        queries, budgets = places.queries(snap)
        if not budgets:
            raise places.Unavailable('invalid_budget')
        deadline = time.monotonic() + 12
        cards, relaxed = places.date_options(queries, level, lambda: charge(conn), deadline, areas, when, budgets)
        state = 'options' if cards else 'empty'
        if not cards:
            places_usage.record(conn, manual.now(), 'empty')
    except (places.Unavailable, ValueError) as exc:
        reason = failure(conn, exc)
        state = 'unavailable'
    with planning.transition(conn, uid, pid=pid):
        data, snap, _, role = context(conn, uid, pid)
        if data['revision'] != version or data['state'] != 'searching':
            manual.fail('Refresh your shared list.', True)
        data.update(state=state, unavailable_reason=reason, ids=[c['place_id'] for c in cards])
        if relaxed:
            # Store only the rules we changed, never the provider's ratings or addresses.
            data['relaxed_filters'] = relaxed
        if coordinated():
            data['list_revision'] = version
            # The mobile calendar navigates away after confirmation. Only
            # explicit in-plan searches render the search response directly.
            data['displayed'] = {} if automatic else {role: data['ids'][:]}
        save(conn, pid, data)
        return view(data, snap, role, cards)


def decide(conn, uid, pid, body, action):
    with planning.transition(conn, uid, pid=pid):
        data, snap, _, role = context(conn, uid, pid)
        check_revision(data, body)
        if action == 'choose':
            if data['state'] not in ('options', 'different', 'waiting'):
                manual.fail('Refresh your shared list.', True)
            place = body['place_id']
            if place not in data['ids']:
                manual.fail('Choose a restaurant from this list.')
            # A revision denotes a round. Both screens may submit the same revision.
            votes = data['votes']
            if votes.get(role) == place:
                return view(data, snap, role)
            if coordinated() and place not in data.get('displayed', {}).get(role, []):
                manual.fail('Load the restaurant name and address before choosing it.', True)
            votes[role] = place
            if len(votes) == 1:
                data['state'] = 'waiting'
            else:
                data['revision'] += 1
                if votes['a'] == votes['b']:
                    data.update(state='chosen', selected=place)
                else:
                    data.update(state='different')
        else:
            if data['state'] != 'chosen':
                manual.fail('Both of you must choose the same restaurant first.', True)
            note = body.get('note', '')
            if (not isinstance(note, str) or len(note) > 160 or member_crypto.is_sealed(note.strip())
                    or any(ord(c) < 32 for c in note)):
                manual.fail('Use a single line of up to 160 characters.')
            data.update(state='booked', note=member_crypto.seal(note.strip()), revision=data['revision'] + 1)
        save(conn, pid, data)
        return view(data, snap, role)


def current_place(data, body):
    # Votes change the revision without replacing the list. A read for a
    # still-visible place remains safe. Writes always require an exact revision.
    rev = body['revision']
    if not (coordinated() and type(rev) is int
            and data.get('list_revision', 1) <= rev <= data['revision']):
        check_revision(data, body)
    place = body['place_id']
    if place not in data['ids'] or (data.get('selected') and place != data['selected']):
        manual.fail('Choose a restaurant from this list.')


def lookup(conn, uid, pid, body):
    if not details_enabled():
        raise ApiError('not_found', 'Restaurant details are off.', 404)
    place = body['place_id']
    with planning.transition(conn, uid, pid=pid):
        data, _, _, role = context(conn, uid, pid)
        current_place(data, body)
        # A full screen reload discards display data. Deduplicate concurrent
        # lookups only, so returning from signing can fetch the name again.
        live = coordinated()
        key = 'loading' if live else 'lookups'
        times = data.setdefault(key, {}).setdefault(role, {})
        now = time.time()
        if now < times.get(place, 0) + (DETAIL_LEASE if live else COOLDOWN):
            raise ApiError('rate_limited', 'Open Google Maps to see this restaurant.', 429)
        times[place] = now
        save(conn, pid, data)
    reason = None
    try:
        cards = [places.details(place, lambda: charge(conn, 'details'))]
    except places.Unavailable as exc:
        reason = failure(conn, exc)
        cards = []
    with planning.transition(conn, uid, pid=pid):
        data, snap, _, role = context(conn, uid, pid)
        if live:
            times = data.get(key, {}).get(role, {})
            if times.get(place) != now:
                return view(data, snap, role)
            del times[place]
            # A vote may have locked a different place during the network call.
            # Return the current selection without attaching the obsolete card.
            if data.get('selected') and data['selected'] != place:
                cards = []
            shown = data.setdefault('displayed', {}).setdefault(role, [])
            if cards and place not in shown:
                shown.append(place)
            elif not cards and place in shown:
                shown.remove(place)
            save(conn, pid, data)
        else:
            check_revision(data, body)
        result = view(data, snap, role, cards)
        result['details_unavailable'] = not cards
        result['details_reason'] = reason
        return result


def register(api, get_db):
    def member():
        if not enabled():
            raise ApiError('not_found', 'Restaurant suggestions are off.', 404)
        if request.headers.get('X-DhaShu-Booking-Version') != '2':
            raise ApiError('update_required', 'Update DhaShu to see suggestions.', 426)
        return g.api_user['user_id']

    @api.post('/date-plans/<pid>/restaurant/suggestions/search')
    def suggestion_search(pid):
        uid = member()
        body = json_object(required={'revision'})
        response = jsonify(search(get_db(), uid, pid, body))
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @api.post('/date-plans/<pid>/restaurant/suggestions/details')
    def suggestion_details(pid):
        uid = member()
        body = json_object(required={'revision', 'place_id'})
        response = jsonify(lookup(get_db(), uid, pid, body))
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @api.post('/date-plans/<pid>/restaurant/suggestions/choose')
    def suggestion_choose(pid):
        uid = member()
        body = json_object(required={'revision', 'place_id'})
        return jsonify(decide(get_db(), uid, pid, body, 'choose'))

    @api.post('/date-plans/<pid>/restaurant/suggestions/booked')
    def suggestion_booked(pid):
        uid = member()
        body = json_object(required={'revision'}, optional={'note'})
        return jsonify(decide(get_db(), uid, pid, body, 'booked'))
