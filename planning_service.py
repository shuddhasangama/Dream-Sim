"""Date planning transactions shared by HTML and JSON adapters.

No provider calls. Payment entitlements are read, never fabricated here.
"""
from contextlib import contextmanager
import json
import uuid

import async_rehearsal
import auth_sessions
import calendar_dating
from signzy import runtime
import ceremony
import date_alignment
import dateplan
import db
import payments
import lockin
from api_contract import ApiError

sql = auth_sessions.sql


@contextmanager
def transition(conn, uid=None, lid=None, pid=None):
    """perf-rowlock: serialise only this couple. Locks the acting member and both
    members of the lock-in (found from lid, or from the date plan pid) as sorted
    User row locks, the same locks week_service uses, so the two flows can never
    deadlock. Replaces a 13-table LOCK TABLE that serialised every couple."""
    with auth_sessions.transaction(conn):
        members = [uid]
        if pid and not lid:
            plan = db.fetch_one(conn, 'DatePlan', id=pid)
            lid = plan['lockin_id'] if plan else None
        if lid:
            pair = db.fetch_one(conn, 'LockIn', id=lid)
            if pair:
                members += [pair['user_a'], pair['user_b']]
        db.lock_user_rows(conn, *members)
        yield


def save(conn, table, row):
    # Internal callers only; identifiers never originate in a request.
    columns = list(row)
    names = ','.join('"'+k+'"' for k in columns)
    updates = ','.join('"'+k+'"=excluded."'+k+'"' for k in columns if k != 'id')
    sql(conn, f'INSERT INTO "{table}" ({names}) VALUES ({",".join("?" for _ in columns)}) ON CONFLICT(id) DO UPDATE SET {updates}',
        tuple(int(row[k]) if isinstance(row[k], bool) else row[k] for k in columns))


def pair(conn, uid, lid):
    row = db.fetch_one(conn, 'LockIn', id=lid)
    if not row or uid not in (row['user_a'], row['user_b']):
        raise ApiError('not_found', 'Pair not found.', 404)
    import member_safety
    member_safety.require_unblocked(conn, row['user_a'], row['user_b'])
    actor = db.fetch_one(conn, 'User', id=uid)
    if not actor or not __import__('launch_controls').cleared(actor['bgv_status']) or actor['journey_state'] != 'dating':
        raise ApiError('planning_unavailable', 'Date planning requires a verified Dating profile.', 403)
    if row['status'] != 'active':
        raise ApiError('state_conflict', 'This pair is no longer active.', 409)
    return row


def current_plan(conn, lid):
    rows = db.fetch_all(conn, 'DatePlan', lockin_id=lid)
    return next((r for r in rows if r['status'] in ('pending_signatures', 'confirmed')), None)


def owned_plan(conn, uid, pid):
    row = db.fetch_one(conn, 'DatePlan', id=pid)
    if not row:
        raise ApiError('not_found', 'Date plan not found.', 404)
    active = pair(conn, uid, row['lockin_id'])
    if row['status'] not in ('pending_signatures', 'confirmed'):
        raise ApiError('state_conflict', 'This date is closed.', 409)
    return active, row


def boundaries(conn, active, plan, uid):
    import chemistry
    from evolution_service import profile_boundary
    role = 'a' if uid == active['user_a'] else 'b'
    other = 'b' if role == 'a' else 'a'
    default = profile_boundary(conn, uid)
    override = plan.get('boundary_'+role)
    partner = plan.get('boundary_'+other)
    return {'mine': default if override is None else override,
            'partner': profile_boundary(conn, active['user_'+other]) if partner is None else partner,
            'override': override, 'default': default, 'options': chemistry.PHYSICAL_BOUNDARY_OPTIONS}


def set_boundary(conn, uid, pid, value):
    import chemistry
    # NULL follows the profile. Empty explicitly withdraws for this date.
    if value not in (None, '', *chemistry.PHYSICAL_BOUNDARY_OPTIONS):
        raise ApiError('validation_error', 'Choose a listed greeting.')
    with transition(conn, uid, pid=pid):
        active, _ = owned_plan(conn, uid, pid)
        role = 'a' if active['user_a'] == uid else 'b'
        sql(conn, f'UPDATE "DatePlan" SET boundary_{role}=? WHERE id=?', (value, pid))


def paid(conn, uid, purpose, scope):
    import billing_service
    return billing_service.fee_satisfied(conn, uid, purpose, scope)


def availability_scope(conn, lid):
    rows=db.fetch_all(conn,'DatePlan',lockin_id=lid)
    cycle=len(rows)+(0 if current_plan(conn,lid) else 1)
    return lid if cycle<=1 else lid+':cycle:'+str(cycle)


def require_paid(conn, uid, purpose, scope):
    if not paid(conn, uid, purpose, scope):
        raise ApiError('payment_required', 'The '+purpose+' entitlement is required.', 403)


def week_for(clock):
    # A pair can remain locked in for many weekends. Async rehearsals have
    # their own per-pair clock and draft slot storage.
    import accelerated_clock
    import manual_clock
    if manual_clock.enabled() or (accelerated_clock.repeating() and not async_rehearsal.enabled()):
        return clock.week
    return None


def slot_rows(conn, lid, uid, week=None):
    # Availability has a unique key per pair/member/day/meal. Namespace new
    # row IDs so a new rehearsal week invalidates old offers without a reset.
    rows = db.fetch_all(conn, 'Availability', lockin_id=lid, user_id=uid)
    if week is None:
        return [r for r in rows if not r['id'].startswith('week:')]
    return [r for r in rows if r['id'].startswith(f'week:{week}:')]


def slots(conn, lid, uid, week=None):
    return [(r['day'], r['meal_slot']) for r in slot_rows(conn, lid, uid, week)]


def offer_open(clock):
    return clock.day == 'Thu' and clock.hour >= 12


def offered_slots(conn, lid, uid, week):
    # Older clients promised to show only shared choices. Never expose
    # unmatched offers from those clients.
    return [(r['day'], r['meal_slot']) for r in slot_rows(conn, lid, uid, week)
            if r['id'].split(':')[-1].startswith('offer-')]


def check_window(clock, supplied, *, confirm=False):
    if supplied is not None and (type(supplied) is not int or supplied != clock.week):
        raise ApiError('state_conflict', 'This week has changed. Refresh your calendar.', 409)
    if week_for(clock) is None:
        return
    if confirm and not offer_open(clock):
        raise ApiError('state_conflict', 'Choose your date on Thursday from noon.', 409)
    if not (clock.day == 'Thu' or (clock.day == 'Wed' and clock.hour >= 18)):
        raise ApiError('state_conflict', 'Save times from Wednesday at 18:00 through Thursday.', 409)


def date_areas_for_plan(conn, lid, stats):
    areas = stats.get('neighbourhoods', [])
    if areas != ['Any']:
        return areas
    selection = stats.get('date_area_selection') or {}
    if selection.get('scope') == availability_scope(conn, lid):
        return selection['places']
    return []


def preferences_reviewed(conn, uid, lid):
    stats=db.load_json_field(db.fetch_one(conn,'User',id=uid)['stats_json'],{})
    return date_alignment.is_complete(stats) and stats.get('date_preferences_reviewed_scope')==availability_scope(conn,lid)


def date_preferences_ready(conn, uid, active):
    """Use the same saved answers as availability, including a REACH meeting area."""
    import date_preferences
    import meeting_area
    import neighbourhood_catalog
    row = db.fetch_one(conn, 'User', id=uid)
    stats = db.load_json_field(row['stats_json'], {})
    prefs = db.load_json_field(row.get('preferences_json'), {})
    if date_preferences.missing(stats, prefs):
        return False
    import manual_restaurants
    shared=manual_restaurants.flexible_areas(conn,active)
    if shared is not None:
        return bool(shared)
    agreed = meeting_area.first_date(active)
    available = neighbourhood_catalog.date_ids(stats.get('city'))
    if agreed:
        return agreed in available
    if not available:
        return not neighbourhood_catalog.choices(stats.get('city'))
    return bool(available.intersection(date_areas_for_plan(conn, active['id'], stats) or []))


def alignment(conn, uid, lid, body):
    with transition(conn, uid, lid=lid):
        active = pair(conn, uid, lid)
        if current_plan(conn, lid):
            raise ApiError('state_conflict', 'Alignment is frozen for the current date.', 409)
        row = db.fetch_one(conn, 'User', id=uid)
        stats = db.load_json_field(row['stats_json'], {})
        result = date_alignment.validate(body, stats.get('city'))
        if not result['ok']:
            raise ApiError('validation_error', result['error'])
        stats.update(result['stats'])
        if 'neighbourhoods' in body:
            import neighbourhood_catalog
            import meeting_area
            places=neighbourhood_catalog.validate(stats.get('city'),body['neighbourhoods'], 'booking')
            import manual_restaurants
            flexible=manual_restaurants.flexible_areas(conn,active)
            if flexible is not None:
                if meeting_area.first_date(active) and flexible and not set(places).issubset(flexible):
                    raise ApiError('state_conflict','Refresh your shared date areas before saving.',409)
                stats['date_area_selection'] = {'scope': availability_scope(conn,lid), 'places': places}
            elif meeting_area.first_date(active):
                meeting_area.check_plan(active, places)
            else:
                if stats.get('neighbourhoods') == ['Any']:
                    stats['date_area_selection'] = {'scope': availability_scope(conn, lid), 'places': places}
                else:
                    stats['neighbourhoods']=places
            if not places:
                raise ApiError('validation_error','Choose at least one neighbourhood for this date.')
            import booking_coordination
            current=booking_coordination.view(conn,uid,lid)
            if current and current.get('market') and current.get('editable'):
                valid={p['id'] for p in current['neighbourhoods']}
                if not set(places) <= valid:
                    raise ApiError('validation_error','These neighbourhoods are not supported by the booking market.')
                save(conn,'BookingPreference',{'id':booking_coordination._id(current['scope'],uid),
                    'scope_id':current['scope'],'lockin_id':lid,'user_id':uid,'market_id':current['market']['id'],
                    'places_json':json.dumps(sorted(places)),'revision':current['revision']+1})
        clear_proposal(conn, lid)
        stats['date_preferences_reviewed_scope']=availability_scope(conn,lid)
        sql(conn, 'UPDATE "User" SET stats_json=? WHERE id=?', (json.dumps(stats, ensure_ascii=False), uid))


def validate_slots(chosen):
    valid = calendar_dating.valid_slots()
    if not isinstance(chosen, list) or len(chosen) > len(valid):
        raise ApiError('validation_error', 'Slots must be an array of valid weekend slots.')
    parsed = []
    for item in chosen:
        if not isinstance(item, dict) or set(item) != {'day', 'meal_slot'} or not all(isinstance(v, str) for v in item.values()):
            raise ApiError('validation_error', 'Each slot requires day and meal_slot.')
        slot = (item['day'], item['meal_slot'])
        if slot not in valid or slot in parsed:
            raise ApiError('validation_error', 'Invalid or duplicate slot.')
        parsed.append(slot)
    return parsed


def availability(conn, uid, lid, chosen, *, week=None, share=False, share_dining=False):
    parsed = validate_slots(chosen)
    import date_preferences   # client answer 3: mandatory before a date is planned
    date_preferences.require(conn, uid, 'plan a date')
    async_rehearsal.require_intro_complete(conn, uid)
    with transition(conn, uid, lid=lid):
        active = pair(conn, uid, lid)
        if current_plan(conn, lid):
            raise ApiError('state_conflict', 'Availability is frozen for the current date.', 409)
        # payments-verify (owner decision): date planning opens only when BOTH members have
        # paid their own date-mechanics share for this date.
        require_paid(conn, uid, payments.AVAILABILITY, availability_scope(conn,lid))
        other = active['user_b'] if active['user_a'] == uid else active['user_a']
        if not paid(conn, other, payments.AVAILABILITY, availability_scope(conn,lid)):
            raise ApiError('partner_payment_pending', 'Date planning opens once your match has paid their share too.', 409)
        if not parsed:
            raise ApiError('validation_error', 'Choose at least one weekend time. Your saved times have not changed.')
        before = set(slots(conn, lid, uid, week))
        # Legacy offers disclosed times and areas only, never infer dining consent.
        prefix = (f'week:{week}:' if week is not None else '') + ('offer-dining-' if share_dining else 'offer-' if share else '')
        previous = slot_rows(conn, lid, uid, week)
        if (before == set(parsed) and bool(offered_slots(conn, lid, uid, week)) == share
                and all(r['id'].split(':')[-1].startswith('offer-dining-') == share_dining for r in previous)):
            return
        clear_proposal(conn, lid)
        sql(conn, 'DELETE FROM "Availability" WHERE lockin_id=? AND user_id=?', (lid, uid))
        for day, meal in parsed:
            save(conn, 'Availability', {'id': prefix + uuid.uuid4().hex, 'lockin_id': lid, 'user_id': uid, 'day': day, 'meal_slot': meal})

        theirs = set(slots(conn, lid, other, week))
        if theirs and not before.intersection(theirs) and theirs.intersection(parsed):
            import push_service
            for who in (uid, other):
                push_service.notify(conn, who, 'shared_time', f'{availability_scope(conn,lid)}:{week}')


def clear_proposal(conn, lid):
    sql(conn, 'UPDATE "LockIn" SET time_proposal_json=NULL WHERE id=?', (lid,))


def proposal_for(active, uid, target, cycle, *, shared_areas=None):
    p = db.load_json_field(active.get('time_proposal_json'), {})
    if not p or p.get('week') != target or p.get('cycle') != cycle:
        return None
    if p['neighbourhood']:
        if shared_areas is not None and p['neighbourhood'] not in shared_areas:
            return None
    elif p.get('shared_areas')!=shared_areas:
        return None
    return {k:p[k] for k in ('day', 'meal_slot', 'neighbourhood', 'id')} | {'mine':p['by']==uid}


def confirm(conn, uid, lid, day, meal, slot_datetime, cycle=None, *,
            clock=None, accept_offer=False, area=None, supplied_week=None, proposal_id=None):
    if not isinstance(day, str) or not isinstance(meal, str) or (day, meal) not in calendar_dating.valid_slots():
        raise ApiError('validation_error', 'Select a valid weekend slot.')
    with transition(conn, uid, lid=lid):
        active = pair(conn, uid, lid)
        existing = current_plan(conn, lid)
        plans = db.fetch_all(conn, 'DatePlan', lockin_id=lid)
        expected = len(plans) if existing else len(plans)+1
        if (cycle is not None and (type(cycle) is not int or cycle != expected)) or (expected>1 and cycle is None):
            raise ApiError('state_conflict', 'Use the current calendar cycle number.', 409)
        import booking_coordination
        week = week_for(clock) if clock else None
        target = week or (max(active['week'], clock.week) if clock else active['week'])
        stamp = slot_datetime(target, day, meal)
        if existing:
            summary = booking_coordination.plan_summary(conn, existing['id']) if area else None
            if (existing['datetime'] == stamp and existing['meal'] == meal and
                    (not area or (summary and area in [p['id'] for p in summary['neighbourhoods']]))):
                return existing
            raise ApiError('state_conflict', 'A different date has already been selected.', 409)
        import suggest_restaurants
        if clock:
            check_window(clock, supplied_week, confirm=True)
            if suggest_restaurants.coordinated() and not offer_open(clock) and not async_rehearsal.enabled():
                raise ApiError('state_conflict', 'Choose your date on Thursday from noon.', 409)
        agreed = __import__('meeting_area').first_date(active)
        import manual_restaurants
        shared=manual_restaurants.flexible_areas(conn,active)
        if shared is not None:
            if not shared or (area and area not in shared):
                raise ApiError('state_conflict','Choose a shared date neighbourhood.',409)
        elif agreed:
            import neighbourhood_catalog
            city = db.load_json_field(db.fetch_one(conn,'User',id=uid)['stats_json'], {}).get('city')
            if (area and area != agreed) or agreed not in {p['id'] for p in neighbourhood_catalog.choices(city, 'booking', conn)}:
                raise ApiError('state_conflict', 'Your agreed meeting area is unavailable. Contact support before planning.', 409)
        proposal = proposal_for(active, uid, target, expected, shared_areas=shared)
        proposer = uid
        if proposal_id is not None:
            if (not proposal or proposal['id'] != proposal_id or proposal['mine'] or
                    (day, meal, area) != (proposal['day'], proposal['meal_slot'], proposal['neighbourhood'])):
                raise ApiError('state_conflict', 'Review the latest time from your match.', 409)
            proposer = active['user_b'] if uid == active['user_a'] else active['user_a']
            accept_offer = json.loads(active['time_proposal_json'])['offer']
        if accept_offer and (not clock or not offer_open(clock) or supplied_week is None or
                             (not area and not shared)):
            raise ApiError('state_conflict', 'Refresh the Thursday offers before accepting.', 409)
        a, b = [db.load_json_field(db.fetch_one(conn, 'User', id=who)['stats_json'], {}) for who in (active['user_a'], active['user_b'])]
        if not date_alignment.ready_for_pair(a, b):
            raise ApiError('alignment_required', 'Both partners must complete date alignment.', 409)
        other = active['user_b'] if proposer == active['user_a'] else active['user_a']
        mine = slots(conn, lid, proposer, week)
        if accept_offer:
            if not mine or (day, meal) not in offered_slots(conn, lid, other, week):
                raise ApiError('state_conflict', 'This offer changed. Refresh the calendar.', 409)
        elif (day, meal) not in mine or (day, meal) not in slots(conn, lid, other, week):
            raise ApiError('overlap_required', 'Both partners must select this slot.', 409)
        for who in (active['user_a'], active['user_b']):
            async_rehearsal.require_intro_complete(conn, who)
            require_paid(conn, who, payments.AVAILABILITY, availability_scope(conn,lid))
        if proposal_id is None:
            # A second phone can still be showing Propose when the other
            # member has already proposed. Return the pending review, never
            # interpret a second proposal as consent.
            if proposal and not proposal['mine'] and suggest_restaurants.coordinated():
                return None
            booking_coordination.validate_choice(conn, proposer, lid, week, area, accept_offer)
            if proposal:
                if proposal['mine'] and (day, meal, area) == (proposal['day'], proposal['meal_slot'], proposal['neighbourhood']):
                    return None
                raise ApiError('state_conflict', 'Review the proposed time or update your availability first.', 409)
            pending = {'by':uid, 'week':target, 'cycle':expected, 'day':day, 'meal_slot':meal,
                       'neighbourhood':area, 'offer':accept_offer, 'id':uuid.uuid4().hex}
            if shared and not area:
                pending['shared_areas']=shared
            sql(conn, 'UPDATE "LockIn" SET time_proposal_json=? WHERE id=?', (json.dumps(pending), lid))
            return None
        clear_proposal(conn, lid)
        venue = calendar_dating.suggest_venue(day, meal, a.get('diet'), b.get('diet'))
        shared = date_alignment.shared_cuisines(a.get('cuisine'), b.get('cuisine'))
        plan = dateplan.generate_plan(lid, {'day': day, 'meal_slot': meal},
            {**venue, 'cuisine': shared[0] if shared else venue.get('cuisine')}, stamp,
            'pay-your-own', {}, {}, {'budget_estimate': date_alignment.lower_budget(a.get('budget'), b.get('budget'), a.get('city'))})
        # Every cycle has its own identifier; old signatures/history remain scoped.
        pid = 'plan:'+lid
        if db.fetch_one(conn, 'DatePlan', id=pid):
            prior = db.fetch_one(conn, 'DateResolution', dateplan_id=pid)
            if not prior:
                raise ApiError('state_conflict', 'The previous date cycle must be resolved first.', 409)
            pid += ':'+uuid.uuid4().hex
        plan = {'id': pid, **plan}
        snapshot = booking_coordination.freeze(conn, proposer, lid, pid, day, meal,
                                               week=week, area=area, accept_offer=accept_offer)
        if accept_offer and (day, meal) not in mine and suggest_restaurants.coordinated():
            # Commit only the mutually agreed time alongside the frozen plan.
            # Keep all original choices and don't grant new sharing permissions.
            prefix = f'week:{week}:' if week is not None else ''
            save(conn, 'Availability', {'id': prefix + 'agreed-' + uuid.uuid4().hex,
                                        'lockin_id': lid, 'user_id': proposer,
                                        'day': day, 'meal_slot': meal})
        if snapshot:
            # Phase 3 agrees preferences, never fabricates a restaurant booking.
            plan['venue'] = 'Restaurant booking pending'
            plan['cuisine'] = snapshot['cuisines'][0]
            plan['budget_estimate'] = snapshot['budget_bands'][0]
        for key in ('selections_a_json', 'selections_b_json'):
            plan[key] = json.dumps(plan[key])
        save(conn, 'DatePlan', plan)
        import push_service
        push_service.notify(conn, active['user_b'] if active['user_a'] == uid else active['user_a'], 'date_proposed', pid)
        return plan


def no_overlap(conn, uid, lid, choice):
    """Existing web recovery, serialized with confirmation; API follows in block 4."""
    if choice not in ('return_to_pool', 'next_weekend'):
        raise ApiError('validation_error', 'Choose a calendar recovery action.')
    with transition(conn, uid, lid=lid):
        active = pair(conn, uid, lid)
        if current_plan(conn, lid):
            raise ApiError('state_conflict', 'A date plan already exists.', 409)
        if calendar_dating.compute_overlap(slots(conn, lid, active['user_a']), slots(conn, lid, active['user_b'])):
            raise ApiError('state_conflict', 'The pair already has shared availability.', 409)
        if choice == 'return_to_pool':
            save(conn, 'LockIn', {**active, **lockin.release(active, 'no calendar overlap')})
        else:
            sql(conn, 'DELETE FROM "Availability" WHERE lockin_id=?', (lid,))


def can_retry_weekend(conn, plan, clock):
    # Explicit recovery for an unfinished rehearsal only. Never cancel or
    # resolve a signed date, a real booking or an outstanding decision.
    from datetime import date, timedelta
    import billing_catalog
    import manual_restaurants
    import clock as timeline
    if (week_for(clock) is None or not billing_catalog.payment_bypass() or manual_restaurants.modes()
            or plan['status'] != 'pending_signatures'):
        return False
    monday = timeline.WEEK_ONE_MONDAY + timedelta(weeks=clock.week-1)
    return (date.fromisoformat(plan['datetime'][:10]) < monday
            and not db.fetch_one(conn, 'DateResolution', dateplan_id=plan['id']))


def retry_weekend(conn, uid, pid, clock):
    with transition(conn, uid, pid=pid):
        _, plan = owned_plan(conn, uid, pid)
        if not can_retry_weekend(conn, plan, clock):
            raise ApiError('state_conflict', 'Only an unsigned plan from an earlier test week can be retried.', 409)
        save(conn, 'DateResolution', {'id':pid, 'dateplan_id':pid, 'kind':'expired_rehearsal',
                                       'actor_id':uid, 'created_at':str(clock)})
        sql(conn, 'UPDATE "DatePlan" SET status=? WHERE id=?', ('cancelled', pid))
        # Keep the match and all prior signatures. New plan IDs require fresh signatures.


def selections(conn, uid, pid, body):
    if any(value is not None and (not isinstance(value, str) or len(value) > 1000) for value in body.values()):
        raise ApiError('validation_error', 'Selections must be text of at most 1000 characters.')
    with transition(conn, uid, pid=pid):
        active, plan = owned_plan(conn, uid, pid)
        if plan['status'] != 'pending_signatures' or db.fetch_all(conn, 'Signature', dateplan_id=pid) or any(r.get('signed_name') for r in db.fetch_all(conn, 'Ceremony', kind=ceremony.DATE_AGREEMENT, scope_id=pid)):
            raise ApiError('state_conflict', 'Selections cannot change after signing begins.', 409)
        role = 'a' if active['user_a'] == uid else 'b'
        sql(conn, f'UPDATE "DatePlan" SET selections_{role}_json=? WHERE id=?', (json.dumps(body), pid))


def agreement_state(conn, uid, pid, now):
    return db.fetch_one(conn, 'Ceremony', user_id=uid, kind=ceremony.DATE_AGREEMENT, scope_id=pid) or ceremony.new_state(uid, ceremony.DATE_AGREEMENT, pid, now)


def persist_signature(conn, active, pid, uid, flags, now, verified):
    sig = dateplan.sign(pid, uid, flags, now, verified)
    save(conn, 'Signature', {'id': pid+':'+uid, **sig})
    if dateplan.is_confirmed(db.fetch_all(conn, 'Signature', dateplan_id=pid), active['user_a'], active['user_b']):
        sql(conn, 'UPDATE "DatePlan" SET status=? WHERE id=?', ('confirmed', pid))
        import push_service
        for who in (active['user_a'], active['user_b']):
            push_service.notify(conn, who, 'date_confirmed', pid)


def venue_step(conn, uid, plan):
    """Use the saved pair selection. A vote alone never unlocks signing."""
    if plan['status'] != 'pending_signatures':
        return None
    import restaurant_service, suggest_restaurants, manual_restaurants
    pid = plan['id']
    saved = db.fetch_one(conn, 'BookingSnapshot', dateplan_id=pid)
    if not saved:  # Older fixed-venue plans have no picker.
        return None
    snapshot = db.load_json_field(saved['payload_json'], {})
    if snapshot.get('mode') == 'manual' or (suggest_restaurants.enabled() and suggest_restaurants.suggestion_snapshot(snapshot)):
        if db.fetch_one(conn, 'ManualRestaurantAllocation', id=pid):
            return None
        if not manual_restaurants.modes():
            return None
        votes = suggest_restaurants.load(conn, pid)
        if votes.get('selected'):
            return None
        if votes.get('state') == 'different':
            return 'You chose different venues. Choose the same option to sign.'
        pair_row = db.fetch_one(conn, 'LockIn', id=plan['lockin_id'])
        choices = votes.get('votes', {})
        if not choices and plan.get('manual_votes_json') and manual_restaurants.enabled():
            visible = manual_restaurants.view(conn, uid, pid)
            my_role = 'a' if pair_row['user_a'] == uid else 'b'
            their_role = 'b' if my_role == 'a' else 'a'
            choices = {role:visible[key] for role,key in ((my_role,'my_approval'),(their_role,'partner_approval')) if visible[key]}
        mine = choices.get('a' if pair_row['user_a']==uid else 'b')
    elif restaurant_service.enabled():
        booking = restaurant_service.load(conn, pid)
        if booking.get('selected') and booking['state'] in ('ready_to_pay','payment_failed','confirmed','unknown'):
            return None
        choices = booking.get('approvals', {}) if booking['state']=='shortlist' else {}
        mine = choices.get(uid)
    else:
        return None
    if mine and len(set(choices.values())) > 1:
        return 'Your choices differ. Choose the same venue to unlock the agreement.'
    if mine:
        return 'You selected a venue. Waiting for your match to choose the same option.'
    if choices:
        return 'Your match selected a venue. Review their choice and agree on one option.'
    return 'Time saved. Choose a venue before reading and signing the agreement.'


def require_venue(conn, uid, plan):
    message = venue_step(conn, uid, plan)
    if message:
        raise ApiError('venue_required', message, 409)


def legacy_sign(conn, uid, pid, flags, now, verify_face):
    """Preserve the older HTML checkbox flow, with the same atomic mirror."""
    with transition(conn, uid, pid=pid):
        import identity_capture
        if identity_capture.enabled():
            raise ApiError('agreement_required', 'Use the agreement signing flow in the updated app.', 409)
        active, plan = owned_plan(conn, uid, pid)
        require_venue(conn, uid, plan)
        require_paid(conn, uid, payments.AGREEMENT, pid)
        existing = db.fetch_one(conn, 'Signature', dateplan_id=pid, user_id=uid)
        if existing and dateplan.is_fully_acknowledged(existing):
            return
        persist_signature(conn, active, pid, uid, flags, now, verify_face(uid, bool(existing)))


def agreement(conn, uid, pid, body, now, verify_face, clauses=None):
    with transition(conn, uid, pid=pid):
        active, plan = owned_plan(conn, uid, pid)
        require_venue(conn, uid, plan)
        require_paid(conn, uid, payments.AGREEMENT, pid)
        state = agreement_state(conn, uid, pid, now)
        if 'document_sha256' in body and body['document_sha256'] != ceremony.freeze_document(state, clauses or ceremony.clauses_for(ceremony.DATE_AGREEMENT))['document_sha256']:
            raise ApiError('agreement_changed', 'Refresh and read the agreement again before signing.', 409)
        step = body['step']
        current = ceremony.next_step(state)
        if step not in (ceremony.PLAYBOOK, ceremony.SIGN, ceremony.FACE):
            raise ApiError('validation_error', 'Unknown agreement step.')
        if step == ceremony.SIGN:
            name, acks = body.get('signed_name'), body.get('acks')
            if not isinstance(name, str) or not name.strip() or len(name) > 200 or not isinstance(acks, list) or any(not isinstance(k, str) for k in acks) or set(acks) != set(ceremony.ack_keys(ceremony.DATE_AGREEMENT)) or len(acks) != len(set(acks)):
                raise ApiError('validation_error', 'Supply your name and every required acknowledgement.')
        if ceremony.STEP_KEYS.index(step) < ceremony.STEP_KEYS.index(current):
            if step == ceremony.SIGN and state['signed_name'] != body['signed_name'].strip():
                raise ApiError('state_conflict', 'The recorded signature cannot be replaced.', 409)
            return state
        if step != current:
            raise ApiError('state_conflict', 'Complete the preceding agreement step first.', 409)
        if step == ceremony.PLAYBOOK and not state.get('document_json'):
            # A partner may finish voting between the initial read and the pair lock.
            import suggest_restaurants
            venue = suggest_restaurants.agreement_venue(conn, plan)
            if venue and not any(c.get('n') == '2' and c.get('body') == venue for c in clauses or ()):
                raise ApiError('agreement_changed', 'Refresh and review the agreed restaurant.', 409)
        if step == ceremony.PLAYBOOK:
            state = ceremony.ack_playbook(ceremony.freeze_document(state, clauses or ceremony.clauses_for(ceremony.DATE_AGREEMENT)))
        elif step == ceremony.SIGN:
            state = ceremony.sign(state, body['signed_name'], body['acks'], now)
        else:
            import identity_capture
            import agreement_face_match
            import agreement_liveness
            live_id = agreement_liveness.passed(conn, uid, pid)
            identity_ok = identity_capture.completion_method(conn, uid)
            if runtime.production() and not live_id:
                raise ApiError('identity_pending', 'Complete your live face check for this date first.', 409)
            if live_id:
                identity_ok = agreement_liveness.method()
            elif identity_ok != 'provider_result' and agreement_face_match.environment():
                identity_ok = agreement_face_match.method(conn, uid, pid)
            if identity_capture.enabled() and not identity_ok:
                raise ApiError('identity_pending', 'Your identity check must be approved before completing this agreement.', 409)
            if not identity_ok and not verify_face(uid):
                raise ApiError('face_simulation_failed', 'The simulated face step failed; you may retry.', 409)
            state = ceremony.capture_face(state)
            state['face_method'] = identity_ok if identity_ok else 'beta_simulation'
            state['identity_capture_id'] = live_id or (db.fetch_one(conn, 'IdentityCapture', id=uid)['capture_id'] if identity_ok else None)
        if ceremony.is_complete(state):
            state = ceremony.complete(state, now)
        save(conn, 'Ceremony', state)
        if ceremony.is_complete(state):
            persist_signature(conn, active, pid, uid, {k: k in ceremony.signed_acks(state) for k in dateplan.ACK_FIELDS}, now, True)
        return state
