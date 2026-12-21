"""Explicit partner choices, independent of the member's own profile."""
import copy
import onboarding
import neighbourhood_catalog as areas
import launch_cities

FIELDS = {'religion':'Religion', 'nationality':'Nationality', 'education':'Education',
          'diet':'Diet', 'smoking':'Smoking', 'drinking':'Drinking'}
ALIASES = {'diet':'veg_only', 'smoking':'non_smoker', 'drinking':'non_drinker'}

def key(field):
    return ALIASES.get(field, field)

def view(user):
    import matching
    prefs=user.get('preferences') or {}
    saved=prefs.get('partner_choices', {})
    adj=prefs.get('adjustable', {})
    tags=prefs.get('fixed', {}).get('dealbreakers', [])
    off=matching.ignored_set(prefs)
    result=[]
    for field,label in FIELDS.items():
        options=list(onboarding.STAT_OPTIONS[field])
        if field in saved:
            selected=saved[field]
        elif field in ('nationality','education'):
            selected=adj.get(field, [])
        elif field=='religion' and adj.get(field) and user.get('stats',{}).get(field):
            selected=[v for v in options if matching._religion_fits(adj[field],user['stats'][field],v)]
        elif key(field) in tags:
            selected=[v for v in options if matching._dealbreaker_satisfied(key(field),{'stats':{field:v}})]
        else:
            selected=[]
        result.append({'field':field,'name':key(field),'label':label,'options':options,
                       'selected':selected,'ignored':key(field) in off or not selected})
    places = areas.choices(user.get('city'), 'reach')
    if places or saved.get('neighbourhoods'):
        options = [p['id'] for p in places]
        selected = [v for v in saved.get('neighbourhoods', []) if v in options]
        result.append(dict(field='neighbourhoods', name='neighbourhoods', label='Neighbourhoods',
                           options=options, places=places, selected=selected,
                           unavailable=len(selected) < len(saved.get('neighbourhoods', [])),
                           ignored='neighbourhoods' in off or not saved.get('neighbourhoods')))
    return result


def selected_areas(user):
    prefs = user.get('preferences') or {}
    values = prefs.get('partner_choices', {}).get('neighbourhoods')
    if not values or 'neighbourhoods' in prefs.get('ignored', []):
        return set()
    return set(values)


def area_fit(user, candidate):
    selected = selected_areas(user)
    return not selected or (launch_cities.code(user.get('city')) == launch_cities.code(candidate.get('city'))
                            and bool(selected.intersection(areas.enabled_ids(user.get('city'), 'reach'),
                                                           candidate['stats'].get('neighbourhoods') or [])))


def update(user, field, values):
    if field == 'neighbourhoods':
        areas.validate(user.get('city'), values, 'reach')
    elif field not in FIELDS or type(values) is not list or any(type(v) is not str or v not in onboarding.STAT_OPTIONS[field] for v in values) or len(values)!=len(set(values)):
        raise ValueError('Choose listed partner preferences.')
    result=copy.deepcopy(user)
    prefs=result['preferences']
    prefs.setdefault('partner_choices',{})[field]=values
    off=set(prefs.get('ignored', []))
    if values: off.discard(key(field))
    else: off.add(key(field))
    prefs['ignored']=sorted(off)
    return result

def fits(prefs, stats):
    off=set(prefs.get('ignored',[]))
    for field,selected in prefs.get('partner_choices',{}).items():
        if field not in FIELDS or not selected or key(field) in off: continue
        actual=stats.get(field)
        actual=actual if isinstance(actual,list) else [actual]
        if not set(selected).intersection(actual): return False
    return True
