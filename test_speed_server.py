"""speed-verify (server): the batched discovery exclusion gives exactly the old per-pair
answers; the short REACH pool cache serves the same pool, is cleared by the writes it
depends on, never serves a member who asked to be deleted, and is off when set to 0;
every API answer carries Server-Timing (total time only)."""
import os
import re
from unittest import mock

import app as app_module
import db
import discovery
import reach_cache
import test_week_api

_Week = type('_Week', (test_week_api.WeekApiTests,),
             {k: None for k in dir(test_week_api.WeekApiTests) if k.startswith('test_')})
OTHERS = ['u_a', 'u_b', 'u_c', 'u_d', 'u_e', 'u_f']


class ExclusionAndCacheTests(_Week):
    def setUp(self):
        super().setUp()
        for uid in OTHERS:
            self.make_user(uid)
        # A Vision for everyone, so REACH can count them (an empty Vision is never counted).
        self.conn.execute('UPDATE "User" SET vision_json = ?', ('[{"key": "Kids", "stance": ["Yes"]}]',))
        self.conn.commit()
        reach_cache.clear()
        self.addCleanup(reach_cache.clear)

    def add(self, table, row):
        db.insert_row(self.conn, table, row)
        self.conn.commit()

    def test_batched_exclusion_matches_the_per_pair_rule_in_both_directions(self):
        me = 'owner'
        self.add('DiscoveryBlock', {'id': 'b1', 'user_id': me, 'candidate_id': 'u_a'})                    # I blocked
        self.add('DiscoveryBlock', {'id': 'b2', 'user_id': 'u_b', 'candidate_id': me})                    # they blocked me
        self.add('DiscoveryDecision', {'id': 'd1', 'user_id': me, 'candidate_id': 'u_c', 'action': 'pass', 'updated_at': 1})
        self.add('DiscoveryDecision', {'id': 'd2', 'user_id': 'u_d', 'candidate_id': me, 'action': 'interest', 'updated_at': 1})   # not excluding
        match = {'week': 1, 'slot': 1, 'revealed_at': 't', 'window_closes_at': 't', 'action': 'pass'}
        self.add('Match', {'id': 'm1', 'user_id': me, 'candidate_id': 'u_e', **match})                   # legacy pass…
        self.add('DiscoveryDecision', {'id': 'd3', 'user_id': me, 'candidate_id': 'u_e', 'action': 'reset', 'updated_at': 2})   # …reopened
        self.add('Match', {'id': 'm2', 'user_id': 'u_f', 'candidate_id': me, **match})                   # their legacy pass
        self.add('LockIn', {'id': 'l1', 'user_a': 'partner', 'user_b': me, 'week': 1, 'created_at': 't', 'status': 'released'})
        expected = {b for b in OTHERS + ['partner', 'stranger'] if discovery.excluded(self.conn, me, b)}
        self.assertEqual(discovery.excluded_ids(self.conn, me) & set(OTHERS + ['partner', 'stranger']), expected)
        self.assertEqual(expected, {'u_a', 'u_b', 'u_c', 'u_f', 'partner'})                              # the rules, spelled out

    def test_batched_compatibility_gives_the_per_pair_answer_for_every_member(self):
        # adithya-merge (scale): discovery.prepare() reads its facts once (discovery.Batch). For every
        # member, with blocks, passes, a reopened pass, a past lock-in, an active lock-in, an allocation
        # and a deletion request, compatible() with the batch equals the per-pair answer.
        me = 'owner'
        self.add('DiscoveryBlock', {'id': 'b1', 'user_id': me, 'candidate_id': 'u_a'})
        self.add('DiscoveryDecision', {'id': 'd1', 'user_id': 'u_b', 'candidate_id': me, 'action': 'pass', 'updated_at': 1})
        match = {'week': 1, 'slot': 1, 'revealed_at': 't', 'window_closes_at': 't', 'action': 'pass'}
        self.add('Match', {'id': 'm1', 'user_id': me, 'candidate_id': 'u_c', **match})
        self.add('DiscoveryDecision', {'id': 'd3', 'user_id': me, 'candidate_id': 'u_c', 'action': 'reset', 'updated_at': 2})
        self.add('LockIn', {'id': 'l2', 'user_a': 'u_d', 'user_b': 'u_e', 'week': 1, 'created_at': 't', 'status': 'active'})
        self.conn.execute('UPDATE "Account" SET deletion_due_at = 1 WHERE user_id = ?', ('u_f',))
        self.conn.commit()
        with app_module.app.test_request_context():
            cycle = discovery.cycle_for(app_module.get_clock())
        rows = db.fetch_all(self.conn, 'User')
        people = discovery.members_from_rows(self.conn, rows)
        user = discovery.member(self.conn, me)
        batch = discovery.Batch(self.conn, me, cycle)
        for other in people:
            with self.subTest(other=other['user_id']):
                self.assertEqual(discovery.compatible(self.conn, user, other, cycle, batch),
                                 discovery.compatible(self.conn, user, other, cycle))
                self.assertEqual(other, discovery.member(self.conn, other['user_id']))    # same member view
        other_batch = discovery.Batch(self.conn, 'u_a', cycle)                         # another member's batch is ignored
        self.assertEqual(discovery.compatible(self.conn, user, people[0], cycle, other_batch),
                         discovery.compatible(self.conn, user, people[0], cycle))

    def candidates(self, uid='owner'):
        with app_module.app.test_request_context():          # the app opens its own connection to the test database
            return app_module._reach_candidates(app_module.load_user(uid))

    def test_cache_serves_the_same_pool_and_clears_on_dependent_writes(self):
        with mock.patch.dict(os.environ, {'DHASHU_REACH_CACHE_SECONDS': '15'}), \
                mock.patch.object(app_module, 'load_pool', wraps=app_module.load_pool) as pool:
            first = self.candidates()
            second = self.candidates()
            self.assertGreater(len(first), 3)                                         # a real pool, not an empty one
            self.assertEqual([u['user_id'] for u in first], [u['user_id'] for u in second])
            self.assertEqual(pool.call_count, 1)                                     # second answer from the cache
            db.insert_row(self.conn, 'User', dict(db.fetch_one(self.conn, 'User', id='u_a')))   # any member write
            self.conn.commit()
            self.candidates()
            self.assertEqual(pool.call_count, 2)
            reach_cache.invalidate('owner')                                         # a discovery decision does this
            self.candidates()
            self.assertEqual(pool.call_count, 3)
        with mock.patch.dict(os.environ, {'DHASHU_REACH_CACHE_SECONDS': '0'}), \
                mock.patch.object(app_module, 'load_pool', wraps=app_module.load_pool) as pool:
            self.candidates(); self.candidates()
            self.assertEqual(pool.call_count, 2)                                     # off when 0

    def test_own_profile_change_is_a_different_key(self):
        with app_module.app.test_request_context():
            user = app_module.load_user('owner')
        key = reach_cache.fingerprint(user)
        changed = {**user, 'preferences': {**user['preferences'], 'fixed': {'dealbreakers': ['x']}}}
        self.assertNotEqual(key, reach_cache.fingerprint(changed))

    def test_deletion_request_is_never_served_from_the_cache(self):
        with mock.patch.dict(os.environ, {'DHASHU_REACH_CACHE_SECONDS': '15'}):
            with app_module.app.test_request_context():
                owner = app_module.load_user('owner')
                self.assertIn('stranger', [u['user_id'] for u in app_module._reach_everyone(owner)])
            # Deletion requested by raw SQL (bypasses the write hook) — still excluded at once.
            self.conn.execute('UPDATE "Account" SET deletion_due_at = 1 WHERE user_id = ?', ('stranger',))
            self.conn.commit()
            with app_module.app.test_request_context():
                self.assertNotIn('stranger', [u['user_id'] for u in app_module._reach_everyone(owner)])

    def test_api_answers_carry_server_timing_without_personal_data(self):
        r = self.client.get('/api/v1/journey/status', headers=self.headers['owner'])
        self.assertEqual(r.status_code, 200)
        self.assertRegex(r.headers['Server-Timing'], r'^app;dur=\d+(\.\d)?$')
        self.assertIsNone(re.search('owner|@', r.headers['Server-Timing']))
