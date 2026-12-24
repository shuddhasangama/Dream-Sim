"""Phone-verified, resumable launch signup. OTP/payment never approve BGV."""
import launch_controls
import json
import uuid
from datetime import date
from flask import g,jsonify,current_app,request
import db
import auth_sessions
import onboarding
from signzy.runtime import effective_status
import launch_cities
import neighbourhood_catalog
import profile_choices
import stats_edit
import chemistry
import evolution_service
from bgv_app import Protection
from api_contract import ApiError,json_object

VERSION=3
TEXT_FIELDS={'profession','employer'}
# Older builds still submit these inputs. Ignore them during rollout.
RETIRED_FIELDS={'food_needs','venue_accessibility'}
MULTI={'religion','ethnicity','languages','cuisine','budget'}
FIELDS=(set(stats_edit.ALL_FIELDS)-{'age','children_count'})|TEXT_FIELDS|{'neighbourhoods'}

def create_account(conn,phone):
    """Caller owns AuthChallenge + Account locks; invoked only after provider OTP approval."""
    uid=onboarding.new_user_id()
    db.insert_row(conn,'User',{'id':uid,'journey_state':'onboarding','bgv_status':'declared','stats_json':json.dumps({'signup_version':VERSION}),
        'vision_json':'[]','skills_json':'{}','preferences_json':json.dumps({'fixed':{'dealbreakers':[]},'adjustable':{'distance_km':[0,30]}})})
    account={'id':uuid.uuid4().hex,'user_id':uid,'phone':phone,'auth_enabled':1,'verification_required':1,'verified_phone':1,'created_at':str(auth_sessions.now())}
    db.insert_row(conn,'Account',account)
    db.insert_row(conn,'EnrollmentDraft',{'id':uid,'payload_json':'{}','revision':0})
    return account

def options():
    return {'boundary_options':chemistry.PHYSICAL_BOUNDARY_OPTIONS,'cities':launch_cities.active(),'metro_catalogue':launch_cities.CITIES,'gender':onboarding.GENDERS_FOR_SIGNUP,
        'fields':onboarding.STAT_OPTIONS,'ranges':{k:v for k,v in onboarding.STAT_RANGES.items() if k not in ('age','children_count')},
        'neighbourhoods_by_city':neighbourhood_catalog.catalogue(), 'health':profile_choices.HEALTH,'max_religions':2,'max_ethnicities':2,'max_budget':len(onboarding.STAT_OPTIONS['budget'])-1}

def parts(conn,uid):
    user=db.fetch_one(conn,'User',id=uid)
    if not user:raise ApiError('not_found','Account not found.',404)
    return user,json.loads(user['stats_json'] or '{}')

def chemistry_done(stats,skills):
    """Chemistry counts as saved once the member saved at least MIN_SORTED activities. chemistry_saved_at is
    stamped from the activities the member SENT (before activity_catalog.normalize() merges aliases), so a
    member whose 4 answers were folded into 3 by an alias merge is not sent back to Chemistry. Members who
    saved before that stamp existed fall back to the stored count (merged-away answers are in the archive)."""
    if stats.get('chemistry_saved_at'):return True
    activities=skills.get('activities') or {}
    if len(activities)>=onboarding.MIN_SORTED:return True
    archive=skills.get('activity_alias_archive') or {}
    return bool(activities) and len(activities)+len(archive)>=onboarding.MIN_SORTED

def invalid_basics(stats):
    """Validate persisted Stats, never infer them from a band, a draft or a completion flag."""
    invalid = []
    age = stats.get('age')
    if type(age) is not int or not 18 <= age <= 120:
        invalid.append('age')
    if stats.get('gender') not in onboarding.GENDERS_FOR_SIGNUP:
        invalid.append('gender')
    city = launch_cities.find(stats.get('city'))
    if not city or not city['enabled']:
        invalid.append('city')
    return invalid

def next_step(stats,skills):
    """0 Vision, 1 Stats, 2 Chemistry, 3 Verification: the first sign-up step not saved yet."""
    if stats.get('vision_schema_version')!=2:return 0
    if not stats.get('signup_stats_saved') or invalid_basics(stats):return 1
    return 3 if chemistry_done(stats,skills) else 2

UNFINISHED={0:('Vision','Finish Vision — choose your plan and save it.'),
            1:('Stats','Finish Stats — save your details.'),
            2:('Chemistry',f'Finish Chemistry — pick at least {onboarding.MIN_SORTED} activities.')}

def unfinished(step):
    """The sign-up step to finish before Verification, payment or DigiLocker, with the line the app shows."""
    if step not in UNFINISHED:return None
    name,message=UNFINISHED[step]
    return {'step':step,'name':name,'message':message}

def require_profile_complete(conn,uid):
    """Recheck Basics even for older profiles and already submitted signups."""
    user,stats=parts(conn,uid)
    editable = stats.get('signup_version') == VERSION and not stats.get('signup_submitted')
    if editable:
        missing = unfinished(next_step(stats, db.load_json_field(user['skills_json'], {})))
        if missing:
            raise ApiError('signup_incomplete', missing['message'], 409)
    else:
        invalid = invalid_basics(stats)
        if invalid:
            raise ApiError('signup_incomplete', 'Missing or invalid ' + ', '.join(invalid) +
                           '. Contact support to correct your profile.', 409)

def progress(conn,uid):
    """Fix 1: the sign-up step still to save (read only, no catalogue lists), for the Verification summary."""
    user,stats=parts(conn,uid)
    modern=stats.get('signup_version')==VERSION
    submitted=bool(stats.get('signup_submitted'))
    step=next_step(stats,db.load_json_field(user['skills_json'],{}))
    return {'modern':modern,'submitted':submitted,'next_step':step,'unfinished':unfinished(step) if modern and not submitted else None}

def state(conn,uid):
    user,stats=parts(conn,uid)
    modern=stats.get('signup_version')==VERSION
    draft=db.fetch_one(conn,'EnrollmentDraft',id=uid)
    payload=db.load_json_field(draft['payload_json'],{}) if draft else {}
    claims=Protection().open(payload['identity_claims']) if payload.get('identity_claims') else {}
    import verified_identity
    identity=verified_identity.owner_identity(conn,uid)
    tidy=stats_edit.tidy(stats,onboarding.STAT_OPTIONS)   # dec3 phone fixes: the shapes the app shows and sends back
    values={k:tidy.get(k) for k in FIELDS}
    values.update(name=identity['name'] if identity else claims.get('name',''),dob=identity['dob'] if identity else claims.get('dob',''),
        age=identity['age'] if identity else stats.get('declared_age',stats.get('age','')),
        boundary=evolution_service.profile_boundary(conn,uid),gender=stats.get('gender',''),city=stats.get('city',''),health=stats.get('health_shared',{}))
    skills=db.load_json_field(user['skills_json'],{})
    step=next_step(stats,skills)
    return {'version':VERSION,'modern':modern,'next_step':step,'unfinished':unfinished(step) if modern else None,'submitted':bool(stats.get('signup_submitted')),'admitted':launch_controls.cleared(effective_status(user['bgv_status'], stats)) and user['journey_state']=='dating',
        'verification_required':not launch_controls.checks_skipped(),'verification_paused':launch_controls.bgv_paused(),
        'gender_confirmed':bool(identity and identity.get('gender')),'identity_confirmed':bool(identity),'age_discrepancy':bool(stats.get('identity_age_discrepancy')),'values':values,'options':options()}

def save_stats(conn,uid,body,clock=None):
    body=dict(body)
    boundary=body.pop("boundary",evolution_service.UNCHANGED)
    modern_fields={'age','gender','city','fields','health'}
    legacy_fields={'name','dob','gender','city','fields','health'}
    modern=set(body)==modern_fields
    if not modern and set(body)!=legacy_fields:
        raise ApiError('validation_error','Provide age, gender, city and your declared details.')
    if modern:
        age=body['age']
        if type(age) is not int or not 18<=age<=120:
            raise ApiError('validation_error','Enter your age as a whole number from 18 to 120.')
    else:
        # Existing installed clients can finish signup during the release rollout.
        # Client answer 2: name is deprecated and never required (DigiLocker supplies it).
        if body['name'] is not None and (not isinstance(body['name'],str) or len(body['name'].strip())>200):
            raise ApiError('validation_error','Name must be at most 200 characters, or left blank.')
        try:
            born=date.fromisoformat(body['dob']);today=date.today()
            age=today.year-born.year-((today.month,today.day)<(born.month,born.day))
            if age<18 or age>120:raise ValueError()
        except (TypeError,ValueError):raise ApiError('validation_error','Enter a valid date of birth. You must be 18 or older.')
    city=launch_cities.find(body['city'])
    if not city or not city['enabled']:raise ApiError('launch_city_required','Choose an available launch city.')
    if body['gender'] not in onboarding.GENDERS_FOR_SIGNUP:raise ApiError('validation_error','Choose your gender for matching.')
    fields=body['fields']
    if type(fields) is not dict or set(fields)-FIELDS-RETIRED_FIELDS:raise ApiError('validation_error','Unknown Stats field.')
    clean={}
    # dec3 phone fixes (owner, 3 Dec): the app sends the whole form, so an answer the member
    # did not change is never refused (it was saved before, perhaps under an older option
    # list); it is kept in its tidy shape. Only changed choices are
    # checked, each with its own message.
    _,saved_stats=parts(conn,uid)
    saved=stats_edit.tidy(saved_stats,onboarding.STAT_OPTIONS)
    problems=[]
    for key,value in fields.items():
        if value is None or value=='' or value==[]:continue
        if key in RETIRED_FIELDS:continue
        if key=='employment_category' and value=='Freelancer':value='Self-employed'
        if key in stats_edit.CHOICE_LABELS:
            if stats_edit.same_answer(value,saved_stats.get(key)) or stats_edit.same_answer(value,saved.get(key)):
                if saved.get(key):clean[key]=saved[key]
                continue
            problem=stats_edit.check_choice(key,value,onboarding.STAT_OPTIONS[key])
            if problem:problems.append(problem);continue
            clean[key]=[value] if isinstance(value,str) else list(value)
            continue
        if key == 'neighbourhoods':
            clean[key]=neighbourhood_catalog.validate(city['name'],value)
        elif key in TEXT_FIELDS:
            if not isinstance(value,str) or len(value)>200:raise ApiError('validation_error',key+' must be up to 200 characters.')
            clean[key]=value.strip()
        elif key in MULTI:
            if type(value) is not list or any(type(v) is not str or v not in onboarding.STAT_OPTIONS[key] for v in value) or len(set(value))!=len(value):raise ApiError('validation_error','Choose listed '+key+' options.')
            if value:clean[key]=value
        elif key in onboarding.STAT_RANGES:
            lo,hi=onboarding.STAT_RANGES[key]
            if type(value) is not int or not lo<=value<=hi:raise ApiError('validation_error',key+' must be a whole number in the listed range.')
            clean[key]=value
        elif key in onboarding.STAT_OPTIONS:
            if type(value) is not str or value not in onboarding.STAT_OPTIONS[key]:raise ApiError('validation_error','Choose a listed '+key+' option.')
            clean[key]=value
    if problems:raise ApiError('validation_error','; '.join(p.rstrip('.') for p in problems)+'.')
    if clean.get('marital_history')==stats_edit.NEVER_MARRIED:clean['has_children']='No'   # dec3: never married = no children
    health=body['health']
    if type(health) is not dict or set(health)!={'disclosure','categories','note','consent'} or health['disclosure'] not in ('undisclosed','none','shared') or type(health['consent']) is not bool:raise ApiError('validation_error','Choose whether to disclose health/accessibility details.')
    if health['disclosure']=='shared' and not health['consent']:raise ApiError('consent_required','Confirm consent to share your health/accessibility details.')
    shared,_=profile_choices.validate({'categories':health['categories'] if health['disclosure']=='shared' else [],'share_health':health['disclosure']=='shared' and health['consent'],'note':health['note'] if health['disclosure']=='shared' else '', 'openness':'any','open_categories':[],'include_undisclosed':True})
    shared['disclosure']=health['disclosure']
    import verified_identity
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        user,stats=parts(conn,uid)
        if stats.get('signup_version')!=VERSION or stats.get('signup_submitted'):raise ApiError('signup_closed','Use profile editing for an existing submitted profile.',409)
        if user.get('active_bgv_case_id') and stats.get('city')!=city['name']:
            if db.fetch_all(conn,'DigiLockerSession',user_id=uid) or db.fetch_all(conn,'BgvRequest',user_id=uid):raise ApiError('market_locked','Your verification has started for this city. Contact support to change it.',409)
            user['active_bgv_case_id']=None
        for field in FIELDS:stats.pop(field,None)
        if clean.get('has_children')!='Yes':stats.pop('children_count',None)   # bug-children: No clears a stale count
        if boundary is not evolution_service.UNCHANGED:
            evolution_service.save_profile_boundary(conn,uid,boundary,clock)
        # A delayed save from an older phone must not undo verified Basics.
        identity=verified_identity.owner_identity(conn,uid)
        if identity and not modern and (((body['name'] or '').strip() not in ('',identity['name'])) or body['dob']!=identity['dob']):raise ApiError('identity_owned_field','Your name and DOB are set by confirmed DigiLocker details.',409)
        confirmed_gender=(identity or {}).get('gender')
        declared=stats.get('declared_gender',body['gender']) if confirmed_gender else body['gender']
        stats.update(clean,declared_age=age,declared_gender=declared,health_shared=shared,city=city['name'],gender=confirmed_gender or body['gender'],signup_stats_saved=True,age=identity['age'] if identity else age,age_band=onboarding.age_band_for(identity['age'] if identity else age))
        user['stats_json']=json.dumps(stats,ensure_ascii=False)
        import matching   # client answer 5: REACH filters follow the Stats just given (only ever adds)
        prefs = matching.unlock_levers_for(db.load_json_field(user.get('preferences_json'),{}),stats)
        if saved_stats.get('city') != stats.get('city'):
            import meeting_area
            meeting_area.clear_filter(prefs)
        user['preferences_json']=json.dumps(prefs,ensure_ascii=False)
        db.insert_row(conn,'User',user)
        draft=db.fetch_one(conn,'EnrollmentDraft',id=uid)
        payload=db.load_json_field(draft['payload_json'],{})
        if not modern:
            payload['identity_claims']=Protection().seal({'name':(body['name'] or '').strip(),'dob':body['dob']})
        draft.update(payload_json=json.dumps(payload),revision=draft['revision']+1);db.insert_row(conn,'EnrollmentDraft',draft)
    if not launch_controls.checks_skipped():   # the market's verification plan is only needed for checks
        import signup_markets
        signup_markets.ensure(conn,uid)
    return state(conn,uid)

def admit_without_checks(conn,uid):
    """Checks off (launch_controls 'skip'): a submitted sign-up goes straight to the live app as 'skipped', never 'verified'.
    Idempotent; a check that already came back 'unverifiable' is left for support."""
    import verified_identity
    marks=','.join('?' for _ in launch_controls.SKIPPABLE)
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        # Also cover encrypted results recorded before the account status was set on failure.
        if verified_identity.underage_result(conn,uid):
            auth_sessions.sql(conn,'UPDATE "User" SET bgv_status=? WHERE id=?',('unverifiable',uid))
            return
        if invalid_basics(parts(conn,uid)[1]):return
        auth_sessions.sql(conn,"UPDATE \"User\" SET bgv_status=?,journey_state=? WHERE id=? AND journey_state IN ('onboarding','dating') AND bgv_status IN ("+marks+")",
            (launch_controls.SKIPPED,'dating',uid,*launch_controls.SKIPPABLE))

def avatar_ready(conn, uid):
    """Share the acceptance requirement across submission and final approval."""
    import avatar_service
    avatar = avatar_service.row(conn, uid)
    if avatar and avatar.get('protected_selected'):
        return True
    return not avatar_service.enabled() and not (avatar and avatar['state'] in AVATAR_HOLD)


def reconcile(conn,uid):
    if launch_controls.bgv_paused():return
    user,stats=parts(conn,uid)
    if stats.get('signup_version')!=VERSION or not stats.get('signup_submitted') or user['bgv_status']=='verified':return
    if launch_controls.checks_skipped():
        if user['bgv_status'] in launch_controls.SKIPPABLE:
            admit_without_checks(conn,uid)
        elif user['bgv_status']==launch_controls.SKIPPED:
            import verified_identity
            if verified_identity.underage_result(conn,uid):admit_without_checks(conn,uid)
        return
    import verified_identity,liveness_secure_service,verification_payment
    identity=verified_identity.owner_identity(conn,uid)
    if not identity or identity['age']<18 or not verification_payment.view(conn,uid)['can_begin']:return
    face=liveness_secure_service.row(conn,uid)
    if not face or face['state']!='matched' or face['digilocker_session_id']!=stats.get('identity_session_id'):return
    case=db.fetch_one(conn,'BgvCase',id=user.get('active_bgv_case_id'))
    if not case or case['environment']!=stats.get('identity_environment'):return
    ids={r['id'] for r in db.fetch_all(conn,'BgvCaseCheck',case_id=user.get('active_bgv_case_id'))}
    source=db.fetch_one(conn,'DigiLockerSession',id=stats.get('identity_session_id'))
    if not source or source.get('case_check_id') not in ids:return
    # quick-fixes item 15: which background checks must pass comes from the owner's Verification rules (one
    # module, verification_rules); the defaults are the rule this replaced: court + FIR required, employment
    # required for Salaried members, an owner Satisfied (or, for employment, Waive) settles a check.
    import verification_rules
    rules=verification_rules.current(conn)['rules']
    member=verification_rules.member_states(conn,[{**user,'stats_json':json.dumps(stats)}])[uid]
    if verification_rules.blocking(rules,stats,member['states'],member['final_approved']):return
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        if verified_identity.underage_result(conn,uid) or not avatar_ready(conn, uid):return
        if invalid_basics(parts(conn,uid)[1]):return
        # A member admitted while BGV was off ('skipped') is verified where they are in the journey.
        changed=auth_sessions.sql(conn,'''UPDATE "User" SET bgv_status=?,journey_state=CASE WHEN journey_state='onboarding' THEN 'dating' ELSE journey_state END
            WHERE id=? AND (journey_state='onboarding' OR bgv_status='skipped') AND bgv_status<>'verified' ''',('verified',uid))
        if getattr(changed,'rowcount',0)==1:
            # quick-fixes bug 5: remember when the member was approved, for "Approved <date>" on Verification.
            import timestamps
            user,stats=parts(conn,uid);stats['verified_at']=timestamps.utc_now_iso()
            auth_sessions.sql(conn,'UPDATE "User" SET stats_json=? WHERE id=?',(json.dumps(stats,ensure_ascii=False),uid))
            import push_service   # push batch: "Your verification is complete."
            push_service.notify(conn,uid,'verification_done','admitted')

AVATAR_HOLD=('queued','submitting','ready')   # same as the app's AVATAR_HOLD: options still being made or chosen
DIGILOCKER_RUNNING=('creating','retrieving')  # same as the app's DOCUMENT_WORK hold

def ready_to_submit(conn,uid):
    """True when a finished sign-up can be submitted for the member, exactly as the app's Verification handoff
    would: checks on and not paused, modern and not yet submitted, Vision/Stats/Chemistry saved, verification
    paid, Aadhaar identity confirmed, live face matched, avatar accepted (when avatars are on) and nothing
    (DigiLocker, face, avatar) still running."""
    if not launch_controls.bgv_enabled():return False   # checks off/paused: the member submits from the last step
    user,stats=parts(conn,uid)
    if stats.get('signup_version')!=VERSION or stats.get('signup_submitted'):return False
    if next_step(stats,db.load_json_field(user['skills_json'],{}))<3:return False
    import verification_payment,verified_identity,liveness_secure_service
    if verified_identity.underage_result(conn,uid):return False
    if not verification_payment.view(conn,uid)['can_begin']:return False
    if not verified_identity.owner_identity(conn,uid):return False
    face=liveness_secure_service.row(conn,uid)
    if not face or face['state']!='matched':return False
    if not avatar_ready(conn, uid):return False
    from verification_progress import stalled   # a stuck session is the team's, not running (as in the app)
    if any(r.get('state') in DIGILOCKER_RUNNING and not stalled(r) for r in db.fetch_all(conn,'DigiLockerSession',user_id=uid)):return False
    return True

def submit_if_ready(conn,uid):
    """Fix 6: submit a finished sign-up on the server. Before this only the app submitted, and only while the
    member sat on the Verification step, so a member who accepted the avatar (or whose last check finished)
    after leaving that screen or closing the app stayed 'declared' with signup_submitted unset, and reconcile()
    returned early for them forever. Idempotent (complete() re-checks everything under the member's row lock
    and a submitted sign-up is never submitted twice). Returns True when it submitted; never raises ApiError:
    anything complete() refuses is left for the next trigger."""
    if not ready_to_submit(conn,uid):return False
    try:
        complete(conn,uid)
    except ApiError:
        return False
    return True

def settle(conn,uid):
    """Submit if ready, else reconcile. Called on /signup/state, avatar accept and when a BGV check settles."""
    if not submit_if_ready(conn,uid):   # complete() reconciles itself
        reconcile(conn,uid)

def settle_quietly(conn,uid):
    """settle() for a read path: a failure is logged and rolled back, never shown to the member; the next
    open (or the worker) tries again."""
    try:
        settle(conn,uid)
    except ApiError as exc:
        if exc.status==404:raise   # no account: the state read gives the same answer
        import logging
        logging.getLogger('dhashu.signup').warning('signup settle skipped code=%s',exc.code)
    except Exception as exc:   # noqa: BLE001 - the state read below still answers
        import contextlib
        with contextlib.suppress(Exception):
            conn.rollback()
        import provider_failure
        provider_failure.step_failed('bgv','reconcile',exc,uid,'unchanged')

def complete(conn,uid):
    import verified_identity
    if verified_identity.underage_result(conn,uid):
        raise ApiError('underage',verified_identity.UNDERAGE_MESSAGE,403)
    snapshot=state(conn,uid)
    if not snapshot['modern']:raise ApiError('signup_incomplete','Complete Vision, Stats and Chemistry first.',409)
    if snapshot['unfinished']:raise ApiError('signup_incomplete',snapshot['unfinished']['message'],409)
    import verification_payment
    if launch_controls.bgv_enabled():
        verification_payment.require_paid(conn,uid)
        if not snapshot['identity_confirmed']:raise ApiError('identity_required','Complete Aadhaar verification first.',409)
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        require_profile_complete(conn,uid)
        if launch_controls.bgv_enabled() and not avatar_ready(conn, uid):
            raise ApiError('avatar_required', 'Choose and accept your avatar before finishing verification.', 409)
        user,stats=parts(conn,uid);stats['signup_submitted']=True
        user.update(stats_json=json.dumps(stats),bgv_status='pending' if user['bgv_status']=='declared' else user['bgv_status']);db.insert_row(conn,'User',user)
        draft=db.fetch_one(conn,'EnrollmentDraft',id=uid)
        if draft and not draft.get('completed_at'):
            draft.update(completed_at=str(auth_sessions.now()),revision=draft['revision']+1);db.insert_row(conn,'EnrollmentDraft',draft)
    reconcile(conn,uid)
    return state(conn,uid)

def register(api,get_db,get_clock=None):
    def actor():
        if not current_app.config.get('AUTH_ENABLED') or not request.headers.get('Authorization','').startswith('Bearer ') or not getattr(g,'auth_session',None):raise ApiError('secure_auth_required','Sign in with your own phone and OTP to manage signup.',403)
        return g.api_user['user_id']
    @api.get('/signup/state')
    def signup_state():
        settle_quietly(get_db(),actor())
        return jsonify(state(get_db(),actor()))
    @api.get('/signup/state/lite')
    def signup_state_lite():
        # perf-static: the same state without the shared lists, which the app reads once
        # from GET /api/v1/catalog/signup-options (ETag-cached) instead of on every call.
        settle_quietly(get_db(),actor())
        return jsonify({k:v for k,v in state(get_db(),actor()).items() if k!='options'})
    @api.put('/signup/stats')
    def signup_stats():
        body=json_object(required={'gender','city','fields','health'},optional={'age','name','dob','boundary'})
        return jsonify(save_stats(get_db(),actor(),body,get_clock() if get_clock and "boundary" in body else None))
    @api.post('/signup/complete')
    def signup_complete():
        json_object();return jsonify(complete(get_db(),actor()))
