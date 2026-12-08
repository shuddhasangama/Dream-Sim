"""Explicit partner choices, independent of the member's own profile."""
import copy
import onboarding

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
    return result

def update(user, field, values):
    if field not in FIELDS or type(values) is not list or any(type(v) is not str or v not in onboarding.STAT_OPTIONS[field] for v in values) or len(values)!=len(set(values)):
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
