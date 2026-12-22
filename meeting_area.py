"""One explicit date area choice, shared by REACH, introductions and first-date booking."""
import hashlib
import launch_cities
import neighbourhood_catalog as catalogue
from api_contract import ApiError


def scoped(user):
    stats = user.get('stats') or {}
    prefs = user.get('preferences') or {}
    return bool(prefs.get('date_areas') or 'neighbourhoods' in stats or 'signup_version' in stats
                or prefs.get('partner_choices', {}).get('neighbourhoods'))


def saved(user):
    """None means city-wide consent. Never infer that consent from missing legacy filters."""
    stats = user.get('stats') or {}
    values = stats.get('neighbourhoods') or []
    prefs = user.get('preferences') or {}
    # REACH is separate from the profile areas. Only an explicit save overrides them.
    override = prefs.get('date_areas')
    if override:
        return None if override == ['Any'] else override
    legacy = (prefs.get('partner_choices') or {}).get('neighbourhoods')
    # An old partner filter was never permission to travel outside the user's own areas.
    if legacy and 'neighbourhoods' not in (prefs.get('ignored') or []):
        return legacy if values == ['Any'] else [v for v in values if v in legacy]
    return None if values == ['Any'] else values


def clear_filter(prefs):
    prefs.pop('previous_date_areas', None)
    prefs.pop('date_areas', None)
    (prefs.get('partner_choices') or {}).pop('neighbourhoods', None)
    if 'neighbourhoods' in (prefs.get('ignored') or []):
        prefs['ignored'] = [key for key in prefs['ignored'] if key != 'neighbourhoods']


def shared(a, b):
    """Return only bookable areas accepted by both people, independent of response order."""
    city = launch_cities.code(a.get('city'))
    if not city or city != launch_cities.code(b.get('city')):
        return frozenset()
    common = catalogue.date_ids(city)
    for member in (a, b):
        selected = saved(member)
        if selected is not None:
            common = common.intersection(selected)
    return common


def priority(a, b):
    return 0 if shared(a, b) else 2


def pick(a, b):
    # Stable across devices and workers, without sending every Any/Any pair to the first area.
    common = shared(a, b)
    if not common:
        return None
    pair = '|'.join(sorted((a['user_id'], b['user_id'])))
    return min(common, key=lambda place: hashlib.sha256(f'{pair}|{place}'.encode()).digest())


def preview(a, b):
    chosen = pick(a, b)
    if chosen:
        return {'id': chosen, 'name': catalogue.labels(a['city'])[chosen]}
    return None


def check(a, b, selected=None):
    chosen = pick(a, b)
    if not chosen or (selected is not None and selected != chosen):
        raise ApiError('match_unavailable', 'The meeting area is no longer available. Refresh your week.', 409)
    return chosen


def first_date(active):
    return active.get('meeting_area') if not active.get('dates_completed') else None


def check_plan(active, choices):
    area = first_date(active)
    if area and choices != [area]:
        raise ApiError('state_conflict', 'Use the meeting area you both agreed to for this first date.', 409)
