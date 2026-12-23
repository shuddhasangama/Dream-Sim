"""Google Text Search (New). Return display data only for the current request."""
import http.client
import json
import math
import os
import time
from datetime import datetime
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import locale_defaults
import neighbourhood_catalog
from restaurant_preferences import DIETS, identifiers, preferred_cuisines
from date_alignment import accepts_budget

PRO_MASK = 'places.id,places.displayName,places.formattedAddress,places.businessStatus,places.attributions,places.location'
DETAILS_MASK = 'id,displayName,formattedAddress,businessStatus,attributions'
ENTERPRISE_MASK = PRO_MASK + ',places.rating,places.userRatingCount,places.regularOpeningHours,places.priceRange'
BANDS = locale_defaults.budget_bands_for('Bangalore')
BOUNDS = [(0, 800), (800, 2000), (2000, 4500), (4500, float('inf'))]
RADIUS_KM = 3
WIDE_RADIUS_KM = 5


class Unavailable(Exception):
    """Deliberately excludes provider bodies, credentials and query strings."""


def tier():
    value = os.getenv('DHASHU_PLACES_TIER', '').strip().lower()
    return value if value in ('pro', 'enterprise') else None


def maps_url(query, place_id=None):
    params = {'api': 1, 'query': query}
    if place_id:
        params['query_place_id'] = place_id
    return 'https://www.google.com/maps/search/?' + urlencode(params)


def shared_areas(snap):
    def accepted(member):
        selected = member.get('neighbourhoods') or []
        if isinstance(selected, str):
            selected = [selected]
        return neighbourhood_catalog.date_ids(snap['city_code']) if selected == ['Any'] else set(selected)
    a, b = snap['preferences']
    shared = accepted(a) & accepted(b)
    return [p for p in neighbourhood_catalog.choices(snap['city_code'], 'booking') if p['id'] in shared]


def search_rectangle(areas, radius_km=RADIUS_KM):
    """Enclose the shared circles. Reject corners and gaps in near_area."""
    angle = radius_km / 6371  # same Earth radius as restaurant_provider.distance_km
    lat_pad = math.degrees(angle)
    south = min(a['lat'] for a in areas) - lat_pad
    north = max(a['lat'] for a in areas) + lat_pad
    # Use the largest longitude span across the shared neighbourhoods.
    if south <= -90 or north >= 90:
        west, east = -180, 180
    else:
        latitude = max(abs(a['lat']) for a in areas)
        lon_pad = math.degrees(math.asin(math.sin(angle) / math.cos(math.radians(latitude))))
        west = min(a['lon'] for a in areas) - lon_pad
        east = max(a['lon'] for a in areas) + lon_pad
        if west < -180 or east > 180:
            west, east = -180, 180
    return {'low': {'latitude': max(-90, south), 'longitude': west},
            'high': {'latitude': min(90, north), 'longitude': east}}


def near_area(place, areas, radius_km=RADIUS_KM):
    """Check actual distance from at least one shared centre."""
    from restaurant_provider import distance_km
    loc = place.get('location') if isinstance(place, dict) else None
    if not isinstance(loc, dict) or any(type(loc.get(k)) not in (int, float) for k in ('latitude','longitude')):
        return False
    if not (-90 <= loc['latitude'] <= 90 and -180 <= loc['longitude'] <= 180):
        return False
    point = {'lat': loc['latitude'], 'lon': loc['longitude']}
    return any(distance_km(p, point) <= radius_km for p in areas)


def suggestion_bands(a, b):
    """Keep shared bands. For disjoint choices use the lowest valid pick, in price order."""
    left, right = ([band for band in BANDS if accepts_budget(p.get('budget'), band)] for p in (a, b))
    if not left or not right:
        return []
    shared = [band for band in left if band in right]
    return shared or [min((left[0], right[0]), key=BANDS.index)]


def preferences(snap):
    def values(s, field):
        v = s.get(field)
        return v if isinstance(v, list) else [v] if v else []

    a, b = snap['preferences']
    local = [p['name'] for p in shared_areas(snap)]
    # Recompute from the saved answers also for dates frozen before the fallback existed.
    budgets = [BANDS.index(band) for band in suggestion_bands(a, b)]
    food = [values(p, 'cuisine') for p in (a, b) if values(p, 'cuisine') != ['Any']]
    # Older frozen plans may already use the combined label instead of individual picks.
    choices = [{'multi-cuisine'} if v == ['Multi-cuisine'] else preferred_cuisines(v) for v in food]
    cuisines = set.intersection(*choices) if choices else set()
    if len(food) == 2 and all(food) and not cuisines:
        cuisines = {'multi-cuisine'}
    diets = identifiers([p.get('diet') for p in (a, b)], DIETS) - {'unrestricted'}
    return local, budgets, sorted(cuisines), sorted(diets)


def queries(snap):
    areas, budgets, cuisines, diets = preferences(snap)
    # Enterprise checks ranges in shortlist. Never spell out "Any" as a list
    # of prices. Pro has no priceRange, so retain its specific budget hints.
    price = ''
    if tier() == 'pro' and len(budgets) < len(BANDS):
        price = ' or '.join(BANDS[i].split(' · ')[-1] for i in budgets)
    def build(food, neighbourhoods):
        words = ' '.join(diets + food + ['restaurants']).replace('_', ' ')
        where = ', '.join([' or '.join(neighbourhoods), snap['city'], 'India']).lstrip(', ')
        return f'{words} in {where}' + (f', INR {price} per person' if price else '')
    # Relax cuisine, never the couple's meeting area.
    return list(dict.fromkeys([build(cuisines, areas), build([], areas)])), budgets


def search_text(query, level, charge, deadline, size=20, *, areas=None, wide=False):
    key = os.getenv('GOOGLE_PLACES_API_KEY', '').strip()
    if not key or level not in ('pro', 'enterprise'):
        raise Unavailable('configuration')
    # Google rounds up to half stars. Check the exact 3.8 floor locally.
    params = {'textQuery': query, 'pageSize': size, 'minRating': 3.5 if wide else 4.0,
              'includedType': 'restaurant', 'strictTypeFiltering': True,
              'regionCode': 'IN', 'languageCode': 'en'}
    if areas is not None:
        params['locationRestriction'] = {'rectangle': search_rectangle(areas, WIDE_RADIUS_KM if wide else RADIUS_KM)}
    body = json.dumps(params)
    mask = PRO_MASK if level == 'pro' else ENTERPRISE_MASK
    payload = _request('POST', '/v1/places:searchText', body, mask, key, charge, deadline)
    if not isinstance(payload.get('places', []), list):
        raise Unavailable('format')
    return payload.get('places', [])


def details(place_id, charge):
    key = os.getenv('GOOGLE_PLACES_API_KEY', '').strip()
    if not key or place_id in ('.', '..'):
        raise Unavailable('configuration')
    payload = _request('GET', '/v1/places/' + quote(place_id, safe=''), None, DETAILS_MASK,
                       key, charge, time.monotonic() + 11)
    if payload.get('id') != place_id:
        raise Unavailable('format')
    cards = shortlist([payload], 'pro', None, [])
    if not cards:
        raise Unavailable('place_unavailable')
    return cards[0]


def _request(method, path, body, mask, key, charge, deadline):
    headers = {'Content-Type': 'application/json', 'X-Goog-Api-Key': key, 'X-Goog-FieldMask': mask}
    for attempt in range(2):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Unavailable('timeout')
        charge()  # every actual attempt counts, including server-error retries
        client = http.client.HTTPSConnection('places.googleapis.com', timeout=min(5, remaining))
        try:
            client.request(method, path, body, headers)
            response = client.getresponse()
            if 500 <= response.status < 600 and not attempt:
                continue
            if response.status != 200:
                raise Unavailable('http_' + str(response.status))
            payload = json.loads(response.read(1048576))
            if not isinstance(payload, dict):
                raise Unavailable('format')
            return payload
        except (OSError, http.client.HTTPException, ValueError):
            raise Unavailable('transport') from None
        finally:
            client.close()


def local_time(plan_time, zone):
    dt = datetime.fromisoformat(plan_time)
    tz = ZoneInfo(zone)
    return dt.astimezone(tz) if dt.tzinfo else dt.replace(tzinfo=tz)


def open_at(hours, when):
    """Google uses Sunday=0. Closing time is exclusive, including week wrap."""
    def minute(point):
        d, h, m = point['day'], point.get('hour', 0), point.get('minute', 0)
        if any(type(v) is not int for v in (d, h, m)) or not (0 <= d < 7 and 0 <= h < 24 and 0 <= m < 60):
            raise ValueError
        return d * 1440 + h * 60 + m

    target = ((when.weekday() + 1) % 7) * 1440 + when.hour * 60 + when.minute
    periods = hours.get('periods') if isinstance(hours, dict) else None
    if not isinstance(periods, list):
        return False
    for period in periods:
        try:
            start = minute(period['open'])
            if 'close' not in period:
                if start == 0 and len(periods) == 1:
                    return True
                continue
            end = minute(period['close'])
            if (target - start) % 10080 < (end - start) % 10080:
                return True
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return False


def price_match(price, budgets):
    """None means unavailable. Google gives a range, not an exact meal price."""
    def amount(money):
        if money['currencyCode'] != 'INR':
            raise ValueError
        return int(money.get('units', 0)) + int(money.get('nanos', 0)) / 1e9
    try:
        low = amount(price['startPrice'])
        high = amount(price['endPrice']) if price.get('endPrice') else float('inf')
        if low < 0 or low > high:
            return None
        return any(low < BOUNDS[i][1] and high >= BOUNDS[i][0] for i in budgets)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def shortlist(places, level, when, budgets, *, min_rating=4, min_reviews=50):
    result = {}
    for p in places:
        if not isinstance(p, dict) or p.get('businessStatus') != 'OPERATIONAL':
            continue
        pid, label = p.get('id'), p.get('displayName')
        name = label.get('text') if isinstance(label, dict) else None
        if not isinstance(pid, str) or not pid or len(pid) > 256 or not isinstance(name, str) or not name.strip():
            continue
        attrs = p.get('attributions')
        card = {'place_id': pid, 'name': name, 'address': p.get('formattedAddress') or '',
                'attributions': [{'provider': a['provider'], 'providerUri': a.get('providerUri')}
                                 for a in (attrs if isinstance(attrs, list) else [])
                                 if isinstance(a, dict) and a.get('provider')]}
        if level == 'enterprise':
            rating, count = p.get('rating'), p.get('userRatingCount')
            if (type(rating) not in (float, int) or not min_rating <= rating <= 5
                    or type(count) is not int or count < min_reviews):
                continue
            if not open_at(p.get('regularOpeningHours'), when):
                continue
            price = price_match(p.get('priceRange'), budgets)
            if price is False:
                continue
            card.update(rating=rating, reviews=count, approximate=price is None)
        result.setdefault(pid, card)
    cards = list(result.values())
    if level == 'enterprise':
        cards.sort(key=lambda c: (c['approximate'], -c['rating'], -c['reviews']))
    return cards[:3]


def date_options(queries, level, charge, deadline, areas, when, budgets):
    """Return the first nonempty tier and the search rules used for the list."""
    relaxed = []
    nearby = []
    for index, query in enumerate(queries):
        try:
            rows = search_text(query, level, charge, deadline, areas=areas)
        except Unavailable:
            # If a retry failed, still use qualifying results from the first call.
            usable = shortlist(nearby, level, when, budgets, min_reviews=20)
            if usable:
                return usable, ['reviews']
            raise
        if index:
            relaxed.append('cuisine')
        nearby.extend(row for row in rows if near_area(row, areas))
        cards = shortlist(nearby, level, when, budgets)
        if cards:
            return cards, relaxed
    if level != 'enterprise':
        return [], []  # Pro lacks the rating, hours and price fields needed for widening.
    # Reuse the nearby candidates before spending another Places request.
    relaxed.append('reviews')
    cards = shortlist(nearby, level, when, budgets, min_reviews=20)
    if cards:
        return cards, relaxed
    # Keep the diet and agreed centres. Only the final call widens the search.
    rows = search_text(queries[-1], level, charge, deadline, areas=areas, wide=True)
    relaxed.append('rating')
    for radius in (RADIUS_KM, WIDE_RADIUS_KM):
        if radius == WIDE_RADIUS_KM:
            relaxed.append('radius')
        candidates = (row for row in rows if near_area(row, areas, radius))
        cards = shortlist(candidates, level, when, budgets, min_rating=3.8, min_reviews=20)
        if cards:
            return cards, relaxed
    return [], []
