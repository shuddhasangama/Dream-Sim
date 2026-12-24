"""Owned date-planning JSON resources; GET never creates ceremony rows."""
import os
import date_readiness
import uuid
from flask import g, jsonify, request
import calendar_dating
import ceremony
import date_alignment
import neighbourhood_catalog
import dateplan
import db
import payments
import billing_catalog
import planning_service as service
import booking_coordination
import restaurant_service
import suggest_restaurants
import manual_restaurants
import async_rehearsal
import identity_capture
import agreement_face_match
import agreement_liveness
from api_contract import ApiError, allowlist, json_object


def register(api, get_db, get_clock, slot_datetime, agreement_context):
    suggest_restaurants.register(api, get_db)

    def uid():
        return g.api_user['user_id']

    @api.post('/rehearsal/start')
    def rehearsal_start():
        json_object()
        async_rehearsal.start_intro(get_db(), uid())
        return jsonify(async_rehearsal.snapshot(get_db(), uid())[1])

    @api.put('/rehearsal/availability')
    def rehearsal_availability():
        body = json_object(required={'slots'})
        async_rehearsal.save_draft(get_db(), uid(), body['slots'])
        return jsonify(async_rehearsal.snapshot(get_db(), uid())[1])

    @api.post('/rehearsal/date-plans/<pid>/ready')
    def rehearsal_ready(pid):
        body = json_object(required={'step'})
        async_rehearsal.mark_ready(get_db(), uid(), pid, body['step'])
        return jsonify(async_rehearsal.snapshot(get_db(), uid())[1])

    def simulation_enabled():
        account = db.fetch_one(get_db(), 'Account', user_id=uid())
        return os.environ.get('BETA_DATE_SIMULATION_ENABLED', '0') == '1' and bool(account and account.get('auth_enabled'))

    def entitlement(purpose, scope):
        return {'purpose': purpose, 'scope_id': scope, 'satisfied': service.paid(get_db(), uid(), purpose, scope),
                'enforced': not billing_catalog.payment_bypass(), 'amount_inr': payments.fee(purpose)['amount_inr'],
                'provider_mode': billing_catalog.mode(), 'api_payment_available': False}

    def slot_view(items):
        return [{'day': d, 'meal_slot': m} for d, m in items]

    def calendar(lid):
        active = service.pair(get_db(), uid(), lid)
        other = active['user_b'] if uid() == active['user_a'] else active['user_a']
        clock = get_clock()
        week = service.week_for(clock)
        mine, theirs = service.slots(get_db(), lid, uid(), week), service.slots(get_db(), lid, other, week)
        can_choose = service.offer_open(clock)
        scheduled = week is not None or (suggest_restaurants.coordinated() and not async_rehearsal.enabled())
        selection_open = can_choose or not scheduled
        booking = booking_coordination.view(get_db(), uid(), lid, week=week, show_offers=can_choose)
        if booking and week and not can_choose and booking.get('ready') and not booking.get('snapshot'):
            booking.update(ready=False, message='Your times overlap. Choose a time on Thursday from noon.')
        stats = db.load_json_field(db.fetch_one(get_db(), 'User', id=uid())['stats_json'], {})
        agreed = __import__('meeting_area').first_date(active)
        areas = neighbourhood_catalog.choices(stats.get('city'), 'booking')
        mine_areas = (booking or {}).get('mine') or service.date_areas_for_plan(get_db(), lid, stats)
        shared_areas=manual_restaurants.flexible_areas(get_db(),active)
        if shared_areas is not None:
            agreed=None
            if shared_areas:
                areas=[]
            else:
                choice=stats.get('date_area_selection') or {}
                if choice.get('scope')==service.availability_scope(get_db(),lid):
                    mine_areas=choice.get('places',[])
        elif agreed:
            areas = [p for p in areas if p['id']==agreed]
        partner_stats = db.load_json_field(db.fetch_one(get_db(), 'User', id=other)['stats_json'], {})
        plan = service.current_plan(get_db(), lid)
        valid = slot_view(calendar_dating.valid_slots())
        overlap = slot_view(calendar_dating.compute_overlap(mine, theirs))
        if manual_restaurants.enabled():
            active = {**active, 'week': week or max(active['week'], clock.week)}
            valid = manual_restaurants.rank_slots(get_db(), active, valid, slot_datetime)
            overlap = manual_restaurants.rank_slots(get_db(), active, overlap, slot_datetime)
        cycle = len(db.fetch_all(get_db(), 'DatePlan', lockin_id=lid)) + (0 if plan else 1)
        proposal = service.proposal_for(active, uid(), week or max(active['week'],clock.week), cycle,
                                        shared_areas=shared_areas)
        partner_preferences = None
        if can_choose and mine and theirs and not plan:
            offers = service.offered_slots(get_db(), lid, other, week)
            shared = any(r['id'].split(':')[-1].startswith('offer-dining-')
                         for r in service.slot_rows(get_db(), lid, other, week))
            scope = service.availability_scope(get_db(), lid)
            both_paid = all(service.paid(get_db(), who, payments.AVAILABILITY, scope) for who in (uid(), other))
            if suggest_restaurants.coordinated() and not both_paid:
                proposal = None
                overlap = []
                selection_open = False
            if offers and both_paid:
                offered = slot_view(calendar_dating.compute_overlap(offers, offers))
                if shared:
                    partner_preferences = {k: partner_stats.get(k) for k in ('budget', 'cuisine', 'diet')}
                    partner_preferences['slots'] = offered
                # The app uses booking for alternate-time buttons even without
                # inventory. Reveal only offers, never the partner's private slots.
                if suggest_restaurants.coordinated() and date_alignment.ready_for_pair(stats, partner_stats):
                    common = manual_restaurants.suggestion_areas(get_db(), active)
                    ids = [p['id'] for p in common]
                    booking = {'ready': bool(overlap and ids), 'editable': False,
                               'state': ('ready' if overlap else 'no_slot_overlap') if ids else 'no_neighbourhood_overlap',
                               'neighbourhoods': common, 'shared_neighbourhoods': ids,
                               'search_all_shared': bool(shared_areas and len(ids)>1),
                               'offered_neighbourhoods': ids, 'offered_slots': offered}
        return {'time_proposal': proposal if not plan and selection_open else None,
                'partner_preferences': partner_preferences,
                'lock_in_id': lid, 'clock_mode': 'simulation', 'valid_slots': valid, 'manual_restaurants': manual_restaurants.enabled(),
                'my_slots': slot_view(calendar_dating.compute_overlap(mine, mine)), 'partner_submitted': bool(theirs),
                'overlap': overlap, 'planning_week': clock.week,
                'selection_open': selection_open,
                'preferences_reviewed': service.preferences_reviewed(get_db(),uid(),lid),
                'preferences_ready': service.date_preferences_ready(get_db(), uid(), active),
                'date_neighbourhoods': {'options':areas, 'agreed':agreed, 'mine':[agreed] if agreed else mine_areas,
                    'no_overlap':shared_areas==[],
                    'shared_names':[p['name'] for p in (booking or {}).get('neighbourhoods',[])
                                    if p['id'] in shared_areas] if shared_areas else []},
                'alignment': {'mine': {k: stats.get(k) for k in date_alignment.FIELDS},
                    'my_missing': date_alignment.missing(stats), 'partner_missing': date_alignment.missing(partner_stats),
                    'options': {k: date_alignment.member_options(k, stats.get('city')) for k in date_alignment.FIELDS}},
                'booking': booking,
                'current_plan_id': plan['id'] if plan else None, 'editable': plan is None,
                'cycle': cycle,
                'payment': {**entitlement(payments.AVAILABILITY, service.availability_scope(get_db(),lid)),
                            # payments-verify: date mechanics, Rs 999 each; planning opens when both have paid.
                            'offer': __import__('pay_service').status(get_db(), uid(), 'date_mechanics', lid)}}

    def restaurant_for_client(pid, *, standalone=False):
        version = request.headers.get('X-DhaShu-Booking-Version')
        if suggest_restaurants.enabled() and version == '2':
            return suggest_restaurants.for_client(get_db(), uid(), pid)
        if manual_restaurants.modes():
            restaurant_service.owned(get_db(), uid(), pid)
            # Older builds must never render the simulator for a real date.
            if version not in ('1', '2') or not manual_restaurants.enabled() or (
                    version == '1' and suggest_restaurants.committed(get_db(), pid)):
                if standalone:
                    raise ApiError('update_required', 'Update DhaShu to choose your restaurant.', 426)
                return None
        return restaurant_service.view(get_db(), uid(), pid)

    def plan_view(pid):
        active, plan = service.owned_plan(get_db(), uid(), pid)
        role = 'a' if uid() == active['user_a'] else 'b'
        sigs = db.fetch_all(get_db(), 'Signature', dateplan_id=pid)
        return {**allowlist(plan, ('id', 'lockin_id', 'datetime', 'meal', 'venue', 'cuisine', 'budget_estimate', 'bill_split', 'status', 'cancel_notice_hrs', 'cancel_fee')),
                'boundaries': service.boundaries(get_db(), active, plan, uid()),
                'can_retry_weekend': service.can_retry_weekend(get_db(), plan, get_clock()),
                'readiness': date_readiness.describe(plan, any(s['user_id']==uid() and dateplan.is_fully_acknowledged(s) for s in sigs)),
                'booking': booking_coordination.plan_summary(get_db(), pid),
                'restaurant': restaurant_for_client(pid),
                'venue_step': service.venue_step(get_db(), uid(), plan),
                'my_selections': db.load_json_field(plan['selections_'+role+'_json'], {}),
                'my_signed': any(s['user_id'] == uid() and dateplan.is_fully_acknowledged(s) for s in sigs),
                'partner_signed': any(s['user_id'] != uid() and dateplan.is_fully_acknowledged(s) for s in sigs),
                'payment': entitlement(payments.AGREEMENT, pid), 'face_mode': 'provider_result' if identity_capture.enabled() else 'simulation',
                'face_simulation_available': simulation_enabled() and not identity_capture.enabled()}

    def agreement_view(pid):
        active, plan = service.owned_plan(get_db(), uid(), pid)
        other = active['user_b'] if active['user_a'] == uid() else active['user_a']
        partner_state = service.agreement_state(get_db(), other, pid, str(get_clock()))
        state = service.agreement_state(get_db(), uid(), pid, str(get_clock()))
        evidence = identity_capture.view(get_db(), uid())
        from signzy import runtime
        if ceremony.next_step(state) == ceremony.FACE and runtime.production():
            evidence.update(verified=False, can_complete=False, test_approved=False)
            if not service.can_retry_weekend(get_db(), plan, get_clock()):
                evidence['live_check'] = agreement_liveness.for_agreement(get_db(), uid(), pid)
        elif ceremony.next_step(state) == ceremony.FACE and not evidence['verified']:
            check = agreement_face_match.state(get_db(), uid(), pid)
            past = service.can_retry_weekend(get_db(), plan, get_clock())
            if check:
                if past:
                    check = {'state': 'past_week'}
                evidence.update(agreement_match=check, can_complete=check['state']=='matched',
                                provider_connected=True, test_approved=False)
            if not past and agreement_liveness.enabled() and (check or {}).get('state') not in ('pending','matched'):
                evidence['live_check'] = agreement_liveness.view(get_db(), uid(), pid)
        return {'partner_complete': ceremony.is_complete(partner_state), 'plan_id': pid, 'step': ceremony.next_step(state), 'complete': ceremony.is_complete(state),
                'my_signed_name': state.get('signed_name'), 'my_signed_at': state.get('signed_at'),
                'acknowledgements': ceremony.acks_for(ceremony.DATE_AGREEMENT),
                # Older installed apps read text/label/term and otherwise render
                # the entire object as JSON. Keep structured fields for newer
                # clients, and add readable text for those existing builds.
                'face_mode': 'provider_result' if identity_capture.enabled() else 'simulation', 'face_simulation_available': simulation_enabled() and not identity_capture.enabled(),
                'payment': entitlement(payments.AGREEMENT, pid),
                **ceremony.document_view(state, [{**c, 'text': f"{c['n']}. {c['title']} — {c['body']}"}
                    for c in ceremony.clauses_for(ceremony.DATE_AGREEMENT, agreement_context(pid))]),
                'identity': {**evidence, 'agreement_scope': pid,
                    'agreement_identity_complete': bool(state.get('face_method')),
                    'agreement_identity_method': state.get('face_method')}}

    @api.get('/lock-ins/<lid>/calendar')
    def get_calendar(lid):
        return jsonify(calendar(lid))

    @api.get('/date-plans/<pid>/restaurant')
    def restaurant_view(pid):
        return jsonify(restaurant_for_client(pid, standalone=True))

    @api.post('/date-plans/<pid>/restaurant/actions')
    def restaurant_action(pid):
        body = json_object(required={'action', 'revision'}, optional={'quote_id', 'max_per_person_minor'})
        return jsonify(restaurant_service.act(get_db(), uid(), pid, body))

    @api.put('/lock-ins/<lid>/alignment')
    def set_alignment(lid):
        body = json_object(required={'budget', 'diet', 'cuisine'}, optional={'neighbourhoods'})
        if not isinstance(body['diet'], str) or any(not isinstance(body[k], list) or not body[k] or any(not isinstance(v, str) for v in body[k]) for k in ('budget', 'cuisine')):
            raise ApiError('validation_error', 'Budget and cuisine require arrays; diet requires text.')
        import diet_labels   # next-fixes item 8: "Non-vegetarian" is stored as "Everything"
        body['diet'] = diet_labels.value(body['diet'])
        # Reject unsupported choices instead of silently dropping them.
        choices = calendar(lid)['alignment']['options']
        if body['diet'] not in choices['diet'] or any(len(body[k]) != len(set(body[k])) or any(v not in choices[k] for v in body[k]) for k in ('budget', 'cuisine')):
            raise ApiError('validation_error', 'Choose only the advertised alignment options.')
        service.alignment(get_db(), uid(), lid, body)
        return jsonify(calendar(lid))

    @api.put('/lock-ins/<lid>/neighbourhoods')
    def set_neighbourhoods(lid):
        body = json_object(required={'scope', 'revision', 'neighbourhoods'})
        booking_coordination.update(get_db(), uid(), lid, body)
        return jsonify(calendar(lid))

    @api.put('/lock-ins/<lid>/availability')
    def set_availability(lid):
        body = json_object(required={'slots'}, optional={'week', 'share_offer', 'share_dining'})
        clock = get_clock()
        service.check_window(clock, body.get('week'))
        share = body.get('share_offer', False)
        dining = body.get('share_dining',False)
        if type(share) is not bool or type(dining) is not bool or (dining and not share):
            raise ApiError('validation_error', 'Choose whether to offer your times and areas.')
        service.availability(get_db(), uid(), lid, body['slots'], week=service.week_for(clock), share=share, share_dining=dining)
        return jsonify(calendar(lid))

    @api.post('/lock-ins/<lid>/date-plan')
    def confirm(lid):
        body = json_object(required={'day', 'meal_slot'}, optional={'cycle', 'week', 'accept_offer', 'neighbourhood', 'proposal_id'})
        area, accept = body.get('neighbourhood'), body.get('accept_offer', False)
        if type(accept) is not bool or ('neighbourhood' in body and (not isinstance(area, str) or not area)):
            raise ApiError('validation_error', 'Select a listed area and time.')
        plan = service.confirm(get_db(), uid(), lid, body['day'], body['meal_slot'], slot_datetime, body.get('cycle'),
                               clock=get_clock(), supplied_week=body.get('week'), area=area, accept_offer=accept,
                               proposal_id=body.get('proposal_id'))
        if not plan:
            return jsonify(calendar(lid))
        result = plan_view(plan['id'])
        restaurant = result.get('restaurant') or {}
        # Only after confirmation commits. Never start a search from a plan
        # read, poll, retry of a vote or an unconfirmed time proposal.
        if (body.get('proposal_id') and suggest_restaurants.coordinated()
                and restaurant.get('mode') == 'suggest' and restaurant['revision'] == 0
                and restaurant['can_search']):
            result['restaurant'] = suggest_restaurants.search(
                get_db(), uid(), plan['id'], {'revision': 0}, automatic=True)
        response = jsonify(result)
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @api.put('/date-plans/<pid>/boundary')
    def change_boundary(pid):
        body = json_object(required={'value'})
        service.set_boundary(get_db(), uid(), pid, body['value'])
        return jsonify(plan_view(pid))

    @api.get('/date-plans/<pid>')
    def get_plan(pid):
        return jsonify(plan_view(pid))

    @api.post('/date-plans/<pid>/retry-weekend')
    def retry_weekend(pid):
        json_object()
        service.retry_weekend(get_db(), uid(), pid, get_clock())
        return jsonify({'retried': True})

    @api.put('/date-plans/<pid>/selections')
    def set_selections(pid):
        body = json_object(required={'dietary', 'dress'})
        service.selections(get_db(), uid(), pid, body)
        return jsonify(plan_view(pid))

    @api.get('/date-plans/<pid>/agreement')
    def get_agreement(pid):
        return jsonify(agreement_view(pid))

    @api.post('/date-plans/<pid>/agreement/liveness', defaults={'action':'start'})
    @api.post('/date-plans/<pid>/agreement/liveness/<action>')
    def agreement_live_check(pid, action):
        if not getattr(g, 'auth_session', None):
            raise ApiError('app_session_required', 'Sign in through the app.', 401)
        fields = {'start': {'consent','consent_version'}, 'complete': {'session_id'},
                  'retry': {'consent','consent_version','tips_read'}}
        if action not in fields:
            raise ApiError('not_found', 'Unknown face check action.', 404)
        body = json_object(required=fields[action])
        _, plan = service.owned_plan(get_db(), uid(), pid)
        if service.can_retry_weekend(get_db(), plan, get_clock()):
            raise ApiError('state_conflict', 'This date has passed. Open the plan to try again.', 409)
        import liveness_secure_service as hosted
        from signzy_digilocker_callback import LIVENESS_RETURN, AGREEMENT_RETURN
        redirect = hosted.return_url()
        if redirect:
            redirect['redirectUrl'] = redirect['redirectUrl'].replace(LIVENESS_RETURN, AGREEMENT_RETURN)
        agreement_liveness.run(get_db(), uid(), pid, body, action, redirect)
        return jsonify(agreement_liveness.view(get_db(), uid(), pid))

    @api.post('/date-plans/<pid>/agreement/face-match')
    def compare_agreement_face(pid):
        body = json_object(required={'consent','consent_version','reference'})
        if not getattr(g, 'auth_session', None):
            raise ApiError('app_session_required', 'Sign in through the app.', 401)
        _, plan = service.owned_plan(get_db(), uid(), pid)
        if service.can_retry_weekend(get_db(), plan, get_clock()):
            raise ApiError('state_conflict', 'This rehearsal date has passed. Open the plan to try again.', 409)
        agreement_face_match.queue(get_db(), uid(), pid, body)
        return jsonify(agreement_view(pid))

    @api.post('/date-plans/<pid>/agreement/steps')
    def agreement_step(pid):
        body = json_object(required={'step'}, optional={'signed_name', 'acks', 'document_sha256'})
        if body['step'] != 'sign' and set(body) - {'step', 'document_sha256'}:
            raise ApiError('validation_error', 'Only the sign step accepts name and acknowledgements.')
        _, plan = service.owned_plan(get_db(), uid(), pid)
        if service.can_retry_weekend(get_db(), plan, get_clock()):
            raise ApiError('state_conflict', 'This rehearsal date has passed. Open the plan to try again.', 409)
        document = agreement_view(pid)
        if 'document_sha256' in body and body['document_sha256'] != document['document_sha256']:
            raise ApiError('agreement_changed', 'The agreement changed. Refresh and read it again before signing.', 409)
        if body['step'] == 'face' and not identity_capture.enabled() and not simulation_enabled():
            raise ApiError('simulation_disabled', 'A real face provider is not configured; the beta simulation is disabled.', 403)
        service.agreement(get_db(), uid(), pid, body, str(get_clock()), lambda who: dateplan.verify_face(who, seed=uuid.uuid4().hex), document['clauses'])
        return jsonify(agreement_view(pid))
