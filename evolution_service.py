"""Profile evolution shared by web and JSON adapters, without provider calls."""
from contextlib import contextmanager
import json
import math
import uuid
import db
import auth_sessions
import stats_edit
import onboarding
import matching
import chemistry
import vision
import vision_plans
import bgv
from api_contract import ApiError


@contextmanager
def transaction(conn, uid=None, cid=None, lid=None):
    """perf-rowlock: lock this member's User row (and, for couple flows, the
    partner's: cid = Couple id, lid = LockIn id), the same sorted row locks
    dating/planning transitions take. That closes the edit/lock-in races without
    the old table-wide LOCK TABLE "User", which serialised every member.
    Member-independent jobs (e.g. expired-data purges) pass no ids."""
    with auth_sessions.transaction(conn), db.defer_commits(conn):
        members = [uid]
        if cid:
            couple = db.fetch_one(conn, 'Couple', id=cid)
            if couple:
                members += [couple['partner_a_id'], couple['partner_b_id']]
        if lid:
            pair = db.fetch_one(conn, 'LockIn', id=lid)
            if pair:
                members += [pair['user_a'], pair['user_b']]
        db.lock_user_rows(conn, *members)
        yield


def text(value, field, maximum=4000):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ApiError('validation_error', f'{field} must be nonempty text up to {maximum} characters.')
    return value.strip()


def hours(clock):
    return (clock.week-1)*168 + clock.day_index*24 + clock.hour


UNCHANGED = object()


def profile_boundary(conn, uid):
    row = db.fetch_one(conn, 'ChemistryEntry', user_id=uid, key='physical_boundary')
    return row['value'] if row and row['value'] in chemistry.PHYSICAL_BOUNDARY_OPTIONS else ''


def save_profile_boundary(conn, uid, boundary, clock):
    """Use the caller’s locked transaction for both signup and profile edits."""
    key = 'physical_boundary'
    if boundary == '':
        auth_sessions.sql(conn, 'DELETE FROM "ChemistryEntry" WHERE user_id=? AND key=?', (uid, key))
    elif boundary in chemistry.PHYSICAL_BOUNDARY_OPTIONS:
        old = db.fetch_one(conn, 'ChemistryEntry', user_id=uid, key=key)
        db.insert_row(conn, 'ChemistryEntry', {'id':old['id'] if old else f'{uid}:{key}',
            **chemistry.set_entry(uid, key, boundary, str(clock if clock is not None else auth_sessions.now()), hours(clock) if clock is not None else None)})
    else:
        raise ApiError('validation_error', 'Choose a listed greeting or leave it blank.')


def save_stats(conn, uid, submitted, situation, clock, strict=False, health=None, boundary=UNCHANGED):
    with transaction(conn, uid):
        row = db.fetch_one(conn, 'User', id=uid)
        state = situation()
        stored = db.load_json_field(row['stats_json'], {})
        # Up to two religions/ethnicities, never married = no
        # children, applied to what is stored as well (repaired on this save, no migration).
        stats = stats_edit.tidy(onboarding.normalise_stats(stored), onboarding.STAT_OPTIONS)
        ver_rows = db.fetch_all(conn, 'Verification', user_id=uid)
        verified_fields = stats_edit.verified_field_set(ver_rows)
        changes, refused, errors, reopened = [], [], [], []
        if strict and (type(submitted) is not dict or (not submitted and health is None and boundary is UNCHANGED) or set(submitted)-set(stats_edit.ALL_FIELDS)):
            raise ApiError('validation_error', 'Provide known stats fields only.')
        if boundary is not UNCHANGED:
            save_profile_boundary(conn, uid, boundary, clock)
            if not submitted and health is None:
                return {'saved':['Personal boundary'], 'refused':[], 'errors':[], 'reopened':[]}
        for field in stats_edit.ALL_FIELDS:
            if field not in submitted:
                continue
            if field=='age' and stored.get('identity_session_id'):
                raise ApiError('identity_owned_field','Age is set from your confirmed DigiLocker date of birth.',409)
            raw = submitted[field]
            if strict:
                if field in onboarding.MULTI_VALUE_STATS:
                    if raw is not None and (type(raw) is not list or any(not isinstance(v,str) for v in raw)):
                        raise ApiError('validation_error', field+' must be an array of strings or null.')
                elif field in onboarding.STAT_RANGES:
                    if raw is not None and (type(raw) not in (int,float) or not math.isfinite(raw) or int(raw)!=raw):
                        raise ApiError('validation_error', field+' must be a whole number or null.')
                elif raw is not None and not isinstance(raw,str):
                    raise ApiError('validation_error', field+' must be text or null.')
                if isinstance(raw,str) and len(raw)>500:
                    raise ApiError('validation_error', field+' is too long.')
                raw = str(raw) if type(raw) in (int,float) else raw
            if field == 'employment_category' and raw == 'Freelancer':
                raw = 'Self-employed'
            if field in stats_edit.CHOICE_LABELS and isinstance(raw, list):
                # Only a CHANGED answer is checked; an unchanged one is never refused.
                if stats_edit.same_answer(raw, stats.get(field)):
                    continue
                problem = stats_edit.check_choice(field, raw, onboarding.STAT_OPTIONS[field])
                if problem:
                    errors.append(problem); continue
            got = stats_edit.coerce(field, raw, onboarding.STAT_RANGES, onboarding.MULTI_VALUE_LIMIT)
            if field in ('employment_category','share_verification_summary') and got['value'] is not None and got['value'] not in onboarding.STAT_OPTIONS[field]:
                errors.append(field+' must be one of the listed choices.');continue
            if not got['ok']:
                errors.append(got['error']); continue
            before, after = stats.get(field), got['value']
            if ('' if before is None else str(before)) == ('' if after is None else str(after)):
                continue
            if not stats_edit.editable(field,state,verified_now=field in verified_fields)['editable']:
                refused.append(field); continue
            changes.append((field,before,after))
            if field in verified_fields:
                reopened.append(field)
            if after is None:
                stats.pop(field,None)
            else:
                stats[field]=after
        # dec3 phone fixes: "Never married" answers "Already have children?" with No.
        if stats.get('marital_history') == stats_edit.NEVER_MARRIED and stats.get('has_children') != 'No'                 and stats_edit.editable('has_children', state, verified_now=False)['editable']:
            changes.append(('has_children', stats.get('has_children'), 'No'))
            stats['has_children'] = 'No'
        # round4-fixes-spec.md §5: a count only means something alongside
        # "Yes". Saying "No" clears a stale count; naming a count while
        # the answer is not "Yes" is refused, not silently dropped.
        if stats.get('has_children') != 'Yes' and 'children_count' in stats:
            stale = stats.pop('children_count')
            if 'children_count' in submitted and submitted['children_count'] not in (None, ''):
                errors.append('Number of children only applies if you already have children.')
            else:
                changes.append(('children_count', stale, None))
        if strict and (errors or refused):
            raise ApiError('stats_held' if refused else 'validation_error', '; '.join(errors+(['Held fields: '+', '.join(refused)] if refused else [])),409 if refused else 400)
        if health is not None:
            # Saved with the other edits, never in the partner-visible StatChange log.
            stats['health_shared']=health
        if changes or stats != stored:
            row['stats_json']=json.dumps(stats,ensure_ascii=False)
            row['preferences_json']=json.dumps(matching.unlock_levers_for(db.load_json_field(row['preferences_json'],{}),stats),ensure_ascii=False)
            db.insert_row(conn,'User',row)
            if stats_edit.discloses_to_partner(state):
                for field,before,after in changes:
                    db.insert_row(conn,'StatChange',{'id':uuid.uuid4().hex,**stats_edit.change_record(uid,field,before,after,str(clock))})
            # A field that WAS verified just moved under the person's own
            # hand — the badge is not honest any more until BGV looks at
            # the new value. Re-open it the same way stats_reverify()
            # already does (in_review, not pending) rather than inventing
            # a second re-check pathway.
            for field in reopened:
                key = stats_edit.bgv_field(field)
                existing = next((r for r in ver_rows if r['field']==key), None)
                db.insert_row(conn,'Verification',{
                    **(dict(existing) if existing else {'id': f'{uid}:{key}'}),
                    'user_id': uid, 'field': key, 'status': bgv.IN_REVIEW,
                    'note': 'Re-opened: value changed by user.', 'updated_at': str(clock),
                })
        return {'saved':[onboarding.STAT_LABELS.get(k,k) for k,_,_ in changes], 'refused':[onboarding.STAT_LABELS.get(k,k) for k in refused], 'errors':errors,
                'reopened':[onboarding.STAT_LABELS.get(k,k) for k in reopened]}


def save_activities(conn,uid,activities,custom_activities=None,partner_any=None):
    import chemistry_choices,activity_catalog
    with transaction(conn, uid):
        row=db.fetch_one(conn,'User',id=uid)
        previous=db.load_json_field(row['skills_json'],{})
        custom_activities=custom_activities if custom_activities is not None else [x for x in previous.get('custom_activities',[]) if x in (activities or {})]
        partner_any=partner_any if partner_any is not None else [x for x in previous.get('partner_any',[]) if x in (activities or {})]
        # A formerly custom activity may now be curated. Keep its answer and
        # indifference setting while removing only the obsolete custom marker.
        if type(custom_activities) is list:
            custom_activities=[x for x in custom_activities if x not in onboarding.ACTIVITIES]
        clean=chemistry_choices.validate(activities,custom_activities,partner_any)
        skills=onboarding.build_skills(clean['activities'])
        skills.update(custom_activities=clean['custom_activities'],partner_any=clean['partner_any'])
        skills['activity_alias_archive']=previous.get('activity_alias_archive',{})
        activity_catalog.queue(conn,clean['custom_activities'])
        skills=activity_catalog.normalize(skills,activity_catalog.aliases(conn))
        row['skills_json']=json.dumps(skills,ensure_ascii=False)
        # admin-fixes (feature A): the "Chemistry saved" sign-up milestone, recorded the first time enough
        # activities are sorted. Members who saved before 2 Dec 2026 have no time: the funnel says unknown.
        stats=db.load_json_field(row.get('stats_json'),{}) or {}
        if len(clean['activities'])>=onboarding.MIN_SORTED and not stats.get('chemistry_saved_at'):
            import time
            stats['chemistry_saved_at']=int(time.time())
            row['stats_json']=json.dumps(stats,ensure_ascii=False)
        db.insert_row(conn,'User',row)


def save_entry(conn,uid,key,value,clock,guard):
    allowed=(*chemistry.MANDATORY_KEYS,*chemistry.INTIMACY_MANDATORY_KEYS)
    if not isinstance(key,str) or key not in allowed:
        raise ApiError('validation_error','Unknown chemistry key.')
    value=text(value,'value')
    options={'physical_boundary':chemistry.PHYSICAL_BOUNDARY_OPTIONS,'intimacy_pace':chemistry.INTIMACY_PACE_OPTIONS,'health_openness':chemistry.HEALTH_OPENNESS_OPTIONS}
    if key in options and value not in options[key]:
        raise ApiError('validation_error','Choose a listed option.')
    with transaction(conn, uid):
        guard(key)
        old=db.fetch_one(conn,'ChemistryEntry',user_id=uid,key=key)
        if old and old['value']==value:
            return
        db.insert_row(conn,'ChemistryEntry',{'id':f'{uid}:{key}',**chemistry.set_entry(uid,key,value,str(clock),hours(clock))})


def _vision_replay_or_conflict(conn,table,rid,content):
    """Client-supplied opaque request ID makes append-only changes
    retry-safe. `content` is the row about to be inserted — an existing
    row at this id must match it exactly (an identical replay) or the
    request_id has been reused for something else, which is refused."""
    old=db.fetch_one(conn,table,id=rid)
    if old is None:
        return None
    if any(old.get(k)!=v for k,v in content.items()):
        raise ApiError('request_conflict','Request ID already used with different content.',409)
    return old


def _check_vision_editable(stats):
    if stats.get('vision_schema_version') == 2 and stats.get('vision_template') in vision_plans.FIXED_PLANS:
        raise ApiError('validation_error', 'Choose Custom together to edit your pillars.')


def add_vision_detail(conn,uid,body,clock):
    """round3-fixes-spec.md §7.2: "Add Detail" — a pillar or sub-selection
    not previously present. Writes the real vision_json (vision.add_detail()
    validates against the full four-pillar rule set) and a structured
    VisionEntry audit row in the same transaction.

    The request_id replay check runs BEFORE add_detail() — unlike the old
    free-text system, this one actually mutates vision_json, so a naive
    retry would see its own prior addition as already-present and be
    refused as redundant instead of replayed."""
    pillar=body.get('pillar')
    sub_selection=body.get('sub_selection')
    request_id=text(body.get('request_id'),'request_id',80)
    detail_text=sub_selection if sub_selection is not None else pillar
    rid=f'{uid}:{request_id}'
    with transaction(conn, uid):
        old=_vision_replay_or_conflict(conn,'VisionEntry',rid,{'element_key':pillar,'detail_text':detail_text})
        if old is not None:
            return old
        row=db.fetch_one(conn,'User',id=uid)
        vision_json=db.load_json_field(row['vision_json'],[])
        result=vision.add_detail(vision_json,pillar,sub_selection,
            emotional_required=vision.emotional_required(db.load_json_field(row['stats_json'],{})))
        if not result['ok']:
            raise ApiError('validation_error',result['error'])
        stats=db.load_json_field(row['stats_json'],{})
        _check_vision_editable(stats)
        if 'vision_template' in stats:
            stats['vision_template']='custom'
            stats['kids_intent']='want' if any(v['key']=='Kids' for v in result['vision_json']) else ('no' if stats.get('kids_intent')=='no' else 'undecided')
            row['stats_json']=json.dumps(stats)
        row['vision_json']=json.dumps(result['vision_json'],ensure_ascii=False)
        db.insert_row(conn,'User',row)
        db.insert_row(conn,'VisionEntry',{'id':rid,'user_id':uid,'element_key':pillar,
            'detail_text':detail_text,'added_at':str(clock),'parent_id':None})
        return db.fetch_one(conn,'VisionEntry',id=rid)


def apply_vision_preset(conn,uid,body,clock):
    if body.get('preset') != 'marriage':
        raise ApiError('validation_error','Unknown Vision preset.')
    request_id=text(body.get('request_id'),'request_id',80)
    rid=f'{uid}:{request_id}'
    content={'element_key':'Marriage','detail_text':'All pillars; Kids: Naturally; additive preset'}
    with transaction(conn, uid):
        old=_vision_replay_or_conflict(conn,'VisionEntry',rid,content)
        if old is not None:
            return old
        row=db.fetch_one(conn,'User',id=uid)
        result=vision.marriage_preset(db.load_json_field(row['vision_json'],[]))
        if not result['ok']:
            raise ApiError('validation_error',result['error'])
        stats=db.load_json_field(row['stats_json'],{})
        _check_vision_editable(stats)
        if 'vision_template' in stats:
            stats['vision_template']='custom'
            stats['kids_intent']='want' if any(v['key']=='Kids' for v in result['vision_json']) else ('no' if stats.get('kids_intent')=='no' else 'undecided')
            row['stats_json']=json.dumps(stats)
        row['vision_json']=json.dumps(result['vision_json'],ensure_ascii=False)
        db.insert_row(conn,'User',row)
        db.insert_row(conn,'VisionEntry',{'id':rid,'user_id':uid,**content,'added_at':str(clock),'parent_id':None})
        return db.fetch_one(conn,'VisionEntry',id=rid)


def declare_vision_change(conn,uid,body,clock):
    """round3-fixes-spec.md §7.3: "Declare a Change" — add and/or remove
    sub-selections within an EXISTING pillar. Requires disclosure and an
    open RC window (vision.declare_change() enforces both), and the
    resulting full vision must still pass every §7.1 rule.

    The request_id replay check runs AFTER declare_change(), against the
    real from/to it computed — unlike add_detail(), re-applying the same
    add/remove twice is harmless (the second call is a no-op: the state
    it produces already matches), so there is no "already applied"
    rejection to race against."""
    pillar=body.get('pillar')
    add=body.get('add') or []
    remove=body.get('remove') or []
    request_id=text(body.get('request_id'),'request_id',80)
    rid=f'{uid}:{request_id}'
    with transaction(conn, uid):
        row=db.fetch_one(conn,'User',id=uid)
        vision_json=db.load_json_field(row['vision_json'],[])
        result=vision.declare_change(vision_json,pillar,add,remove,
            disclosed_to_partner=body.get('disclosed_to_partner') is True,clock=clock,
            emotional_required=vision.emotional_required(db.load_json_field(row['stats_json'],{})))
        if not result['ok']:
            code='disclosure_required' if 'disclosed' in result['error'] else (
                'change_window_closed' if 'Reality Check' in result['error'] else 'validation_error')
            status=409 if code!='validation_error' else 400
            raise ApiError(code,result['error'],status)
        from_value=', '.join(result['from']) or '(none)'
        to_value=', '.join(result['to']) or '(none)'
        old=_vision_replay_or_conflict(conn,'VisionChange',rid,
            {'element_key':pillar,'from_value':from_value,'to_value':to_value})
        if old is not None:
            return old
        stats=db.load_json_field(row['stats_json'],{})
        _check_vision_editable(stats)
        if 'vision_template' in stats:
            stats['vision_template']='custom'
            stats['kids_intent']='want' if any(v['key']=='Kids' for v in result['vision_json']) else ('no' if stats.get('kids_intent')=='no' else 'undecided')
            row['stats_json']=json.dumps(stats)
        row['vision_json']=json.dumps(result['vision_json'],ensure_ascii=False)
        db.insert_row(conn,'User',row)
        db.insert_row(conn,'VisionChange',{'id':rid,'user_id':uid,'element_key':pillar,
            'from_value':from_value,'to_value':to_value,'declared_at':str(clock),
            'disclosed_to_partner':1,'guru_conversation_id':None})
        return db.fetch_one(conn,'VisionChange',id=rid)
