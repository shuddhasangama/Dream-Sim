"""Atomic weekly generation and decisions shared by web and JSON adapters."""
from contextlib import contextmanager

import auth_sessions
import async_rehearsal
import cadence
import clock as clock_module
import db
import lockin
import meeting_area
import signup_verification
import fixed_test_pairs
from api_contract import ApiError
from generate_users import from_user_row

sql = auth_sessions.sql


def lock_users(conn, *uids):
    """perf-rowlock: lock exactly these members' User rows (sorted, so two
    transactions always take them in the same order and cannot deadlock).
    Replaces the old table-wide LOCK TABLE, which serialised every member."""
    db.lock_user_rows(conn, *uids)


@contextmanager
def transition(conn, *uids, serialize=None):
    # Serialises only the members involved (row locks), shared by the HTML and
    # JSON paths; no commit-per-row helpers inside.
    # serialize: optional advisory-lock name for work that allocates across
    # members (weekly generation). Always taken BEFORE row locks; decisions never
    # take it, so likes stay row-level and cannot deadlock with generation.
    with auth_sessions.transaction(conn):
        if serialize and db._is_postgres_connection(conn):
            sql(conn, 'SELECT pg_advisory_xact_lock(hashtext(?))', ('dhashu:' + serialize,))
        lock_users(conn, *uids)
        yield


def active_for(conn, uid):
    row = sql(conn, '''SELECT * FROM "LockIn"
        WHERE status = ? AND (user_a = ? OR user_b = ?) LIMIT 1''',
              ('active', uid, uid)).fetchone()
    return dict(row) if row else None


def status(row, clock):
    return cadence.match_status({
        'revealed_at': clock_module.SimulationClock.parse(row['week'], row['revealed_at']),
        'window_closes_at': clock_module.SimulationClock.parse(row['week'], row['window_closes_at']),
        'action': row['action']}, clock)


def remember(conn, uid, other, week):
    """One record per allocated pair, including cards that have yet to open."""
    import uuid
    a, b = sorted((uid, other))
    sql(conn, """INSERT INTO "WeeklyIntroduction" (id,user_a,user_b,week)
        VALUES (?,?,?,?) ON CONFLICT (user_a,user_b,week) DO NOTHING""",
        (uuid.uuid4().hex, a, b, week))


def recent_partners(conn, uid, week):
    # Also consult both directions of pre-upgrade cards and historical pairs.
    # Current-week entries prevent a re-offer after an early release.
    since = max(1, week - 8)
    # Independent rehearsals need the reciprocal card generated separately.
    until = week - 1 if async_rehearsal.enabled() else week
    recent = set()
    for table, left, right in (('WeeklyIntroduction','user_a','user_b'),
                               ('Match','user_id','candidate_id'), ('LockIn','user_a','user_b')):
        rows = sql(conn, f"""SELECT {left},{right} FROM "{table}"
            WHERE ({left}=? OR {right}=?) AND week BETWEEN ? AND ?""",
            (uid, uid, since, until))
        recent.update(r[right] if r[left] == uid else r[left] for r in rows)
    return recent


def eligible_user(conn, uid):
    row = db.fetch_one(conn, 'User', id=uid)
    import account_deletion
    if (not row or row['journey_state'] != 'dating' or not __import__('launch_controls').cleared(row['bgv_status'])
            or uid in account_deletion.hidden_ids(conn)):
        raise ApiError('matching_unavailable', 'Matching requires verified Dating profiles.', 403)
    import match_checks
    return match_checks.attach(conn,[from_user_row(row)])[0]


def prepare(conn, uid, clock):
    import reviewer_accounts
    if reviewer_accounts.is_reviewer(conn, uid):
        return []        # client answer 9: a store reviewer is never offered a real member
    import discovery
    if discovery.enabled():
        discovery.prepare(conn,uid,discovery.cycle_for(clock))
        return []
    import dating_deadlines
    dating_deadlines.expire(conn, clock)
    if not async_rehearsal.enabled():
        return prepare_pool(conn, clock, uid)
    # Independent asynchronous rehearsals retain the single-member generator.
    with transition(conn, uid, serialize=f'week-generation:{clock.week}'):
        user = eligible_user(conn, uid)
        if active_for(conn, uid):
            raise ApiError('reach_locked', 'You are already locked in.', 409)
        if uid in fixed_test_pairs.configured():
            assigned = db.fetch_all(conn, 'Match', user_id=uid, week=clock.week)
            if not (len(assigned) == 1 and assigned[0]['id'].startswith('fixed:')
                    and assigned[0]['candidate_id'] == fixed_test_pairs.configured()[uid]):
                raise ApiError('test_pair_setup_required',
                               'Your assigned test pair needs operator setup. Run test_pairs_admin.py.', 409)
        existing = db.fetch_all(conn, 'Match', user_id=uid, week=clock.week)
        batch = db.fetch_one(conn, 'MatchBatch', user_id=uid, week=clock.week)
        if batch and (existing or clock.day_index >= 2):
            return visible_matches(conn, uid, existing)
        if not existing:
            reserved = fixed_test_pairs.configured()
            import account_deletion   # feat-delete: never matched once deletion is requested
            import member_safety
            hidden = account_deletion.hidden_ids(conn) | member_safety.blocked_ids(conn, uid)
            pool = [from_user_row(r) for r in db.fetch_all(conn, 'User', journey_state='dating') if r['id'] not in reserved and r['id'] not in hidden]
            import match_checks
            pool=match_checks.attach(conn,pool)
            active = db.fetch_all(conn, 'LockIn', status='active')
            locked = {uid for r in active for uid in (r['user_a'], r['user_b'])}
            recent = recent_partners(conn, uid, clock.week)
            generated = cadence.generate_week_matches(user, pool, clock.week, locked, recent)
            for m in generated:
                remember(conn, uid, m['candidate_id'], clock.week)
                sql(conn, '''INSERT INTO "Match"
                    (id,user_id,candidate_id,week,slot,revealed_at,window_closes_at)
                    VALUES (?,?,?,?,?,?,?)''',
                    (f'{uid}:{clock.week}:{m["slot"]}', uid, m['candidate_id'], clock.week,
                     m['slot'], str(m['revealed_at']), str(m['window_closes_at'])))
        # Persist even an empty result, so polling/pool changes cannot reshuffle a
        # user's week. Adopt existing legacy rows without changing their choices.
        if not batch:
            sql(conn, 'INSERT INTO "MatchBatch" (id,user_id,week,generated_at) VALUES (?,?,?,?)',
            (f'{uid}:{clock.week}', uid, clock.week, str(clock)))
        return visible_matches(conn, uid, db.fetch_all(conn, 'Match', user_id=uid, week=clock.week))


def _pool(conn):
    import launch_controls
    accounts = {r['user_id']: dict(r) for r in sql(conn, """
        SELECT user_id, auth_enabled, locked_at, deletion_due_at, reviewer, verification_required,
               verified_email, verified_phone FROM "Account"
    """, ())}
    locked = {r[k] for r in sql(conn, """SELECT user_a,user_b FROM "LockIn"
              WHERE status='active'""", ()) for k in ('user_a','user_b')}
    people, skills = {}, {}
    for row in db.fetch_all(conn, 'User', journey_state='dating'):
        uid = row['id']
        if (uid not in locked and launch_controls.cleared(row['bgv_status'])
                and signup_verification.matching_satisfied(accounts.get(uid))):
            people[uid] = from_user_row(row)
            skills[uid] = db.load_json_field(row['skills_json'], {}) or {}
    return people, skills


def _history(conn, week):
    from collections import Counter, defaultdict
    excluded, exposure = defaultdict(set), Counter()
    # Both cards, the ledger and a possible lock all describe ONE introduction.
    seen = set()
    for table, left, right in (('WeeklyIntroduction','user_a','user_b'),
                               ('Match','user_id','candidate_id'), ('LockIn','user_a','user_b')):
        for row in sql(conn, f"""SELECT {left},{right},week FROM "{table}"
                     WHERE week BETWEEN ? AND ?""", (max(1, week - 8), week)):
            a, b = sorted((row[left], row[right]))
            excluded[a].add(b)
            excluded[b].add(a)
            if row['week'] < week and (a,b,row['week']) not in seen:
                seen.add((a,b,row['week']))
                exposure.update((a,b))
    for block in sql(conn, 'SELECT user_id,candidate_id FROM "DiscoveryBlock"', ()):
        a, b = block['user_id'], block['candidate_id']
        excluded[a].add(b)
        excluded[b].add(a)
    return excluded, exposure


def _batch(conn, uid, clock):
    sql(conn, """INSERT INTO "MatchBatch" (id,user_id,week,generated_at)
                 VALUES (?,?,?,?) ON CONFLICT(user_id,week) DO NOTHING""",
        (f'{uid}:{clock.week}', uid, clock.week, str(clock)))


def _allocate(conn, clock):
    import weekly_allocation
    import push_service
    people, skills = _pool(conn)
    excluded, exposure = _history(conn, clock.week)
    cards = db.fetch_all(conn, 'Match', week=clock.week)
    pairs = weekly_allocation.allocate(people, skills, excluded, exposure, cards, clock)
    if not pairs:
        return 0
    # Optimise outside member locks, then revalidate the selected members in
    # one sorted lock order, shared with concurrent interest and profile edits.
    selected = {u for _, a, b in pairs for u in (a, b)}
    lock_users(conn, *selected)
    fresh, answers = _pool(conn)
    blocked = {frozenset((r['user_id'], r['candidate_id'])) for r in
               sql(conn, 'SELECT user_id,candidate_id FROM "DiscoveryBlock"', ())}
    saved = set()
    count = 0
    for slot, a, b in pairs:
        if (frozenset((a,b)) in blocked or any(fresh.get(u) != people[u]
                or answers.get(u) != skills[u] for u in (a,b))):
            continue
        reveal = max(clock, clock_module.checkpoint(clock.week, clock_module.MATCH_REVEAL_BY_SLOT[slot]))
        close = clock_module.checkpoint(clock.week, clock_module.MATCH_CLOSE_BY_SLOT[slot])
        remember(conn, a, b, clock.week)
        for owner, other in ((a,b), (b,a)):
            mid = f'{owner}:{clock.week}:{slot}'
            sql(conn, """INSERT INTO "Match"
                (id,user_id,candidate_id,week,slot,revealed_at,window_closes_at)
                VALUES (?,?,?,?,?,?,?)""",
                (mid,owner,other,clock.week,slot,str(reveal),str(close)))
            if owner not in saved:
                _batch(conn, owner, clock)
                saved.add(owner)
            if reveal == clock:
                push_service.notify(conn, owner, 'new_match', mid)
        count += 1
    return count


def scheduled_round(conn, clock):
    """Initial allocation at Monday noon, hourly catch-up through Tuesday.

    The same transaction records the completed hour and its jobs. Multiple
    web workers and restarts therefore cannot reshuffle or double-notify.
    """
    import dating_deadlines
    import discovery
    import push_service
    import time
    if discovery.enabled() or async_rehearsal.enabled():
        return
    phase = clock_module.phase(clock)
    if phase not in ('match_1_open', 'match_2_open', 'match_3_open'):
        return
    name = 'weekly.allocation.last'
    stamp = f'{clock.week}:{clock}'
    def previous():
        row = sql(conn, 'SELECT value FROM "AppSetting" WHERE key=?', (name,)).fetchone()
        return row['value'] if row else None
    if previous() == stamp:
        return
    dating_deadlines.expire(conn, clock)
    with transition(conn, serialize=f'week-generation:{clock.week}'):
        last = previous()
        if last == stamp:
            return
        # A future introduction gets its push only once it opens.
        slot = {'match_1_open':1, 'match_2_open':2, 'match_3_open':3}[phase]
        if slot > 1 and not (last and last.startswith(f'{clock.week}:{clock.day}:')
                             and last >= f'{clock.week}:{clock.day}:12'):
            for row in db.fetch_all(conn, 'Match', week=clock.week, slot=slot, action='none'):
                if status(row, clock) == 'open':
                    push_service.notify(conn, row['user_id'], 'new_match', row['id'])
        count = _allocate(conn, clock) if clock.day_index < 2 else 0
        sql(conn, """INSERT INTO "AppSetting" (key,value,updated_at,updated_by)
                 VALUES (?,?,?,?) ON CONFLICT(key) DO UPDATE SET
                 value=excluded.value,updated_at=excluded.updated_at,updated_by=excluded.updated_by""",
            (name,stamp,int(time.time()),'weekly-matching'))
    print(f'Weekly matching round complete week={clock.week} phase={phase} pairs_added={count}', flush=True)


def prepare_pool(conn, clock, uid):
    """Same week lock and pool for the scheduled run and a member's catch-up."""
    with transition(conn, serialize=f'week-generation:{clock.week}'):
        eligible_user(conn, uid)
        if active_for(conn, uid):
            raise ApiError('reach_locked', 'You are already locked in.', 409)
        existing = db.fetch_all(conn, 'Match', user_id=uid, week=clock.week)
        if existing or clock.day_index >= 2:
            _batch(conn, uid, clock)
            return visible_matches(conn, uid, existing)
        if clock_module.phase(clock) == 'before_week_start':
            raise ApiError('week_not_started', 'The matching week has not opened.', 409)
        _allocate(conn, clock)
        _batch(conn, uid, clock)
        return visible_matches(conn, uid, db.fetch_all(conn, 'Match', user_id=uid, week=clock.week))


def decide(conn, uid, match_id, action, pass_reason, clock, area=None):
    if __import__('discovery').enabled():
        raise ApiError('discovery_required','Update the app and use daily discovery to choose a pairing.',409)
    if action not in ('interest', 'pass'):
        raise ApiError('validation_error', 'Action must be interest or pass.')
    if pass_reason is not None and (not isinstance(pass_reason, str) or len(pass_reason) > 1000):
        raise ApiError('validation_error', 'Pass reason must be text of at most 1000 characters.')
    if action == 'interest' and pass_reason:
        raise ApiError('validation_error', 'Pass reason applies only to pass.')
    reason = (pass_reason or '').strip() or None if action == 'pass' else None
    # The candidate never changes on a Match row, so it can be read before locking.
    peek = db.fetch_one(conn, 'Match', id=match_id)   # transition() then owns the commit boundary
    with transition(conn, uid, peek['candidate_id'] if peek and peek['user_id'] == uid else None):
        row = db.fetch_one(conn, 'Match', id=match_id)
        if row is None or row['user_id'] != uid:
            raise ApiError('not_found', 'Match not found.', 404)
        import member_safety
        member_safety.require_unblocked(conn, uid, row['candidate_id'])
        user = eligible_user(conn, uid)
        if row['action'] != 'none':
            if row['action'] == action and row['pass_reason'] == reason:
                return {'match_id': row['id'], 'action': action, 'replayed': True}
            raise ApiError('state_conflict', 'A decision has already been recorded.', 409)
        if row['week'] != clock.week or status({**row, 'action':'none'}, clock) != 'open':
            raise ApiError('match_window_closed', 'This match is not open for a decision.', 409)
        if active_for(conn, uid):
            raise ApiError('reach_locked', 'You are already locked in.', 409)
        their = db.fetch_one(conn, 'Match', user_id=row['candidate_id'], candidate_id=uid, week=row['week'])
        choice = None
        if action == 'interest':
            if not fixed_test_pairs.permits(uid, row['candidate_id']):
                raise ApiError('match_unavailable', 'This test profile has an assigned partner.', 409)
            if uid in fixed_test_pairs.configured():
                try:
                    fixed_test_pairs.validate_accounts(conn, (uid, row['candidate_id']))
                except ValueError as exc:
                    raise ApiError('match_unavailable', str(exc), 409)
            if not signup_verification.matching_satisfied(db.fetch_one(conn, 'Account', user_id=uid)):
                raise ApiError('contact_verification_required', 'Verify your email or phone first.', 403)
            import date_preferences   # client answer 3: mandatory before a match is accepted
            date_preferences.require(conn, uid, 'accept a match')
            if not visible_matches(conn, uid, [row]):
                raise ApiError('match_unavailable', 'This introduction is no longer available.', 409)
            candidate = eligible_user(conn, row['candidate_id'])
            choice = meeting_area.check(user, candidate, area)
            if their and their['action'] == 'pass':
                raise ApiError('match_unavailable', 'This introduction has ended.', 409)
            if their and their['action'] == 'interest' and their.get('meeting_area') not in (None, choice):
                raise ApiError('match_unavailable', 'The shared date area has changed. Refresh your week.', 409)
            if active_for(conn, row['candidate_id']):
                raise ApiError('match_unavailable', 'This match is no longer available.', 409)
        sql(conn, 'UPDATE "Match" SET action = ?, pass_reason = ?, meeting_area = ? WHERE id = ?',
            (action, reason, choice, row['id']))
        if action == 'interest' and their and their['action'] == 'interest':
            # Both approvals were checked when submitted; also check the other
            # side now in case their contact approval has since been revoked.
            if not signup_verification.matching_satisfied(db.fetch_one(conn, 'Account', user_id=row['candidate_id'])):
                raise ApiError('match_unavailable', 'This match is no longer available.', 409)
            pair = lockin.on_mutual_interest(uid, row['candidate_id'], row['week'], clock)
            lid = f'lockin:{"|".join(sorted([uid, row["candidate_id"]]))}:{row["week"]}'
            if db.fetch_one(conn, 'LockIn', id=lid):
                raise ApiError('state_conflict', 'This pairing has already completed its matching cycle.', 409)
            sql(conn, '''INSERT INTO "LockIn" (id,user_a,user_b,week,created_at,status,meeting_area)
                        VALUES (?,?,?,?,?,?,?)''',
                (lid, pair['user_a'], pair['user_b'], pair['week'], pair['created_at'], pair['status'], choice))
            import push_service   # push batch: the partner learns it on their phone (no names)
            push_service.notify(conn, row['candidate_id'], 'mutual_interest', lid)
            if async_rehearsal.enabled():
                async_rehearsal.transfer_drafts(conn, lid, (uid, row['candidate_id']), row['week'])
            for owner, partner in ((uid, row['candidate_id']), (row['candidate_id'], uid)):
                # Old batches may pre-date the introduction ledger.
                for card in db.fetch_all(conn, 'Match', user_id=owner, week=clock.week):
                    remember(conn, owner, card['candidate_id'], clock.week)
                sql(conn, 'DELETE FROM "Match" WHERE user_id = ? AND week = ? AND candidate_id <> ?',
                    (owner, clock.week, partner))
        return {'match_id': row['id'], 'action': action, 'replayed': False}


def visible_matches(conn, uid, rows):
    import account_deletion
    import launch_controls
    import member_safety
    import reach_access
    import partner_preferences
    if not rows:
        return []
    hidden = account_deletion.hidden_ids(conn) | member_safety.blocked_ids(conn, uid)
    if uid in hidden:
        return []
    owner = from_user_row(db.fetch_one(conn, 'User', id=uid))
    visible = []
    for row in rows:
        other = row['candidate_id']
        if other in hidden or active_for(conn, other):
            continue
        if sql(conn, """SELECT 1 FROM "LockIn" WHERE week=? AND
                ((user_a=? AND user_b=?) OR (user_a=? AND user_b=?))""",
                (row['week'], uid, other, other, uid)).fetchone():
            continue
        # The other member can have lost their reciprocal card after locking
        # elsewhere. Do not resurrect this stale offer on a subsequent release.
        if not async_rehearsal.enabled():
            allocated = sql(conn, """SELECT 1 FROM "WeeklyIntroduction"
                WHERE user_a=? AND user_b=? AND week=?""", (*sorted((uid, other)), row['week'])).fetchone()
            if allocated and not db.fetch_one(conn,'Match',user_id=other,candidate_id=uid,week=row['week']):
                continue
        candidate = db.fetch_one(conn, 'User', id=other)
        if not candidate or candidate['journey_state'] != 'dating' or not launch_controls.cleared(candidate['bgv_status']):
            continue
        person = from_user_row(candidate)
        if (reach_access.visible(owner, person) and reach_access.visible(person, owner)
                and partner_preferences.fits(owner['preferences'], person['stats'])
                and partner_preferences.fits(person['preferences'], owner['stats'])
                and meeting_area.shared(owner, person)):
            visible.append(row)
    return sorted(visible, key=lambda r: r['slot'])
