"""Explicit profile choices. No diagnosis, ethnicity filtering or inferred health state."""
import db
from api_contract import ApiError

# Client answer 1 (2026-11-27): Family = all 4 pillars; Together = all except Kids;
# Travel together = Emotional intimacy + Travel; Custom = the member defines their own.
TEMPLATES = [
 {'key':'grow','label':'Family','description':'Build a shared life with children in the picture.','choices':{'Intimacy':['Emotional','Physical'],'Kids':['Naturally'],'Cohabitate':['Chores split','Expenses sharing'],'Travel together':[]},'kids_intent':'want'},
 {'key':'two','label':'Together','description':'Build a shared life without having children.','choices':{'Intimacy':['Emotional','Physical'],'Cohabitate':['Chores split','Expenses sharing'],'Travel together':[]},'kids_intent':'no'},
 {'key':'explore','label':'Travel together','description':'Connection and travel; children and cohabitation remain undecided.','choices':{'Intimacy':['Emotional'],'Travel together':[]},'kids_intent':'undecided'},
 {'key':'custom','label':'Custom','description':'Choose your own pillars and preferences.','choices':None,'kids_intent':'undecided'},
]
HEALTH = {'mobility':'Mobility disability / wheelchair use','physical':'Other physical disability','sensory':'Sensory disability','non_visible':'Non-visible disability','diabetes':'Diabetes','cancer':'Cancer / cancer history','trauma':'Trauma / mental health history','other':'Other health or accessibility needs'}
# Keep legacy categories readable; never infer a narrower category for saved users.
HEALTH.update({'hearing':'Hearing / communication needs','vision':'Vision-related disability',
               'neurodivergence':'Neurodivergence (for example ADHD or autism)',
               'mental_health':'Mental health condition','cancer_current':'Current cancer',
               'cancer_history':'Past cancer history'})


def template_label(stats, goals):
    if stats.get('vision_schema_version')==2:
        import vision_plans
        # A saved key identifies the member's selection even if the preset has since changed.
        selected = stats.get('vision_template')
        if selected in vision_plans.LABELS:
            return vision_plans.LABELS[selected]
        return vision_plans.LABELS[vision_plans.plan_for({g['key']:g.get('stance') or [] for g in goals})]
    key=stats.get('vision_template','custom')
    item=next((t for t in TEMPLATES if t['key']==key),TEMPLATES[-1])
    current={g['key']:set(g.get('stance') or []) for g in goals}
    intent=stats.get('kids_intent','undecided')
    keys=set(current)
    intimacy=current.get('Intimacy',set())
    if key in ('grow','two'):
        required={'Intimacy','Cohabitate'} | ({'Kids'} if key=='grow' else set())
        fits=(required <= keys <= required | {'Travel together'}
              and intimacy == {'Emotional','Physical'}
              and intent == ('want' if key=='grow' else 'no'))
    elif key=='explore':
        fits=(keys=={'Intimacy','Travel together'} and intimacy=={'Emotional'}
              and intent=='undecided')
    else:
        fits=True
    return item['label'] if fits else 'Custom'


HEALTH_GROUPS = {'sensory': {'hearing','vision'}, 'non_visible': {'neurodivergence','mental_health'},
                 'cancer': {'cancer_current','cancer_history'}}


def health_fits(a,b):
    """Only consented disclosures are considered; missing is explicitly unknown."""
    preferences=a.get('preferences',{})
    if preferences.get('health_filter_ignored', False): return True
    prefs=preferences.get('health_openness',{})
    if prefs.get('mode')!='specific': return True
    declared=b.get('stats',{}).get('health_shared',{})
    if not declared.get('consent') or not declared.get('categories'): return prefs.get('include_undisclosed',True)
    accepted=set(prefs.get('categories',[]))
    # Broad, explicitly selected legacy categories include named subcategories.
    for broad, children in HEALTH_GROUPS.items():
        if broad in accepted: accepted.update(children)
    return set(declared.get('categories',[])) <= accepted

def validate(body):
    cats=body.get('categories',[])
    accepted=body.get('open_categories',[])
    for values in (cats,accepted):
        if type(values) is not list or any(type(v) is not str or v not in HEALTH for v in values) or len(values)!=len(set(values)):
            raise ApiError('validation_error','Choose listed health/accessibility categories only.')
    for key in ('share_health','include_undisclosed'):
        if type(body.get(key)) is not bool: raise ApiError('validation_error',key+' must be true or false.')
    mode=body.get('openness','any')
    if mode not in ('any','specific'): raise ApiError('validation_error','Choose an openness option.')
    if mode == 'specific' and not accepted:
        raise ApiError('validation_error','Choose at least one category or select No filter.')
    note=body.get('note','')
    if type(note) is not str or len(note)>500: raise ApiError('validation_error','Use at most 500 characters for your note.')
    if not body['share_health'] and (cats or note.strip()):
        raise ApiError('validation_error','Consent to share these details, or clear them before saving.')
    return {'consent':body['share_health'],'categories':cats,'note':note.strip()}, {'mode':mode,'categories':accepted if mode=='specific' else [],'include_undisclosed':body['include_undisclosed']}

def public_profile(conn, user):
    stats=user['stats']; shared=stats.get('health_shared',{})
    pic=db.fetch_one(conn,'ProfilePhoto',id=user['user_id'])
    row=db.fetch_one(conn,'User',id=user['user_id'])
    chemistry_data=db.load_json_field(row.get('skills_json'),{})
    skills=chemistry_data.get('activities',{})
    import avatar_service
    avatar=avatar_service.public(conn,user['user_id'])
    return {**avatar,'vision_template':template_label(stats,user['visions']), 'kids_intent':stats.get('kids_intent','undecided'),
      'ethnicity':stats.get('ethnicity',[]), 'health':shared if shared.get('consent') else None,
      'health_labels':HEALTH,'photo':avatar.get('photo') or (pic['data_url'] if pic else None),
      'activities':skills,'partner_any':chemistry_data.get('partner_any',[]),'custom_activities':chemistry_data.get('custom_activities',[])}


def openness(body):
    _, prefs = validate(dict(categories=[], share_health=False, note='',
                            openness=body.get('mode'), open_categories=body.get('categories'),
                            include_undisclosed=body.get('include_undisclosed')))
    return prefs

def reach_health(user):
    return {'categories': HEALTH, 'groups': {k: sorted(v) for k,v in HEALTH_GROUPS.items()},
            'ignored': user.get('preferences',{}).get('health_filter_ignored',False), 'preferences': user.get('preferences', {}).get(
        'health_openness', {'mode':'any','categories':[],'include_undisclosed':True})}
