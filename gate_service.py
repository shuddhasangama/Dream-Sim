"""Serialized mutual gate decisions, private answers and atomic relationship entry."""
import db,stage_gate,gate_conversation,journey,vision
import async_rehearsal
import chemistry
import expectations
import hashlib
import uuid
import ceremony
import after_date_service
from evolution_service import transaction,text,hours
from api_contract import ApiError


TOPICS = {
    'time_together': ('Time together','Would a weekly date work for you?'),
    'family_now': ('Family involvement','Are you comfortable involving family now?'),
    'resolve_conflict': ('Talking through conflict','Would you like to talk through disagreements the same day?'),
    'future_plans': ('Future plans','Are you ready to discuss long-term plans?'),
    'meet_friends': ('Meeting friends','Would you like to meet each other’s friends soon?'),
    'money_together': ('Money','Are you comfortable discussing money together?'),
}
CHOICES = ['Comfortable','It depends','Let’s discuss','Not ready yet']
QUICK = [{'key':k,'label':label,'text':prompt,'kind':'choice','options':CHOICES}
         for k,(label,prompt) in TOPICS.items()]


def questions_for(conn,lid):
    return stage_gate.STAGE_GATE_QUESTIONS + QUICK + [
        {'key':a['question_key'],'text':a['custom_question'],'kind':'text','category':'custom'}
        for a in db.fetch_all(conn,'GateAsk',pair_id=lid) if a.get('custom_question')]


def topic_proposal(current,uid):
    # Versioned IDs distinguish new, mutually reviewed lists from in-flight legacy rounds.
    if not current or not all(a['id'].startswith('topics:') for a in current):
        return None
    current.sort(key=lambda a:a['id'])
    return {'id':current[0]['id'].split(':')[1],
            'mine':current[0]['asked_by']==uid,
            'accepted':all(a.get('also_asked_by') for a in current)}


def review_topics(conn,uid,lid,gate,view,body,action,clock):
    previous=view['proposal']
    if gate['confirm_a'] or gate['confirm_b'] or (previous and previous['accepted']):
        raise ApiError('round_started','These topics are already agreed.',409)
    if view['asked'] and not previous:
        raise ApiError('round_started','Continue your existing conversation.',409)
    if body['proposal_id']!=(previous['id'] if previous else None):
        raise ApiError('stale_round','The topics changed. Refresh to review them.',409)
    asks=db.fetch_all(conn,'GateAsk',pair_id=lid,round_no=body['round'])
    if action=='accept-topics':
        if not previous or previous['mine']:
            raise ApiError('invalid_proposal','Only your partner can accept your proposal.',409)
        for ask in asks:
            db.insert_row(conn,'GateAsk',{**ask,'also_asked_by':uid})
        return
    keys=body['question_keys']
    custom=body.get('custom_question')
    if custom is not None:
        custom=text(custom,'custom_question',300)
    if (not isinstance(keys,list) or not 1<=len(keys)+bool(custom)<=3
            or any(not isinstance(k,str) or k not in (*TOPICS,'exclusivity_check') for k in keys)
            or len(set(keys))!=len(keys)):
        raise ApiError('validation_error','Choose one to three different topics.',400)
    rev=uuid.uuid4().hex
    for ask in asks:
        db.delete_row(conn,'GateAsk',ask['id'])
    for n,key in enumerate(keys+(['custom_'+rev] if custom else [])):
        db.insert_row(conn,'GateAsk',dict(id=f'topics:{rev}:{n}',pair_id=lid,round_no=body['round'],
            asked_by=uid,question_key=key,asked_at=str(clock),
            custom_question=custom if key.startswith('custom_') else None))


def state(conn,uid,lid,clock):
    pair=db.fetch_one(conn,'LockIn',id=lid)
    if not pair or uid not in (pair['user_a'],pair['user_b']):raise ApiError('not_found','Gate not found.',404)
    gate=db.fetch_one(conn,'StageGate',pair_id=lid)
    if not gate or gate['status']!='progressed':
        after_date_service.pair(conn,uid,lid)
    role='a' if uid==pair['user_a'] else 'b'
    other='b' if role=='a' else 'a'
    if not gate:return {'lock_in_id':lid,'gate':None,'questions':stage_gate.STAGE_GATE_QUESTIONS + QUICK}
    asks=db.fetch_all(conn,'GateAsk',pair_id=lid)
    current=[a for a in asks if a['round_no']==(gate.get('round_no') or 1)]
    proposal=topic_proposal(current,uid)
    keys=[a['question_key'] for a in current]
    rows={side:db.fetch_all(conn,'GateResponse',pair_id=lid,user_id=pair['user_'+side]) for side in ('a','b')}
    answers={side:{r['question_key']:r['readiness_scale'] or r['answer_text'] for r in rows[side]} for side in rows}
    shared_keys={r['question_key'] for r in rows[role] if r.get('share_with_partner')}
    analysis=stage_gate.analyze_gate(lid,rows['a'],rows['b'])
    # Guru prompts directed at a partner are private too.
    analysis['guru_prompts']=[p for p in analysis['guru_prompts'] if p['for']==role]
    def prerequisites(side):
        user=db.fetch_one(conn,'User',id=pair['user_'+side])
        result=vision.prerequisites_met(db.fetch_all(conn,'VisionEntry',user_id=user['id']),db.load_json_field(user['stats_json'],{}),db.fetch_all(conn,'ChemistryEntry',user_id=user['id']))
        # Signup and seeded profiles can have a valid Vision without an edit-history row.
        # Read the actual saved preferences; never manufacture an audit event.
        saved=db.load_json_field(user['vision_json'],[])
        if saved and vision.validate_pillars(vision._as_pillars(saved),vision.emotional_required(db.load_json_field(user['stats_json'],{})))['ok']:
            result['vision_met']=True
            result['met']=not result['stats_missing'] and not result['chemistry_missing']
        return result
    mine=prerequisites(role)
    entries=db.fetch_all(conn,'ChemistryEntry',user_id=uid)
    pace=next((r for r in entries if r['key']==expectations.PACE),{})
    at=pace.get('updated_at_hours')
    now=hours(clock)
    mine.update(pacing=expectations.state({r['key']:r['value'] for r in entries},at,now,relationship_review=gate['status']=='open'),
                stats_total=len(vision.MANDATORY_STATS_FIELDS),
                boundaries_total=len(chemistry.MANDATORY_KEYS)+len(chemistry.INTIMACY_MANDATORY_KEYS))
    questions=questions_for(conn,lid)
    lookup={q['key']:q for q in questions}
    report=gate_conversation.report(keys,answers['a'],answers['b'])
    for line in report['lines']:line['prompt']=lookup[line['key']]['text']
    test_reflection=async_rehearsal.enabled() and all(after_date_service.simulation_allowed(conn,pair['user_'+side]) for side in ('a','b'))
    now=hours(clock)
    if test_reflection and gate.get('reflection_ready_a') and gate.get('reflection_ready_b') and gate.get('answers_closed_at') is not None:
        now=max(now,gate['answers_closed_at']+gate_conversation.REFLECTION_HOURS)
    reflection=gate_conversation.reflection(gate.get('answers_closed_at'),now)
    reflection.update(test_mode=test_reflection,my_ready=bool(gate.get('reflection_ready_'+role)),partner_ready=bool(gate.get('reflection_ready_'+other)))
    return {'lock_in_id':lid,'gate':{'id':gate['id'],'status':gate['status'],'round':gate.get('round_no') or 1,
        'my_confirmed':bool(gate['confirm_'+role]),'partner_confirmed':bool(gate['confirm_'+other]),
        'my_entry_complete':after_date_service.complete(conn,uid,lid,ceremony.RELATIONSHIP_ENTRY),
        'partner_entry_complete':after_date_service.complete(conn,pair['user_'+other],lid,ceremony.RELATIONSHIP_ENTRY),
        'my_exclusivity_ack':bool(gate['exclusivity_ack_'+role]),'partner_exclusivity_ack':bool(gate['exclusivity_ack_'+other])},
        'proposal':proposal,
        'questions':questions,'asked':[{'key':k,'prompt':lookup[k]['text'],'kind':lookup[k]['kind'],'options':lookup[k].get('options',[]),
            'origin':next(('both' if a.get('also_asked_by') else 'you' if a['asked_by']==uid else 'partner') for a in asks if a['question_key']==k and a['round_no']==(gate.get('round_no') or 1))} for k in keys],
        'my_questions_submitted':any(uid in (a['asked_by'],a.get('also_asked_by')) and a['round_no']==(gate.get('round_no') or 1) for a in asks),
        'my_answers':answers[role],
        'my_sharing':{r['question_key']:bool(r.get('share_with_partner')) for r in rows[role]},
        'partner_answers':{r['question_key']:(r['readiness_scale'] or r['answer_text']) for r in rows[other]
            if r['question_key'] in keys and r.get('share_with_partner') and answers[role].get(r['question_key']) and answers[other].get(r['question_key'])
            and (not proposal or r['question_key'] in shared_keys)},
        'partner_answered':[k for k,v in answers[other].items() if v], 'report':report,
        'analysis':analysis,'reflection':reflection,
        'may_confirm':report['complete'] and reflection['may_commit'],
        'my_prerequisites':mine,'partner_prerequisites_met':prerequisites(other)['met'],
        # payments-verify: relationship entry, Rs 999 each; the agreement opens when both have paid.
        'payment':__import__('pay_service').status(conn,uid,'relationship_entry',lid)}


def action(conn,uid,lid,action,body,clock,today):
    with transaction(conn, uid, lid=lid):
        pair=db.fetch_one(conn,'LockIn',id=lid)
        if not pair or uid not in (pair['user_a'],pair['user_b']):raise ApiError('not_found','Gate not found.',404)
        gate=db.fetch_one(conn,'StageGate',pair_id=lid)
        cid='couple_'+'_'.join(sorted((pair['user_a'],pair['user_b'])))
        if action=='enter-relationship' and gate and gate['status']=='progressed':
            return {'couple_id':cid,'advanced':True}
        if action=='decline' and gate and gate['status']=='declined':return
        after_date_service.pair(conn,uid,lid)
        role='a' if uid==pair['user_a'] else 'b'
        if action=='raise':
            if gate:return
            db.insert_row(conn,'StageGate',{'id':'gate:'+lid,**stage_gate.open_gate(lid,'exclusivity_raised',str(clock),uid)})
            return
        if not gate or gate['status']!='open':raise ApiError('gate_closed','An open gate is required.',409)
        if type(body.get('round')) is not int or body['round']!=(gate.get('round_no') or 1):
            raise ApiError('stale_round','Use the current gate round.',409)
        view=state(conn,uid,lid,clock)
        if action in ('propose-topics','accept-topics'):
            return review_topics(conn,uid,lid,gate,view,body,action,clock)
        proposal=view['proposal']
        if proposal and (action=='ask' or (action!='decline' and not proposal['accepted'])):
            raise ApiError('round_started','Agree on your shared topics first. Refresh the conversation.',409)
        if action=='ask':
            keys=body.get('question_keys')
            custom=body.get('custom_question')
            if custom is not None:
                custom=text(custom,'custom_question',300)
            custom_key='custom_'+hashlib.sha256((lid+uid+str(body['round'])+(custom or '')).encode()).hexdigest()[:20] if custom else None
            known={q['key'] for q in stage_gate.STAGE_GATE_QUESTIONS}
            if type(keys) is not list or any(not isinstance(k,str) or k not in known for k in keys) or len(set(keys))!=len(keys):
                raise ApiError('validation_error','Choose unique known questions.')
            asks=db.fetch_all(conn,'GateAsk',pair_id=lid)
            own=[a['question_key'] for a in asks if uid in (a['asked_by'],a.get('also_asked_by')) and a['round_no']==body['round']]
            if own and set(keys+([custom_key] if custom_key else []))==set(own):return
            if own or gate['confirm_a'] or gate['confirm_b']:raise ApiError('round_started','Questions in this round are already recorded.',409)
            if not 1 <= len(keys)+bool(custom) <= 3:raise ApiError('validation_error','Choose one to three topics, including your custom question.')
            result=gate_conversation.validate_asks(keys,[a['question_key'] for a in asks if a['round_no']!=body['round']]) if keys else {'ok':True,'keys':[]}
            if not result['ok'] or len(result['keys'])!=len(keys):raise ApiError('validation_error',result.get('error') or 'Question already asked.')
            for key in keys:
                existing=next((a for a in asks if a['question_key']==key and a['round_no']==body['round']),None)
                if existing:
                    db.insert_row(conn,'GateAsk',{**existing,'also_asked_by':uid})
                    continue
                db.insert_row(conn,'GateAsk',{'id':f'{lid}:{body["round"]}:{key}','pair_id':lid,'round_no':body['round'],'asked_by':uid,'question_key':key,'asked_at':str(clock)})
            if custom_key:
                db.insert_row(conn,'GateAsk',{'id':f'{lid}:{body["round"]}:{custom_key}','pair_id':lid,'round_no':body['round'],'asked_by':uid,'question_key':custom_key,'custom_question':custom,'asked_at':str(clock)})
            gate['reflection_ready_a']=gate['reflection_ready_b']=0
            gate['answers_closed_at']=None
        elif action=='answer':
            key=body.get('question_key')
            question=next((q for q in questions_for(conn,lid) if q['key']==key),None)
            if not question or key not in [q['key'] for q in view['asked']]:raise ApiError('validation_error','Answer a question asked in this round.')
            share=body.get('share_with_partner',False)
            if type(share) is not bool:raise ApiError('validation_error','Choose whether to share your answer.')
            value=body.get('value')
            if question['kind']=='choice' and (not isinstance(value,str) or value.partition('\n')[0] not in CHOICES):
                raise ApiError('validation_error','Select one of the four answers.')
            if value is not None:
                value=text(value,'value')
                if question['kind']=='scale' and value not in question['options']:raise ApiError('validation_error','Choose a listed scale option.')
            old=db.fetch_one(conn,'GateResponse',pair_id=lid,user_id=uid,question_key=key)
            if old and (old['readiness_scale'] or old['answer_text'])==value and bool(old.get('share_with_partner'))==share:return
            if gate['confirm_a'] or gate['confirm_b']:raise ApiError('confirmation_frozen','Answers cannot change after confirmation.',409)
            row=stage_gate.submit_gate_response(lid,uid,'open_question' if key.startswith('custom_') or key in TOPICS else key,readiness_scale=value if question['kind']=='scale' else None,answer_text=value if question['kind']!='scale' else None)
            row['question_key']=key
            row['share_with_partner']=int(share)
            db.insert_row(conn,'GateResponse',{'id':f'{lid}:{uid}:{key}',**row})
            gate['reflection_ready_a']=gate['reflection_ready_b']=0
            gate['answers_closed_at']=hours(clock) if state(conn,uid,lid,clock)['report']['complete'] else None
        elif action=='reflection-ready':
            if not view['reflection']['test_mode']:raise ApiError('test_only','This action is only available in the enabled beta rehearsal.',403)
            if not view['report']['complete']:raise ApiError('answers_required','Both partners must answer every selected question first.',409)
            gate['reflection_ready_'+role]=1
        elif action=='confirm':
            if not view['may_confirm']:raise ApiError('reflection_required','Both partners must answer and complete the reflection interval.',409)
            if stage_gate.has_unresolved_exclusivity_mismatch(view['analysis']):raise ApiError('exclusivity_mismatch','Resolve exclusivity expectations first.',409)
            gate['confirm_'+role]=1
            if 'acknowledged' in body:
                if body['acknowledged'] is not True:
                    raise ApiError('validation_error','Explicit acknowledgement required.')
                gate['exclusivity_ack_'+role]=1
        elif action=='decline':gate=stage_gate.resolve_gate(gate,'declined',str(clock))
        elif action=='exclusivity-ack':
            if body.get('acknowledged') is not True:raise ApiError('validation_error','Explicit acknowledgement required.')
            gate['exclusivity_ack_'+role]=1
        elif action=='enter-relationship':
            if not gate['confirm_a'] or not gate['confirm_b'] or not view['may_confirm']:
                raise ApiError('mutual_confirmation_required','Both partners must confirm the reflected gate.',409)
            if not all(gate[k] for k in ('exclusivity_ack_a','exclusivity_ack_b','consent_a','consent_b','biometric_a','biometric_b')):
                raise ApiError('agreement_required','Both partners must acknowledge exclusivity and complete entry agreements.',409)
            for user in (pair['user_a'],pair['user_b']):
                if db.fetch_one(conn,'User',id=user)['journey_state']!='dating' or not __import__('launch_controls').cleared(db.fetch_one(conn,'User',id=user)['bgv_status']):
                    raise ApiError('stage_conflict','Both verified partners must still be Dating.',409)
            if db.fetch_one(conn,'Couple',id=cid):raise ApiError('existing_couple','An existing couple requires its re-entry flow.',409)
            result=journey.enter_relationship(conn,cid,pair['user_a'],pair['user_b'],lockin_id=lid,gate=gate,
                gate_analysis=view['analysis'],prerequisites={'met':view['my_prerequisites']['met'] and view['partner_prerequisites_met']},
                exclusivity_ack_a=True,exclusivity_ack_b=True,consent_a=True,consent_b=True,biometric_a=True,biometric_b=True,
                vision_entries_for_couple=db.fetch_all(conn,'VisionEntry',user_id=pair['user_a'])+db.fetch_all(conn,'VisionEntry',user_id=pair['user_b']),today=today)
            if not result['advanced']:raise ApiError('entry_prerequisites',result['reason'],409)
            db.insert_row(conn,'StageGate',stage_gate.resolve_gate(gate,'progressed',str(clock)))
            return result
        else:raise ApiError('not_found','Unknown gate action.',404)
        db.insert_row(conn,'StageGate',gate)
