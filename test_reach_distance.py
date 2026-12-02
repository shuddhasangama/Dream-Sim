"""quick-fixes item 16 (owner, 2 Dec phone test): REACH "widen your distance" proven end to end on the real
Flask app (no provider involved): widen, slider set-range, Any, put back, survives a reload and a new sign-in,
10 km steps, clamped to 0-1,600, bad values refused with a clear message, the server-suggested "Widen to N km",
a read-only preview of the counts for the live line, and nationality / religion never suggested."""
import json

import db
from test_reach_ignore import IgnoreRouteTests
from test_segment_efg_routes import app_module

_Base = type('_Base', (IgnoreRouteTests,), {k: None for k in dir(IgnoreRouteTests) if k.startswith('test_')})


class DistanceFlowTests(_Base):
    def setUp(self):
        super().setUp()
        self.seed()
        self.uid = self.register()

    def stored(self, uid=None):
        prefs = json.loads(dict(db.fetch_one(self.conn, 'User', id=uid or self.uid))['preferences_json'])
        return prefs['adjustable'].get('distance_km'), set(prefs.get('ignored') or [])

    def slider(self, state):
        return next(s for s in state['sliders'] if s['key'] == 'distance_km')

    def post(self, path, body):
        return self.client.post(path, json=body)

    def test_set_range_saves_clamps_to_0_1600_and_snaps_to_10_km(self):
        r = self.post('/reach/set-range', {'lever': 'distance_km', 'min': 13, 'max': 47})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.stored()[0], [10, 50])
        self.assertEqual(self.slider(r.get_json())['current'], [10, 50])
        self.post('/reach/set-range', {'lever': 'distance_km', 'min': -50, 'max': 99999})
        self.assertEqual(self.stored()[0], [0, 1600])
        self.post('/reach/set-range', {'lever': 'distance_km', 'min': 90, 'max': 30})      # swapped, never min > max
        self.assertEqual(self.stored()[0], [30, 90])
        self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 25})       # a quick stop stays exact
        self.assertEqual(self.stored()[0], [0, 25])
        self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 35})       # half up, like the app
        self.assertEqual(self.stored()[0], [0, 40])

    def test_bad_values_are_refused_with_a_clear_message_and_nothing_changes(self):
        self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 40})
        for bad in ({'min': 'far', 'max': 40}, {'min': 0, 'max': 'NaN'}, {'min': 0, 'max': 'inf'}, {'min': None, 'max': 40}):
            r = self.post('/reach/set-range', {'lever': 'distance_km', **bad})
            self.assertEqual(r.status_code, 400, bad)
            self.assertEqual(r.get_json()['error'], 'Use numbers for your range.')
        self.assertEqual(self.stored()[0], [0, 40])
        self.assertEqual(self.post('/reach/set-range', {'lever': 'nationality', 'min': 0, 'max': 1}).status_code, 400)

    def test_widen_any_and_put_back_change_the_counts_and_survive_a_reload_and_a_new_sign_in(self):
        narrow = self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 0}).get_json()
        wide = self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 1600}).get_json()
        self.assertGreaterEqual(wide['counts']['fits_user_filters'], narrow['counts']['fits_user_filters'])
        narrow = self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 0}).get_json()
        delta = self.slider(narrow)['delta_if_ignored']
        anyway = self.post('/reach/ignore', {'filter': 'distance_km', 'ignore': True}).get_json()
        self.assertEqual(anyway['counts']['mutual_open'], narrow['counts']['mutual_open'] + delta)   # "+N on Any" is exact
        self.assertIn('distance_km', self.stored()[1])
        back = self.post('/reach/ignore', {'filter': 'distance_km', 'ignore': False}).get_json()
        self.assertEqual(self.stored(), ([0, 0], set()))                                              # the old range returns
        self.assertEqual(back['counts'], narrow['counts'])
        self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 100})
        with app_module.app.test_request_context():
            self.assertEqual(self.slider(app_module._reach_state(self.uid))['current'], [0, 100])          # a reload reads it back
        other_device = app_module.app.test_client()                                                    # a new sign-in elsewhere
        with other_device.session_transaction() as sess:
            sess['user_id'] = self.uid
        self.assertEqual(self.slider(other_device.post('/reach/ignore', json={'filter': 'distance_km', 'ignore': False}).get_json())['current'], [0, 100])

    def test_preview_counts_a_range_without_saving_it(self):
        self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 0})
        preview = self.post('/reach/preview-range', {'lever': 'distance_km', 'min': 0, 'max': 1600})
        self.assertEqual(preview.status_code, 200)
        body = preview.get_json()
        self.assertEqual((body['min'], body['max']), (0, 1600))
        self.assertEqual(set(body), {'lever', 'min', 'max', 'counts'})                               # counts only, no other members
        self.assertEqual(self.stored()[0], [0, 0])                                                    # nothing saved
        saved = self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 1600}).get_json()
        self.assertEqual(body['counts'], saved['counts'])                                             # the preview is the real count
        self.assertEqual(self.post('/reach/preview-range', {'lever': 'distance_km', 'min': 'x', 'max': 1}).status_code, 400)

    def test_another_member_can_never_change_my_filters(self):
        other = next(dict(r)['id'] for r in self.conn.execute('SELECT id FROM "User" WHERE id <> ?', (self.uid,)).fetchall())
        before = self.stored(other)
        self.post('/reach/set-range', {'lever': 'distance_km', 'min': 0, 'max': 10, 'user_id': other})
        self.post('/reach/ignore', {'filter': 'distance_km', 'ignore': True, 'user_id': other})
        self.assertEqual(self.stored(other), before)                                                  # only the signed-in member's own row
        self.assertEqual(self.stored()[0], [0, 10])


class ZeroReasonSuggestionTests(_Base):
    def zero(self, user, pool, counts, filters):
        from unittest import mock
        with app_module.app.test_request_context(), mock.patch.object(app_module, '_reach_everyone', return_value=[]):
            return app_module.zero_reason(user, pool, counts, False, filters)

    def user(self, hi=40, ignored=()):
        return {'user_id': 'me', 'city': 'Bengaluru', 'gender': 'female', 'visions': [{'k': 1}],
                'preferences': {'adjustable': {'distance_km': [0, hi]}, 'fixed': {'dealbreakers': []}, 'ignored': list(ignored)}}

    def test_distance_fix_carries_the_next_quick_stop(self):
        far = [{'user_id': 'o1', 'city': 'Mumbai'}]
        r = self.zero(self.user(40), far, {'mutual_open': 0}, [])
        self.assertEqual(r['fixes'][0]['filter'], 'distance_km')
        self.assertEqual(r['widen_to'], 50)
        self.assertEqual(self.zero(self.user(100), far, {'mutual_open': 0}, [])['widen_to'], 200)
        self.assertNotIn('widen_to', self.zero(self.user(1600), far, {'mutual_open': 0}, []))
        self.assertIsNone(self.zero(self.user(40), far, {'mutual_open': 3}, []))

    def test_nationality_and_religion_are_never_suggested(self):
        pool = [{'user_id': 'o1', 'city': 'Bengaluru'}]
        for name in ('religion', 'nationality'):
            filters = [{'name': name, 'label': name.title(), 'sensitive': True, 'ignored': False, 'delta_if_ignored': 9}]
            r = self.zero(self.user(), pool, {'mutual_open': 0}, filters)
            suggested = [f.get('filter') for f in (r or {}).get('fixes') or []]
            self.assertNotIn(name, suggested, r)
            self.assertNotIn(name, (r or {}).get('message', '').lower(), r)
