"""Agreement belongs to an introduction, never to the member's permanent profile."""
import launch_cities
import neighbourhood_catalog as catalogue
from api_contract import ApiError


def priority(a, b):
    left = a.get('stats', {}).get('neighbourhoods') or []
    right = b.get('stats', {}).get('neighbourhoods') or []
    if not left or not right:
        return 1
    if launch_cities.code(a.get('city')) != launch_cities.code(b.get('city')):
        return 2
    common = set(left).intersection(right)
    return 0 if common and common & catalogue.enabled_ids(a.get('city'), 'booking') else 2


def prompt(a, b, mine=None, theirs=None):
    city = launch_cities.code(a.get('city'))
    if not city or city != launch_cities.code(b.get('city')):
        return None
    options = catalogue.choices(city, 'booking')
    allowed = {p['id'] for p in options}
    left, right = (set(u['stats'].get('neighbourhoods') or []) for u in (a,b))
    if not mine and not theirs and (not left or not right or left & right & allowed):
        return None
    # Only disclose an explicitly proposed place, never the other member's list.
    return dict(options=[{'id': p['id'], 'name': p['name']} for p in options],
                mine=mine if mine in allowed else None, proposed=theirs if theirs in allowed else None)


def check(a, b, selected, mine=None, theirs=None):
    state = prompt(a, b, mine, theirs)
    if state is None:
        if selected is not None:
            raise ApiError('state_conflict', 'Refresh to see the current meeting preferences.', 409)
        return None
    if not isinstance(selected, str) or selected not in {p['id'] for p in state['options']}:
        raise ApiError('meeting_area_required', 'Choose a meeting area you can travel to before pairing.', 409)
    return selected


def first_date(active):
    return active.get('meeting_area') if not active.get('dates_completed') else None


def check_plan(active, choices):
    area = first_date(active)
    if area and choices != [area]:
        raise ApiError('state_conflict', 'Use the meeting area you both agreed to for this first date.', 409)
