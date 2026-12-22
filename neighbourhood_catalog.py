"""One directory. The shipped defaults bootstrap each city until its first owner edit."""
import functools
import hashlib
import json
import math
import re
import time
from pathlib import Path

from flask import g, has_app_context
import auth_sessions
import db
import launch_cities
from api_contract import ApiError

PREFIX = 'neighbourhoods.'
MAX_AREAS = 5  # Profile and date planning. REACH accepts any number of bookable areas.
CHANNELS = ('active', 'signup', 'reach', 'waitlist', 'booking')
ZONES = ('Central', 'East', 'North', 'South', 'South East', 'West')
DISPLAY = ('id', 'name', 'zone', 'landmark')


@functools.lru_cache(maxsize=1)
def defaults():
    source = json.loads(Path(__file__).with_name('launch_neighbourhoods.json').read_text(encoding='utf8'))
    return {launch_cities.code(city): [
        dict({'active': True, 'signup': True, 'reach': True, 'booking': True,
              'waitlist': city == 'Bangalore', 'zone': '', 'landmark': '', 'lat': None, 'lon': None}, **p)
        for p in places] for city, places in source.items()}


def directory(conn=None):
    # Never put a mutable process cache between the admin service and app workers.
    if conn is None and has_app_context():
        conn = g.get('db') or g.get('admin_db')
    if conn is None:
        return defaults()
    if has_app_context() and g.get('_areas_connection') is conn:
        return g._areas
    result = defaults().copy()
    rows = auth_sessions.sql(conn, 'SELECT key, value FROM "AppSetting" WHERE key LIKE ?', (PREFIX+'%',))
    for row in rows.fetchall():
        result[row['key'][len(PREFIX):]] = json.loads(row['value'])
    if has_app_context():
        g._areas_connection, g._areas = conn, result
    return result


def choices(city, channel='signup', conn=None):
    code = launch_cities.code(city)
    fields = DISPLAY + (('lat', 'lon') if channel == 'booking' else ())
    return [{k: p[k] for k in fields} for p in directory(conn).get(code, [])
            if p['active'] and p[channel]]


def enabled_ids(city, channel):
    # Matching may compare the same city many times within a single request.
    code = launch_cities.code(city)
    records = directory().get(code, [])
    cache = g.setdefault('_area_ids', {}) if has_app_context() else {}
    key = (code, channel, id(records))
    if key not in cache:
        cache[key] = frozenset(p['id'] for p in records if p['active'] and p[channel])
    return cache[key]


def date_ids(city):
    return enabled_ids(city, 'booking') & enabled_ids(city, 'reach')


def date_choices(city, channel='reach'):
    valid = date_ids(city)
    return [p for p in choices(city, channel) if p['id'] in valid]


def validate_reach(city, values):
    enabled = date_ids(city)
    if values == ['Any'] and enabled:
        return values
    if (not isinstance(values, list) or not values or len(values) > len(enabled)
            or any(not isinstance(v, str) or v not in enabled for v in values)
            or len(set(values)) != len(values)):
        raise ApiError('validation_error', 'Choose available date areas or Any.')
    return values


def catalogue():
    return {city['name']: choices(city['code']) for city in launch_cities.CITIES}


def labels(city):
    # Keep historical names even when an area is no longer offered.
    return {p['id']: p['name'] for p in directory().get(launch_cities.code(city), [])}


def validate(city, values, channel='signup'):
    allowed = {p['id'] for p in choices(city, channel)}
    if channel == 'signup' and values == ['Any'] and allowed:
        return values
    if (not isinstance(values, list) or len(values) > MAX_AREAS or
            any(not isinstance(v, str) or v not in allowed for v in values) or len(set(values)) != len(values)):
        raise ApiError('validation_error', f'Choose up to {MAX_AREAS} listed neighbourhoods in your city.')
    return values


def for_market(market, channel, conn=None):
    code = market.pop('catalogue_city', None)
    if not code:
        code = launch_cities.code(market.get('city'))
    if code:
        if not launch_cities.find(code):
            raise ValueError('Unknown catalogue city')
        market['neighbourhoods'] = choices(code, channel, conn)
    else:
        market.setdefault('neighbourhoods', [])
    return market


def admin_view(code, conn):
    areas = directory(conn)[code]
    revision = hashlib.sha256(json.dumps(areas, sort_keys=True).encode()).hexdigest()
    return dict(areas=areas, revision=revision, zones=ZONES)


def save(conn, actor, code, body):
    import guru_admin
    if not isinstance(body, dict) or set(body) != {'area', 'revision'}:
        raise ValueError('Send one area and its catalogue revision.')
    area = body['area']
    if not isinstance(area, dict) or set(area) != set(DISPLAY + CHANNELS + ('lat', 'lon')):
        raise ValueError('Complete the neighbourhood form.')
    if any(type(area[k]) is not bool for k in CHANNELS):
        raise ValueError('Choose the availability switches.')
    if any(not isinstance(area[k], str) for k in DISPLAY):
        raise ValueError('Provide a name, zone and optional landmarks.')
    area = {k: ' '.join(v.split()) if isinstance(v, str) else v for k, v in area.items()}
    if not 1 <= len(area['name']) <= 80 or len(area['landmark']) > 150 or area['zone'] not in (*ZONES, ''):
        raise ValueError('Check the name, zone and landmarks.')
    for key, limit in [('lat', 90), ('lon', 180)]:
        v = area[key]
        if area['id'] and area['lat'] is None and area['lon'] is None:
            continue
        if type(v) not in (int, float) or not -limit <= v <= limit or not math.isfinite(v):
            raise ValueError('Enter a valid latitude and longitude.')
    with auth_sessions.transaction(conn):
        db.advisory_lock(conn, PREFIX+code)
        g.pop('_areas_connection', None)
        g.pop('_area_ids', None)
        current = admin_view(code, conn)
        if current['revision'] != body['revision']:
            raise ApiError('state_conflict', 'The catalogue changed. Reopen the city and try again.', 409)
        areas = current['areas'].copy()
        index = {x['id']: i for i, x in enumerate(areas)}
        if area['id'] and area['id'] not in index:
            raise ValueError('Unknown neighbourhood.')
        if area['id'] and area['lat'] is None and areas[index[area['id']]]['lat'] is not None:
            raise ValueError('Enter a valid latitude and longitude.')
        if any(p['id'] != area['id'] and p['name'].casefold() == area['name'].casefold() for p in areas):
            raise ValueError('This neighbourhood already exists.')
        if not area['id']:
            area['id'] = re.sub('[^a-z0-9]+', '-', area['name'].lower()).strip('-')
            if not area['id'] or area['id'] in index:
                raise ValueError('Choose a unique name containing letters or numbers.')
            areas.append(area)
        else:
            areas[index[area['id']]] = area
        guru_admin._write_setting(conn, PREFIX+code, json.dumps(areas), actor,
                                  'Updated neighbourhood '+area['id'], int(time.time()))
        from admin_dashboard import security
        security.audit(conn, actor, 'neighbourhood_update', code)
    g.pop('_areas_connection', None)
    return admin_view(code, conn)
