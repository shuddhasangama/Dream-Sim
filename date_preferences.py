"""Date preferences (client answer 3, 2026-11-27).

Neighbourhood, diet, cuisine and budget are OPTIONAL at signup, and MANDATORY before
a member accepts a match (weekly interest, daily discovery) or plans a date
(availability), with a clear prompt at that point: the refusal is
409 'date_preferences_required', and the app and the web pages open a short
date-preferences form. This is the only exception to "fill all required details".

Stored where signup already stores them (User.stats_json: neighbourhoods, diet,
cuisine, budget), so filling them in here is the same as at signup.
- Neighbourhood is required only where the member's city has a neighbourhood list
  (launch_neighbourhoods.json); elsewhere it cannot be chosen, so it is not asked.
- This form only fills a blank diet. Changing a diet already set stays in the Stats
  editor, which freezes it while a match is live (a candidate screens on it).
"""
from __future__ import annotations

import json

import db
import neighbourhood_catalog
import onboarding
from api_contract import ApiError

FIELDS = ('city', 'neighbourhoods', 'diet', 'cuisine', 'budget')
LABELS = {'neighbourhoods': 'Neighbourhood', 'diet': 'Diet', 'cuisine': 'Cuisine', 'budget': 'Budget'}
CODE = 'date_preferences_required'


def _list(value):
    return value if isinstance(value, list) else ([value] if isinstance(value, str) and value.strip() else [])


def options(city):
    return {'neighbourhoods': neighbourhood_catalog.choices(city) if city else [],
            'diet': list(onboarding.STAT_OPTIONS['diet']),
            'cuisine': list(onboarding.STAT_OPTIONS['cuisine']),
            'budget': list(onboarding.STAT_OPTIONS['budget'])}


def missing(stats, prefs=None):
    stats = stats or {}
    gaps = []
    if neighbourhood_catalog.choices(stats.get('city')) if stats.get('city') else []:
        if not _list(stats.get('neighbourhoods')) and not (prefs or {}).get('date_areas'):
            gaps.append('neighbourhoods')
    if not (isinstance(stats.get('diet'), str) and stats['diet'].strip()):
        gaps.append('diet')
    for field in ('cuisine', 'budget'):
        if not _list(stats.get(field)):
            gaps.append(field)
    return gaps


def _stats(conn, uid):
    row = db.fetch_one(conn, 'User', id=uid)
    return db.load_json_field(row['stats_json'], {}) if row else {}


def message(gaps, before):
    return (f'Before you {before}, complete your date preferences: '
            + ', '.join(LABELS[g] for g in gaps) + '.')


def require(conn, uid, before):
    """Raise 409 date_preferences_required when the member's own preferences are incomplete."""
    row = db.fetch_one(conn, 'User', id=uid) or {}
    gaps = missing(db.load_json_field(row.get('stats_json'), {}), db.load_json_field(row.get('preferences_json'), {}))
    if gaps:
        raise ApiError(CODE, message(gaps, before), 409)


def view(conn, uid, get_clock=None):
    import stats_edit
    row=db.fetch_one(conn,'User',id=uid)
    locked=bool(get_clock and __import__('reach_access').state(conn,{'user_id':uid,'journey_state':row['journey_state']},get_clock())['locked'])
    stats = stats_edit.tidy(_stats(conn, uid), onboarding.STAT_OPTIONS)
    return {'location_locked':locked, 'values': {f: stats.get(f) for f in FIELDS}, 'options': options(stats.get('city')),
            'missing': missing(stats, db.load_json_field(row['preferences_json'], {})), 'labels': LABELS, 'city': stats.get('city'),
            'cities': [c['name'] for c in __import__('launch_cities').active()],
            'neighbourhoods_by_city': {c['name']: neighbourhood_catalog.choices(c['name']) for c in __import__('launch_cities').active()},
            'diet_locked': bool(isinstance(stats.get('diet'), str) and stats['diet'].strip())}


def save(conn, uid, body, get_clock=None):
    """Fill in / update the date preferences. Returns view()."""
    if type(body) is not dict or not body or set(body) - set(FIELDS):
        raise ApiError('validation_error', 'Send neighbourhoods, diet, cuisine and budget only.')
    import evolution_service
    with evolution_service.transaction(conn, uid):
        row = db.fetch_one(conn, 'User', id=uid)
        stats = db.load_json_field(row['stats_json'], {})
        location_changed = ('city' in body and body['city'] != stats.get('city')) or (bool(stats.get('neighbourhoods')) and 'neighbourhoods' in body and body['neighbourhoods'] != stats.get('neighbourhoods', []))
        if location_changed:
            import reach_access
            if get_clock is None:
                raise ApiError('state_conflict','Location editing requires the current matching state.',409)
            access=reach_access.state(conn,{'user_id':uid,'journey_state':row['journey_state']},get_clock())
            if access['locked']:
                raise ApiError('state_conflict',access['reason'],409)
        if 'city' in body and body['city'] != stats.get('city'):
            import launch_cities
            city=launch_cities.find(body['city'])
            if not city or not city['enabled']:
                raise ApiError('validation_error','Choose an available dating city.')
            prefs = db.load_json_field(row['preferences_json'], {})
            import meeting_area
            meeting_area.clear_filter(prefs)
            row['preferences_json'] = json.dumps(prefs)
            stats['city']=city['name']
            stats['neighbourhoods']=[]
        opts = options(stats.get('city'))
        if 'neighbourhoods' in body:
            stats['neighbourhoods'] = neighbourhood_catalog.validate(stats.get('city'), body['neighbourhoods'] or [])
        if 'diet' in body and body['diet'] not in (None, ''):
            import diet_labels   # next-fixes item 8: "Non-vegetarian" is stored as "Everything"
            body['diet'] = diet_labels.value(body['diet'])
            if body['diet'] not in opts['diet']:
                raise ApiError('validation_error', 'Choose a listed diet.')
            current = stats.get('diet')
            if isinstance(current, str) and current.strip() and current != body['diet']:
                raise ApiError('validation_error', 'Change your diet in Stats (it is frozen while a match is live).')
            stats['diet'] = body['diet']
        for field in ('cuisine', 'budget'):
            if field in body:
                values = body[field] if body[field] is not None else []
                if type(values) is not list or any(v not in opts[field] for v in values) or len(set(values)) != len(values):
                    raise ApiError('validation_error', f'Choose listed {field} options.')
                if 'Any' in values and len(values) > 1:
                    raise ApiError('validation_error', f'{LABELS[field]}: choose Any on its own.')
                if values:
                    stats[field] = values
                else:
                    stats.pop(field, None)
        row['stats_json'] = json.dumps(stats, ensure_ascii=False)
        db.insert_row(conn, 'User', row)
    return view(conn, uid, get_clock)


def register(api, get_db, get_clock=None):
    from flask import g, jsonify
    from api_contract import json_object

    @api.get('/profile/date-preferences')
    def date_preferences_read():
        return jsonify(view(get_db(), g.api_user['user_id'], get_clock))

    @api.put('/profile/date-preferences')
    def date_preferences_save():
        body = json_object(optional=set(FIELDS))
        return jsonify(save(get_db(), g.api_user['user_id'], body, get_clock))
