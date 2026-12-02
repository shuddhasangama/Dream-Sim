"""next-fixes item 9 (owner, 2 Dec): a dating member with no match this week is told the real reason, decided on
the server (week_waiting.py), and the exact next arrival. Before this, everyone with an empty week read "Nobody fit
both your REACH and theirs", even a member verified on Wednesday whom week_service.reciprocal_offer holds until
next week regardless of filters."""
import json

import db
import week_waiting
from clock import SimulationClock
from test_segment_efg_routes import RouteTestCase


class WeekWaitingTests(RouteTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.make_user('u1'))
        self.make_user('u2')

    def member(self, **stats):
        row = db.fetch_one(self.conn, 'User', id='u1')
        merged = {**json.loads(row['stats_json'] or '{}'), 'city': 'Bengaluru', **stats}
        db.insert_row(self.conn, 'User', {**row, 'stats_json': json.dumps(merged)})
        self.conn.commit()
        from generate_users import from_user_row        # the same shape the week API passes in
        return from_user_row(db.fetch_one(self.conn, 'User', id='u1'))

    def test_verified_after_this_weeks_matching_is_joined_late_not_filters(self):
        # Wed 2 Dec 2026 15:30 IST is in week 48; matching ran Mon 30 Nov 12:00.
        user = self.member(verified_at='2026-12-02T10:00:00+00:00')
        got = week_waiting.reason(self.conn, user, SimulationClock.at(48, 'Wed', 20))
        self.assertEqual(got['code'], 'joined_late')
        self.assertFalse(got['review_reach'])
        self.assertNotIn('REACH', got['message'])

    def test_verified_before_matching_ran_points_at_filters(self):
        user = self.member(verified_at='2026-11-25T10:00:00+00:00')                    # the week before
        got = week_waiting.reason(self.conn, user, SimulationClock.at(48, 'Wed', 20))
        self.assertEqual(got['code'], 'filters')
        self.assertTrue(got['review_reach'])
        user = self.member(verified_at='2026-11-30T05:00:00+00:00')                    # Mon 10:30 IST, before 12:00
        self.assertEqual(week_waiting.reason(self.conn, user, SimulationClock.at(48, 'Wed', 20))['code'], 'filters')

    def test_city_not_open_or_paused_and_not_verified(self):
        self.assertEqual(week_waiting.reason(self.conn, self.member(city='Hyderabad'), SimulationClock.at(48, 'Tue', 9))['code'], 'city_not_ready')
        db.insert_row(self.conn, 'DiscoveryMarket', dict(id='BLR', discovery=1, verification=1, payments=1, restaurants=1,
                                                         support=1, paused=1, updated_at=0))
        self.conn.commit()
        self.assertEqual(week_waiting.reason(self.conn, self.member(), SimulationClock.at(48, 'Tue', 9))['code'], 'city_not_ready')
        user = {**self.member(), 'bgv_status': 'pending'}
        self.assertEqual(week_waiting.reason(self.conn, user, SimulationClock.at(48, 'Tue', 9))['code'], 'not_verified')

    def test_next_matches_is_the_exact_next_match_1_reveal(self):
        self.assertEqual(week_waiting.next_matches(SimulationClock.at(48, 'Mon', 9)), {'week': 48, 'day': 'Mon', 'hour': 12})
        self.assertEqual(week_waiting.next_matches(SimulationClock.at(48, 'Mon', 12)), {'week': 49, 'day': 'Mon', 'hour': 12})
        self.assertEqual(week_waiting.next_matches(SimulationClock.at(48, 'Wed', 20)), {'week': 49, 'day': 'Mon', 'hour': 12})

    def test_week_api_carries_the_reason_for_a_no_match_member(self):
        self.member(verified_at='2026-01-07T10:00:00+00:00')                             # week 1, Wednesday
        self.set_clock(week=1, day='Wed', hour=20)
        body = self.client.get('/api/v1/week').json['data']
        self.assertEqual(body['mode'], 'dating')
        self.assertEqual(body['waiting']['code'], 'joined_late')
        self.assertEqual(body['waiting']['next'], {'week': 2, 'day': 'Mon', 'hour': 12})

    def test_a_locked_in_member_has_no_waiting_block(self):
        self.member()
        self.make_lockin('u1', 'u2')
        self.set_clock(week=1, day='Wed', hour=20)
        body = self.client.get('/api/v1/week').json['data']
        self.assertEqual(body['mode'], 'locked_in')
        self.assertIsNone(body['waiting'])
