"""feat-exit: one-sided exit. Either partner can start ending the relationship stage; the
other cannot block it. Their input has a 72-hour window, after which the exit completes on
its own (audited) and the 14-day cool-off starts. Reasons are private to each member."""
import json
import time
from unittest import mock

import db
import relationship_service as service
import test_relationship_api as base

_Base = type('_Base', (base.RelationshipApiTests,), {k: None for k in dir(base.RelationshipApiTests) if k.startswith('test_')})


class OneSidedExitTests(_Base):
    def start(self, uid='owner', reason='timing'):
        r = self.post(self.base + '/exits', {'stage': 'relationship', **({'reason': reason} if reason else {})}, uid)
        self.assertEqual(r.status_code, 200, r.json)
        return self.base + '/exits/' + r.json['data']['id'], r.json['data']

    def actions(self, kind):
        return [r for r in db.fetch_all(self.conn, 'JourneyAction') if r['kind'] == kind]

    def test_starter_reason_is_private_and_the_partner_sees_a_kind_window(self):
        path, mine = self.start(reason='timing')
        self.assertTrue(mine['started_by_me'])
        self.assertEqual(mine['my_reason_label'], 'The timing is not right for me')
        self.assertTrue(mine['my_interview_complete'])                       # starting is the starter's acknowledgement
        self.assertEqual(mine['partner_hours'], 72)
        theirs = self.request(path, uid='partner').json['data']
        self.assertFalse(theirs['started_by_me'])
        self.assertTrue(theirs['input_open'])
        self.assertIsNone(theirs['my_reason'])
        visible = {k: v for k, v in theirs.items() if k != 'reasons'}                # the list of choices aside
        self.assertNotIn('timing', json.dumps(visible))
        self.assertEqual(len(theirs['reasons']), len(service.REASONS))
        self.assertEqual(self.request(path, uid='stranger').status_code, 404)
        self.assertEqual(len(self.actions('exit_started')), 1)                  # audit row

    def test_a_reason_must_come_from_the_list(self):
        r = self.post(self.base + '/exits', {'stage': 'relationship', 'reason': 'something else'})
        self.assertEqual(r.status_code, 400)

    def test_partner_cannot_block_the_exit_completes_after_72_hours(self):
        path, _ = self.start()
        for who in ('owner', 'partner'):
            self.assertEqual(db.fetch_one(self.conn, 'User', id=who)['journey_state'], 'exiting')
        self.assertEqual(self.request(path, uid='partner').json['data']['status'], 'interview')   # partner silent
        later = int(time.time()) + 72 * 3600 + 5
        with mock.patch.object(service, '_now', return_value=later):
            done = self.request(path).json['data']
        self.assertEqual(done['status'], 'cooloff')
        self.assertTrue(done['cooloff_ends'])
        for who in ('owner', 'partner'):
            self.assertEqual(db.fetch_one(self.conn, 'User', id=who)['journey_state'], 'cooloff')
        timed_out = [r for r in db.fetch_all(self.conn, 'JourneyAction') if json.loads(r['payload_json'] or '{}').get('timed_out')]
        self.assertEqual({(r['user_id'], r['kind']) for r in timed_out},
                         {('partner', 'interview'), ('partner', 'feedback'), ('owner', 'feedback')})
        self.assertEqual([json.loads(r['payload_json'])['by'] for r in self.actions('exit_completed')], ['deadline'])

    def test_partner_can_respond_inside_the_window(self):
        path, _ = self.start()
        self.assertEqual(self.post(path + '/interview', {'acknowledged': True}, 'partner').status_code, 200)
        r = self.post(path + '/feedback', {'declined': False, 'text': 'Thank you for the time', 'reason': 'different_things'}, 'partner')
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(r.json['data']['my_reason'], 'different_things')
        self.assertNotIn('Thank you for the time', self.request(path).get_data(as_text=True))   # raw words never shown to the other
        owner_view = {k: v for k, v in self.request(path).json['data'].items() if k != 'reasons'}
        self.assertNotIn('different_things', json.dumps(owner_view))
        self.assertEqual(self.post(path + '/feedback', {'declined': True}).status_code, 200)
        self.assertEqual(self.request(path).json['data']['status'], 'cooloff')

    def test_cooloff_is_14_days_then_each_returns_to_matching_on_their_own(self):
        path, _ = self.start()
        with mock.patch.object(service, '_now', return_value=int(time.time()) + 73 * 3600):
            ends = self.request(path).json['data']['cooloff_ends']
        self.assertEqual(self.post(path + '/reentry').status_code, 409)       # cool-off still running
        self.set_clock(week=3, day='Mon', hour=12)                               # 14 days later in the shared clock
        self.assertEqual(self.post(path + '/reentry').status_code, 200)
        self.assertEqual(db.fetch_one(self.conn, 'User', id='owner')['journey_state'], 'dating')
        self.assertEqual(db.fetch_one(self.conn, 'User', id='partner')['journey_state'], 'cooloff')
        self.assertTrue(ends)

    def test_worker_sweep_completes_exits_nobody_opens(self):
        self.start()
        self.assertEqual(service.sweep_exit_deadlines(self.conn, 'worker', '2026-01-10'), 0)
        later = int(time.time()) + 72 * 3600 + 1
        self.assertEqual(service.sweep_exit_deadlines(self.conn, 'worker', '2026-01-10', now=later), 1)
        self.assertEqual(db.fetch_all(self.conn, 'Exit')[0]['status'], 'cooloff')
        self.assertEqual(service.sweep_exit_deadlines(self.conn, 'worker', '2026-01-10', now=later), 0)   # idempotent

    def test_either_partner_can_start(self):
        path, data = self.start(uid='partner', reason='private')
        self.assertTrue(data['started_by_me'])
        self.assertFalse(self.request(path).json['data']['started_by_me'])
