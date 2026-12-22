"""Own-profile resources with explicit disclosure and editing constraints."""
from flask import g, jsonify
import db
import chemistry
import expectations
import onboarding
import stats_edit
import vision
import vision_plans
import profile_choices
import json
import async_rehearsal
import after_date_service
import evolution_service as service
from api_contract import ApiError, json_object



def _as_list(value):
    """speed-verify (bug found): older profiles store one ethnicity as a string; the API always returns a list."""
    if isinstance(value, list):
        return value
    return [value] if isinstance(value, str) and value else []

def register(api,get_db,get_clock,stats_situation,milestones,reach_locked=None):
    def uid(): return g.api_user['user_id']
    def expectation_hours(pace):
        now=service.hours(get_clock())
        if async_rehearsal.enabled() and after_date_service.simulation_allowed(get_db(),uid()):
            for pair in db.fetch_all(get_db(),'LockIn'):
                if pair['status']=='active' and uid() in (pair['user_a'],pair['user_b']):
                    gate=db.fetch_one(get_db(),'StageGate',pair_id=pair['id']) or {}
                    if gate.get('reflection_ready_a') and gate.get('reflection_ready_b') and pace.get('updated_at_hours') is not None:
                        now=max(now,pace['updated_at_hours']+expectations.HEALTH_OPENS_AFTER_HOURS)
        return now
    def guard(key):
        reached=milestones(g.api_user)
        if key=='physical_boundary':
            ready='date_set' in reached or 'first_date' in reached or 'relationship' in reached
        else:
            ready='first_date' in reached or 'relationship' in reached
        if not ready:
            raise ApiError('disclosure_locked','This question is not available at your current stage.',403)
        # Chemistry required at entry must be answerable before entry, unlike
        # the old Vibes navigation which created a circular prerequisite.
        if key in (*expectations.FOLLOWS_PACE, expectations.HEALTH):
            rows=db.fetch_all(get_db(),'ChemistryEntry',user_id=uid())
            answers={r['key']:r['value'] for r in rows}
            pace=next((r for r in rows if r['key']==expectations.PACE),{})
            if key not in expectations.visible_keys(answers,pace.get('updated_at_hours'),expectation_hours(pace)):
                raise ApiError('question_not_open','Answer pace first and allow the reflection interval.',409)

    @api.get('/profile/stats')
    def stats_editor():
        verified_fields=stats_edit.verified_field_set(db.fetch_all(get_db(),'Verification',user_id=uid()))
        import verified_identity
        identity=verified_identity.owner_identity(get_db(),uid())
        # Owner-only signup fields outside the general Stats editor.
        # from_user_row lifts these two fields out of stats. Installed clients
        # read them from details in the editable Review Stats screen.
        extras = {k:g.api_user['stats'].get(k) for k in ('neighbourhoods','employer','profession')}
        extras.update(gender=g.api_user.get('gender'), city=g.api_user.get('city'))
        import neighbourhood_catalog
        return jsonify(identity=identity,details=extras,
            boundary=service.profile_boundary(get_db(),uid()), boundary_options=chemistry.PHYSICAL_BOUNDARY_OPTIONS,
            neighbourhood_labels=neighbourhood_catalog.labels(extras.get('city') or g.api_user.get('city')),rows=stats_edit.rows(g.api_user['stats'],stats_situation(g.api_user),verified_fields),
            options=onboarding.STAT_OPTIONS,ranges=onboarding.STAT_RANGES,
            changes=db.fetch_all(get_db(),'StatChange',user_id=uid()))

    @api.patch('/profile/stats')
    def stats_update():
        body=json_object(required={'fields'},optional={'health','boundary'})
        health=None
        if 'health' in body:
            value=body['health']
            if type(value) is not dict or set(value)!={'categories','share_health','note'}:
                raise ApiError('validation_error','Provide the health choices, note and consent.')
            health,_=profile_choices.validate({**value,'openness':'any','open_categories':[], 'include_undisclosed':True})
            health['disclosure']='shared' if health['consent'] else 'undisclosed'
        return jsonify(service.save_stats(get_db(),uid(),body['fields'],lambda:stats_situation(g.api_user),get_clock(),strict=True,health=health,
            boundary=body.get('boundary',service.UNCHANGED)))

    @api.post('/profile/stats/reverification')
    def reverification():
        body=json_object(required={'fields'})
        fields=body['fields']
        if type(fields) is not list or not fields or any(not isinstance(k,str) or k not in stats_edit.checked_fields() for k in fields):
            raise ApiError('validation_error','Select verified fields only.')
        with service.transaction(get_db(), uid()):
            for field in set(fields):
                key=stats_edit.bgv_field(field)
                old=db.fetch_one(get_db(),'Verification',user_id=uid(),field=key)
                db.insert_row(get_db(),'Verification',{**(old or {'id':f'{uid()}:{key}'}),'user_id':uid(),'field':key,'status':'in_review','note':'Re-check requested by the user.','updated_at':str(get_clock())})
        return jsonify(status='in_review',provider_mode='manual_review_required',verification_granted=False)

    @api.get('/profile/vision')
    def vision_read():
        import vision_plans
        # round3-fixes-spec.md §7: pillar_options carries the real
        # sub-selection lists (empty for Travel together) so a client
        # never hardcodes them, plus the explanatory copy §7.1 asks to
        # show next to the picker, and whether RC is open right now
        # (declare_change()'s own gate — surfaced ahead of time so the
        # UI can show why it's locked rather than just disabling it).
        return jsonify(goals=g.api_user['visions'],element_keys=vision.VISION_ELEMENT_KEYS,
            presets=profile_choices.TEMPLATES, signup_presets=vision_plans.PRESETS, signup_pillar_options={k:(v if k=='Intimacy' else []) for k,v in vision_plans.OPTIONS.items()},
            schema_version=g.api_user['stats'].get('vision_schema_version',1),
            template_key=g.api_user['stats'].get('vision_template','custom'),
            template_label=profile_choices.template_label(g.api_user['stats'],g.api_user['visions']),
            kids_intent=g.api_user['stats'].get('kids_intent','undecided'),
            custom_pillars=g.api_user['stats'].get('vision_custom_pillars',[]),max_custom_pillars=vision_plans.MAX_CUSTOM_PILLARS,
            pillar_options={k:list(v) for k,v in vision_plans.DETAIL_OPTIONS.items()},
            detail_explanation='Family, 2together and Travel together have fixed pillars. Choose Custom together to edit them.',
            rc_open=vision.rc_open(get_clock()),
            entries=db.fetch_all(get_db(),'VisionEntry',user_id=uid()),changes=db.fetch_all(get_db(),'VisionChange',user_id=uid()))

    @api.post('/profile/vision/details')
    def vision_detail():
        body=json_object(required={'request_id','pillar'},optional={'sub_selection'})
        if g.api_user['stats'].get('vision_schema_version')==2 and body['pillar']=='Kids' and body.get('sub_selection') is not None:raise ApiError('validation_error','Kids is an option without sub-selections.')
        if g.api_user['stats'].get('vision_schema_version')==2 and not vision_plans.has_detail(body['pillar']):raise ApiError('validation_error',str(body['pillar'])[:40]+' has no detailed choices to add.')
        return jsonify(service.add_vision_detail(get_db(),uid(),body,get_clock()))

    @api.post('/profile/vision/presets')
    def vision_preset():
        body=json_object(required={'request_id','preset'})
        return jsonify(service.apply_vision_preset(get_db(),uid(),body,get_clock()))

    @api.post('/profile/vision/changes')
    def vision_change():
        body=json_object(required={'request_id','pillar','disclosed_to_partner'},optional={'add','remove'})
        if g.api_user['stats'].get('vision_schema_version')==2 and body['pillar']=='Kids' and (body.get('add') or body.get('remove')):raise ApiError('validation_error','Kids is an option without sub-selections.')
        if g.api_user['stats'].get('vision_schema_version')==2 and not vision_plans.has_detail(body['pillar']):raise ApiError('validation_error',str(body['pillar'])[:40]+' has no detailed choices to change.')
        return jsonify(service.declare_vision_change(get_db(),uid(),body,get_clock()))

    @api.get('/profile/chemistry')
    def chemistry_read():
        rows=db.fetch_all(get_db(),'ChemistryEntry',user_id=uid())
        answers={r['key']:r['value'] for r in rows}
        pace=next((r for r in rows if r['key']==expectations.PACE),{})
        # skills_json is {"activities": {...flat map...}, "by_bucket": {...}}
        # (onboarding.build_skills's own shape) — the flat map is what a
        # client actually renders per-activity, same as chemistry_view()'s
        # own chosen = skills.get('activities', {}). Forwarding the raw
        # blob here made every save look like it hadn't persisted: the
        # response's `activities` never matched an ACTIVITIES key, so no
        # radio ever came back checked.
        skills=db.load_json_field(db.fetch_one(get_db(),'User',id=uid())['skills_json'],{})
        return jsonify(activities=skills.get('activities',{}), custom_activities=skills.get('custom_activities',[]), partner_any=skills.get('partner_any',[]), max_custom_activities=4,
            min_activities=onboarding.MIN_SORTED,
            activity_options=__import__('activity_catalog').ordered(get_db()),activity_aliases=__import__('activity_catalog').aliases(get_db()),buckets=onboarding.BUCKETS,
            answers=answers,entry_keys=(*chemistry.MANDATORY_KEYS,*chemistry.INTIMACY_MANDATORY_KEYS),
            options={'physical_boundary':chemistry.PHYSICAL_BOUNDARY_OPTIONS,'intimacy_pace':chemistry.INTIMACY_PACE_OPTIONS,'health_openness':chemistry.HEALTH_OPENNESS_OPTIONS},
            pacing=expectations.state(answers,pace.get('updated_at_hours'),expectation_hours(pace)))

    @api.put('/profile/chemistry/activities')
    def activities_update():
        body=json_object(required={'activities'},optional={'custom_activities','partner_any'})
        service.save_activities(get_db(),uid(),body['activities'],body.get('custom_activities'),body.get('partner_any'))
        return chemistry_read()

    @api.put('/profile/chemistry/entries/<key>')
    def entry_update(key):
        service.save_entry(get_db(),uid(),key,json_object(required={'value'})['value'],get_clock(),guard)
        return chemistry_read()

    @api.get('/profile/personal')
    def personal_read():
        row=db.fetch_one(get_db(),'User',id=uid())
        stats=db.load_json_field(row['stats_json'],{})
        prefs=db.load_json_field(row['preferences_json'],{})
        pic=db.fetch_one(get_db(),'ProfilePhoto',id=uid())
        return jsonify(health=stats.get('health_shared',{}), openness=prefs.get('health_openness',{}),
            ethnicity=_as_list(stats.get('ethnicity')), ethnicity_options=onboarding.STAT_OPTIONS['ethnicity'],
            categories=profile_choices.HEALTH, photo=(__import__('avatar_service').public(get_db(),uid()).get('photo') or (pic['data_url'] if pic else None)), avatar=__import__('avatar_service').public(get_db(),uid()))

    @api.put('/profile/bio')
    def bio_write():
        body=json_object(required={'categories','share_health','note','ethnicity'})
        shared,_=profile_choices.validate({**body,'openness':'any','open_categories':[], 'include_undisclosed':True})
        ethnic=body['ethnicity']
        if type(ethnic) is not list or len(ethnic)>2 or any(v not in onboarding.STAT_OPTIONS['ethnicity'] for v in ethnic):
            raise ApiError('validation_error','Choose up to two listed ethnicities.')
        with service.transaction(get_db(), uid()):
            row=db.fetch_one(get_db(),'User',id=uid())
            stats=db.load_json_field(row['stats_json'],{})
            stats.update(health_shared=shared,ethnicity=list(dict.fromkeys(ethnic)))
            row['stats_json']=json.dumps(stats)
            db.insert_row(get_db(),'User',row)
        return personal_read()

    @api.post('/profile/bio/withdraw')
    def bio_withdraw():
        json_object()
        with service.transaction(get_db(), uid()):
            row=db.fetch_one(get_db(),'User',id=uid())
            stats=db.load_json_field(row['stats_json'],{})
            stats['health_shared']={'consent':False,'categories':[],'note':''}
            row['stats_json']=json.dumps(stats)
            db.insert_row(get_db(),'User',row)
        return personal_read()

    @api.put('/profile/personal')
    def personal_write():
        body=json_object(required={'categories','share_health','note','openness','open_categories','include_undisclosed','ethnicity'})
        shared,prefs=profile_choices.validate(body)
        ethnic=body['ethnicity']
        if type(ethnic) is not list or len(ethnic)>2 or any(type(v) is not str or v not in onboarding.STAT_OPTIONS['ethnicity'] for v in ethnic) or len(set(ethnic))!=len(ethnic):
            raise ApiError('validation_error','Choose up to two listed ethnicities.')
        with service.transaction(get_db(), uid()):
            row=db.fetch_one(get_db(),'User',id=uid())
            stats=db.load_json_field(row['stats_json'],{})
            preferences=db.load_json_field(row['preferences_json'],{})
            # Withdrawal is always possible; changing matching preferences while a pair is active is not.
            state=stats_situation(g.api_user)
            if ((reach_locked(g.api_user) if reach_locked else False) or state.get('keenness') or state.get('live_match')) and prefs!=preferences.get('health_openness',{'mode':'any','categories':[],'include_undisclosed':True}):
                raise ApiError('profile_locked','Matching preferences can change after the current match/date window.',409)
            stats.update(health_shared=shared,ethnicity=ethnic)
            preferences['health_openness']=prefs
            row.update(stats_json=json.dumps(stats),preferences_json=json.dumps(preferences))
            db.insert_row(get_db(),'User',row)
        return personal_read()

    # PUT /profile/photo retired 2026-11-25 (owner decision: the AI avatar replaces the
    # uploaded portrait). Portraits saved before stay readable (ProfilePhoto fallback).

    @api.put('/profile/vision/template')
    def vision_template_write():
        body=json_object(required={'template'},optional={'pillars','kids_intent','travel','schema_version','custom_pillars','declare'})
        import vision_plans
        version=body.get('schema_version',1)
        if type(version) is not int or version not in (1,2):raise ApiError('validation_error','Unsupported Vision version.')
        modern=version==2
        declare=body.get('declare',False)
        if type(declare) is not bool or (declare and not modern):
            raise ApiError('validation_error','Invalid Vision declaration.')
        item=next((t for t in (vision_plans.PRESETS if modern else profile_choices.TEMPLATES) if t['key']==body['template']),None)
        if not item: raise ApiError('validation_error','Choose a listed Vision template.')
        with service.transaction(get_db(), uid()):
            state=stats_situation(g.api_user)
            if state.get('keenness') or state.get('live_match') or state.get('in_relationship'):
                raise ApiError('profile_locked','Your current match or relationship holds this Vision. Use the disclosed-change flow or return after the match window.',409)
            row=db.fetch_one(get_db(),'User',id=uid())
            if declare and not vision.rc_open(get_clock()):
                raise ApiError('profile_locked','Declare changes during Reality Check, Sunday 9pm to Monday 11am.',409)
            pillars=body.get('pillars') if modern else item['choices'] if item['choices'] is not None else body.get('pillars')
            custom=vision_plans.validate_custom_pillars(body.get('custom_pillars'))   # client answer 1
            if custom and not (modern and body['template']=='custom'):
                raise ApiError('validation_error','Pillars of your own belong to the Custom plan.')
            if modern:
                vision_plans.validate(pillars, body['template'])
            if type(pillars) is not dict or any(type(v) is not list or any(type(x) is not str for x in v) for v in pillars.values()):
                raise ApiError('validation_error','Provide your selected pillars and their choices.')
            if 'travel' in body and type(body['travel']) is not bool:
                raise ApiError('validation_error','Travel must be true or false.')
            if not modern and item['key'] in ('grow','two') and body.get('travel',False):
                pillars={**pillars,'Travel together':[]}
            result=vision.validate_pillars(pillars, emotional_required=item['key']!='custom')
            if not result['ok']: raise ApiError('validation_error',result['error'])
            intent=vision_plans.intent_for(pillars, body['template']) if modern else item['kids_intent'] if item['choices'] is not None else body.get('kids_intent','undecided')
            if intent not in ('want','open','no','undecided') or (intent=='no' and 'Kids' in pillars) or (intent=='want' and 'Kids' not in pillars):
                raise ApiError('validation_error','Children intention must agree with your Kids pillar.')
            stats=db.load_json_field(row['stats_json'],{})
            if declare:
                # A change without a current partner is a private profile entry.
                # Never fabricate the partner disclosure required by VisionChange.
                import uuid
                if (stats.get('vision_template')!=item['key'] or
                        db.load_json_field(row['vision_json'],[])!=vision._as_vision_json(pillars) or
                        stats.get('vision_custom_pillars',[])!=custom):
                    db.insert_row(get_db(),'VisionEntry',{'id':uuid.uuid4().hex,'user_id':uid(),
                        'element_key':'Twogether plan','detail_text':vision_plans.LABELS[item['key']],
                        'added_at':str(get_clock()),'parent_id':None})
            stats.update(vision_template=item['key'],kids_intent=intent,vision_schema_version=version)
            if custom: stats['vision_custom_pillars']=custom
            else: stats.pop('vision_custom_pillars',None)
            row.update(stats_json=json.dumps(stats),vision_json=json.dumps(vision._as_vision_json(pillars)))
            db.insert_row(get_db(),'User',row)
        # g.api_user is a request snapshot; return fresh data after the mutation.
        g.api_user['visions']=vision._as_vision_json(pillars)
        g.api_user['stats']=stats
        return vision_read()
