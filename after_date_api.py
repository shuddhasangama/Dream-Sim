"""Allowlisted after-date reads and explicit actions."""
from flask import g,jsonify
import db,ceremony,escalations,invite_home,next_level,gate_service
import after_date_service as service
import identity_capture
import guru_exchange
from api_contract import ApiError,json_object,allowlist


def register(api,get_db,get_clock,week_to_date):
    def uid():return g.api_user['user_id']

    def sharing(lid, body=None):
        response = jsonify(guru_exchange.exchange(get_db(), uid(), lid, get_clock(), body))
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @api.get('/lock-ins/<lid>/sharing')
    def read_sharing(lid):
        return sharing(lid)

    @api.post('/lock-ins/<lid>/sharing')
    def change_sharing(lid):
        return sharing(lid, json_object(required={'channel','action','reference'}, optional={'contact_value','activity','when','confirmation'}))

    @api.get('/lock-ins/<lid>/gate')
    def gate_read(lid):
        return jsonify(gate_service.state(get_db(),uid(),lid,get_clock()))

    def gate_handler(action):
        def handle(lid):
            fields={'raise':set(),'ask':{'round','question_keys'},'answer':{'round','question_key','value'},
                'propose-topics':{'round','question_keys','proposal_id'},'accept-topics':{'round','proposal_id'},
                'reflection-ready':{'round'},'confirm':{'round'},'decline':{'round'},'exclusivity-ack':{'round','acknowledged'},'enter-relationship':{'round'}}[action]
            optional={'ask':{'custom_question'},'propose-topics':{'custom_question'},'answer':{'share_with_partner'},'confirm':{'acknowledged'}}
            result=gate_service.action(get_db(),uid(),lid,action,json_object(required=fields,optional=optional.get(action,set())),get_clock(),week_to_date(get_clock().week))
            return jsonify(result or gate_service.state(get_db(),uid(),lid,get_clock()))
        return handle
    for action in ('raise','ask','propose-topics','accept-topics','answer','reflection-ready','confirm','decline','exclusivity-ack','enter-relationship'):
        api.add_url_rule('/lock-ins/<lid>/gate/'+action,endpoint='gate_'+action,view_func=gate_handler(action),methods=['POST'])
    def view(lid):
        active=service.pair(get_db(),uid(),lid)
        other=active['user_b'] if active['user_a']==uid() else active['user_a']
        role='a' if active['user_a']==uid() else 'b'
        requests=[]
        for row in db.fetch_all(get_db(),'ContactRequest',pair_id=lid):
            mine=row['requester_id']==uid()
            # Do not turn a decline/ignore into pressure from its requester.
            shown={**allowlist(row,('id','channel','week')),'sent_by_me':mine,
                'status':escalations.contact_status_for_requester(row) if mine else row['status'],'contact':None}
            if mine and row['status']=='accepted' and all(service.complete(get_db(),u,lid,ceremony.CONTACT_SHARE) for u in (uid(),other)):
                account=db.fetch_one(get_db(),'Account',user_id=other) or {}
                if row['channel'] in ('phone','whatsapp'):shown['contact']=account.get('phone')
                else:shown['contact']=row.get('shared_contact')
            if mine and row['status']=='accepted' and shown['contact'] is None:
                shown['status']='accepted; contact not released yet'
            requests.append(shown)
        invites=[]
        for row in db.fetch_all(get_db(),'HomeInvite',pair_id=lid):
            invites.append({**allowlist(row,('id','proposed_datetime','expectation_flag','acknowledgement_version')),
                'sent_by_me':row['requester_id']==uid(),
                'status':invite_home.status_for_requester(row) if row['requester_id']==uid() else row['status'],
                'my_acknowledged':bool(row['ack_signed_'+role]),'both_acknowledged':invite_home.both_acknowledged(row)})
        return {'lock_in_id':lid,'dates_completed':active['dates_completed'],'contact_requests':requests,'home_invites':invites,
            'contact_channels':escalations.CONTACT_CHANNELS,
            'agreements':{kind:{'mine':service.complete(get_db(),uid(),lid,kind),'partner':service.complete(get_db(),other,lid,kind)} for kind in (ceremony.CONTACT_SHARE,ceremony.HOME_INVITE,ceremony.RELATIONSHIP_ENTRY)},
            'expectation_labels':invite_home.EXPECTATION_FLAG_COPY,'expectation_flags':invite_home.EXPECTATION_FLAGS,
            'invite_acknowledgement':invite_home.IMMUTABLE_ACKNOWLEDGEMENT_TEXT,
            'invite_acknowledgement_version':invite_home.ACKNOWLEDGEMENT_VERSION,
            'guidance':invite_home.INTIMACY_EXPECTED_GUIDANCE,'trusted_contact_delivery_available':False,
            'next_level':{'questions':next_level.NEXT_LEVEL_QUESTIONS,'answers':[next_level.visible_answers(t,role) for t in db.fetch_all(get_db(),'NextLevelThread',pair_id=lid)]}}

    @api.get('/lock-ins/<lid>/after-date')
    def after_date(lid):return jsonify(view(lid))

    @api.post('/lock-ins/<lid>/contact-requests')
    def contact_request(lid):
        body=json_object(required={'channel'})
        service.contact_request(get_db(),uid(),lid,body['channel'],get_clock())
        return jsonify(view(lid))

    @api.post('/lock-ins/<lid>/contact-requests/<rid>/response')
    def contact_response(lid,rid):
        body=json_object(required={'response'},optional={'contact_value'})
        service.contact_respond(get_db(),uid(),lid,rid,body['response'],get_clock(),body.get('contact_value'))
        return jsonify(view(lid))

    @api.post('/lock-ins/<lid>/home-invites')
    def invite_propose(lid):
        service.invite_propose(get_db(),uid(),lid,json_object(required={'request_id','proposed_datetime','expectation_flag'}),get_clock())
        return jsonify(view(lid))

    def invite_handler(action):
        def handle(lid,rid):
            fields={'response'} if action=='respond' else {'acknowledgement_version','acknowledged'} if action=='acknowledge' else set()
            service.invite_action(get_db(),uid(),lid,rid,action,json_object(required=fields,optional={'custom_question'} if action=='ask' else set()),get_clock())
            return jsonify(view(lid))
        return handle
    for action in ('see-flag','respond','guidance','acknowledge','revoke'):
        api.add_url_rule('/lock-ins/<lid>/home-invites/<rid>/'+action,endpoint='invite_'+action,view_func=invite_handler(action),methods=['POST'])

    @api.post('/lock-ins/<lid>/next-level')
    def open_next(lid):
        json_object()
        service.next_level_action(get_db(),uid(),lid,{},get_clock(),True)
        return jsonify(view(lid))

    @api.post('/lock-ins/<lid>/next-level/answers')
    def answer_next(lid):
        body=json_object(required={'question_key','declined'},optional={'answer_text'})
        service.next_level_action(get_db(),uid(),lid,body,get_clock())
        return jsonify(view(lid))

    def agreement_view(lid,kind):
        active=service.agreement_pair(get_db(),uid(),lid,kind)
        if kind not in (ceremony.CONTACT_SHARE,ceremony.HOME_INVITE,ceremony.RELATIONSHIP_ENTRY):
            raise ApiError('not_found','Agreement not found.',404)
        state=service.agreement_state(get_db(),uid(),lid,kind)
        other=active['user_b'] if active['user_a']==uid() else active['user_a']
        identity = identity_capture.view(get_db(),uid())
        from signzy import runtime
        if runtime.production() and kind in (ceremony.CONTACT_SHARE, ceremony.RELATIONSHIP_ENTRY) and ceremony.next_step(state) == ceremony.FACE:
            identity.update(verified=False, can_complete=False, test_approved=False)
        if kind == ceremony.CONTACT_SHARE and ceremony.next_step(state) == ceremony.FACE and not identity['verified']:
            import agreement_liveness as live
            if (live.enabled() or runtime.production()) and guru_exchange.eligible(get_db(), lid):
                identity['live_check'] = live.for_agreement(get_db(),uid(),live.contact_scope(lid))
        conversation = []
        if kind == ceremony.RELATIONSHIP_ENTRY:
            import agreement_liveness as live
            if ceremony.next_step(state) == ceremony.FACE and (live.enabled() or runtime.production()):
                service.require_entry(get_db(),uid(),lid,active)
                identity['live_check'] = live.for_agreement(get_db(),uid(),live.relationship_scope(lid))
            if ceremony.next_step(state) in (ceremony.PLAYBOOK, ceremony.SIGN):
                view = gate_service.state(get_db(), uid(), lid, get_clock())
                if view.get('gate') and view['gate']['my_confirmed'] and view['gate']['partner_confirmed']:
                    # Only use the existing viewer-specific disclosure projection.
                    conversation = [dict(question=q['prompt'], kind=q['kind'],
                                         mine=view['my_answers'].get(q['key']),
                                         partner=view['partner_answers'].get(q['key']),
                                         answered=q['key'] in view['partner_answered'])
                                    for q in view['asked']]
        return {'kind':kind,'conversation':conversation,'step':ceremony.next_step(state),'complete':ceremony.is_complete(state),
            'partner_complete':service.complete(get_db(),other,lid,kind),'my_signed_name':state['signed_name'],
            'acknowledgements':ceremony.acks_for(kind),'acks':ceremony.acks_for(kind),'clauses':ceremony.clauses_for(kind),
            'face_mode':'provider_result' if identity_capture.enabled() else 'simulation','face_simulation_available':service.simulation_allowed(get_db(),uid()) and not identity_capture.enabled(),
            **ceremony.document_view(state,ceremony.clauses_for(kind)),
            'identity':identity}

    @api.post('/lock-ins/<lid>/agreements/contact_share/liveness', defaults={'action':'start'})
    @api.post('/lock-ins/<lid>/agreements/contact_share/liveness/<action>')
    @api.post('/lock-ins/<lid>/agreements/relationship_entry/liveness', defaults={'action':'start','entry':True})
    @api.post('/lock-ins/<lid>/agreements/relationship_entry/liveness/<action>', defaults={'entry':True})
    def contact_live_check(lid,action,entry=False):
        import agreement_liveness as live
        import liveness_secure_service as hosted
        from signzy_digilocker_callback import LIVENESS_RETURN, AGREEMENT_RETURN
        if not getattr(g,'auth_session',None):
            raise ApiError('app_session_required','Sign in through the app.',401)
        fields = {'start': {'consent','consent_version'}, 'complete': {'session_id'},
                  'retry': {'consent','consent_version','tips_read'}}
        if action not in fields:
            raise ApiError('not_found','Unknown face check action.',404)
        body = json_object(required=fields[action])
        redirect = hosted.return_url()
        if redirect:
            redirect['redirectUrl'] = redirect['redirectUrl'].replace(LIVENESS_RETURN, AGREEMENT_RETURN)
        if entry:
            scope = live.relationship_scope(lid)
            live.run(get_db(),uid(),scope,body,action,redirect,entry_pair=lid)
        else:
            scope = live.contact_scope(lid)
            live.run(get_db(),uid(),scope,body,action,redirect,contact_pair=lid)
        return jsonify(live.view(get_db(),uid(),scope))

    @api.get('/lock-ins/<lid>/agreements/<kind>')
    def agreement_read(lid,kind):return jsonify(agreement_view(lid,kind))

    @api.post('/lock-ins/<lid>/agreements/<kind>/steps')
    def after_date_agreement_step(lid,kind):
        body=json_object(required={'step'},optional={'signed_name','acks','document_sha256'})
        if body['step']!='sign' and set(body)-{'step','document_sha256'}:
            raise ApiError('validation_error','Signature fields belong only to the sign step.')
        if 'document_sha256' in body and body['document_sha256']!=agreement_view(lid,kind)['document_sha256']:
            raise ApiError('agreement_changed','The agreement changed. Refresh and read it again before signing.',409)
        service.agreement(get_db(),uid(),lid,kind,body,get_clock())
        return jsonify(agreement_view(lid,kind))
