"""perf-static: rarely changing, PUBLIC lists with ETag + Cache-Control and 304s.

GET /api/v1/catalog/<name> (no sign-in; shared data only, never anything about a member):
- signup-options   cities, neighbourhoods by city, Stats choice lists and ranges, health labels
- profile-choices  Vision templates and pillar options, Chemistry answers and activities
- booking-markets  the configured booking markets (cities, budget ranges)
- app-config       e2e-flow 11: minimum app version (off when unset), store and policy links

Each answer carries a strong content hash as ETag (computed from the exact JSON body) and
`Cache-Control: public, max-age=300, must-revalidate`; a matching If-None-Match gets an
empty 304. When a list changes, its ETag changes, so clients always see the new data.
Every other /api/v1 response keeps `Cache-Control: no-store` (api.py, auth.py).
"""
from __future__ import annotations

import hashlib
import json

from flask import g, jsonify, make_response, request

CACHE_CONTROL = 'public, max-age=300, must-revalidate'
NAMES = ('signup-options', 'profile-choices', 'booking-markets', 'app-config')


def etag_for(payload) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False, default=str)
    return '"' + hashlib.sha256(body.encode('utf-8')).hexdigest()[:40] + '"'


def matches(etag: str) -> bool:
    supplied = request.headers.get('If-None-Match', '')
    tags = {t.strip().removeprefix('W/') for t in supplied.split(',') if t.strip()}
    return etag in tags or '*' in tags


def conditional(payload, cache_control: str = CACHE_CONTROL):
    """A 200 with ETag + cache headers, or an empty 304 when the client already has it.
    g.cacheable tells the API envelope and the auth hook to keep these headers."""
    etag = etag_for(payload)
    g.cacheable = cache_control
    if matches(etag):
        response = make_response('', 304)
    else:
        response = jsonify(payload)
    response.headers['ETag'] = etag
    response.headers['Cache-Control'] = cache_control
    return response


def signup_options():
    import self_signup
    return self_signup.options()


def profile_choices(_conn=None):
    # The fixed catalogue order: no database scan for anonymous callers, and nothing
    # derived from members (the signed-in Chemistry screen keeps its own ordering).
    import onboarding
    import profile_choices as choices
    import vision_plans
    return {'vision_templates': vision_plans.PRESETS, 'vision_pillar_options': vision_plans.OPTIONS,
            'vision_labels': vision_plans.LABELS, 'max_custom_pillars': vision_plans.MAX_CUSTOM_PILLARS,
            'legacy_templates': choices.TEMPLATES, 'chemistry_buckets': onboarding.BUCKETS,
            'activity_options': list(onboarding.ACTIVITIES), 'min_activities': onboarding.MIN_SORTED,
            'health_labels': choices.HEALTH}


def booking_markets():
    import booking_markets as markets
    return {'enabled': markets.enabled(), 'markets': markets.markets()}


def payload_for(name, get_db):
    if name in ('signup-options', 'booking-markets'):
        get_db()  # Load the request-scoped catalogue even for anonymous ETag requests.
    if name == 'signup-options':
        return signup_options()
    if name == 'profile-choices':
        return profile_choices()
    if name == 'booking-markets':
        return booking_markets()
    if name == 'app-config':
        import member_support
        return member_support.app_config()
    return None


def register(api, get_db):
    from api_contract import ApiError

    @api.get('/catalog/<name>')
    def catalog(name):
        payload = payload_for(name, get_db) if name in NAMES else None
        if payload is None:
            raise ApiError('not_found', 'Unknown list.', 404)
        return conditional(payload)
