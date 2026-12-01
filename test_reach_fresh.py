"""signup-pay (owner, 1 Dec): REACH never shows counts or zero reasons from old data.

- A member's own Stats / preferences / verification change is a different cache key (the
  fingerprint covers the whole member row), so their next REACH is computed from the new data.
- Another member's change clears the pool cache: through db.insert_row, AND through the raw SQL
  helper (auth_sessions.sql), which before this fix did not (e.g. planning_service writing
  stats_json, self_signup writing bgv_status), leaving up to 15 s of stale REACH.
- The REACH API reflects a filter change at once (no second request needed).
"""
import json
import os
from unittest import mock

import app as app_module
import auth_sessions
import db
import reach_cache
import test_speed_server

_Base = type('_Base', (test_speed_server.ExclusionAndCacheTests,),
             {k: None for k in dir(test_speed_server.ExclusionAndCacheTests) if k.startswith('test_')})
CACHE_ON = {'DHASHU_REACH_CACHE_SECONDS': '15'}


class ReachFreshTests(_Base):
    def test_raw_sql_write_to_a_member_clears_the_pool_cache(self):
        with mock.patch.dict(os.environ, CACHE_ON), mock.patch.object(app_module, 'load_pool', wraps=app_module.load_pool) as pool:
            self.candidates(); self.candidates()
            self.assertEqual(pool.call_count, 1)
            auth_sessions.sql(self.conn, 'UPDATE "User" SET stats_json=? WHERE id=?', (json.dumps({'height_cm': 170}), 'u_a'))   # a Stats save
            self.conn.commit()
            self.candidates()
            self.assertEqual(pool.call_count, 2)
            auth_sessions.sql(self.conn, 'UPDATE "User" SET bgv_status=? WHERE id=?', ('verified', 'u_b'))                      # verification
            self.conn.commit()
            self.candidates()
            self.assertEqual(pool.call_count, 3)
            auth_sessions.sql(self.conn, 'SELECT 1 FROM "User" WHERE id=?', ('u_a',))                                          # a read clears nothing
            self.candidates()
            self.assertEqual(pool.call_count, 3)

    def test_own_stats_preferences_and_verification_changes_change_the_key(self):
        with app_module.app.test_request_context():
            user = app_module.load_user('owner')
        key = reach_cache.fingerprint(user)
        for changed in ({**user, 'stats': {**(user.get('stats') or {}), 'nationality': 'Indian'}},
                        {**user, 'preferences': {**user['preferences'], 'ignored': ['nationality']}},
                        {**user, 'bgv_status': 'verified' if user.get('bgv_status') != 'verified' else 'pending'}):
            self.assertNotEqual(key, reach_cache.fingerprint(changed))

    def test_reach_api_reflects_a_filter_change_at_once(self):
        with mock.patch.dict(os.environ, CACHE_ON):
            h = self.headers['owner']
            first = self.client.get('/api/v1/reach', headers=h)
            self.assertEqual(first.status_code, 200, first.get_data(as_text=True)[:300])
            before = first.get_json()['data']
            name = next(f['name'] for f in before['filters'] if not f['ignored'])
            switched = self.client.post('/api/v1/reach/ignore', json={'filter': name, 'ignore': True}, headers=h)
            self.assertEqual(switched.status_code, 200, switched.get_data(as_text=True))
            after = self.client.get('/api/v1/reach', headers=h).get_json()['data']
            state = {f['name']: f['ignored'] for f in after['filters']}
            self.assertTrue(state[name])                         # the change shows on the very next REACH


if __name__ == '__main__':
    import unittest
    unittest.main()
