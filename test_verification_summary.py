"""signup-pay (owner, 1 Dec): GET /api/v1/verification/summary. The Verification screen in one
request: every part present, the same shapes as the per-part routes, only the caller's own data,
no provider call on screen open, a failing part never fails the whole answer, and fast
(p95 under 150 ms on local PostgreSQL)."""
import os
import statistics
import time
import unittest
from unittest import mock

import app as app_module
import auth_sessions
import db
import test_week_api
import verification_summary

_Week = type('_Week', (test_week_api.WeekApiTests,), {k: None for k in dir(test_week_api.WeekApiTests) if k.startswith('test_')})


def no_provider(*args, **kwargs):
    raise AssertionError('a provider was called on screen open')


class SummaryTests(_Week):
    def get(self, path, uid='owner'):
        return self.client.get(path, headers=self.headers[uid])

    def test_every_part_matches_its_own_route(self):
        with mock.patch('urllib.request.urlopen', side_effect=no_provider), mock.patch('urllib.request.build_opener', side_effect=no_provider):
            summary = self.get('/api/v1/verification/summary')
            self.assertEqual(summary.status_code, 200, summary.get_data(as_text=True)[:300])
            data = summary.get_json()['data']
            self.assertEqual(set(data), set(verification_summary.PARTS) | {'signup'})
            import self_signup
            self.assertEqual(data['signup'], self_signup.progress(self.conn, 'owner'))
            for key, path in verification_summary.PARTS.items():
                own = self.get(path)
                if own.status_code == 200 and not (isinstance(data[key], dict) and 'error' in data[key]):
                    self.assertEqual(data[key], own.get_json()['data'], key)

    def test_only_the_callers_own_data(self):
        mine = self.get('/api/v1/verification/summary', 'owner').get_json()['data']
        theirs = self.get('/api/v1/verification/summary', 'partner').get_json()['data']
        self.assertEqual(self.get('/api/v1/verification/payment', 'partner').get_json()['data'], theirs['payment'])
        self.assertEqual(self.get('/api/v1/verification/payment', 'owner').get_json()['data'], mine['payment'])
        self.assertEqual(self.client.get('/api/v1/verification/summary').status_code, 401)   # signed out

    def test_one_failing_part_never_fails_the_whole_answer(self):
        from api_contract import ApiError
        real = verification_summary._read
        def flaky(path):
            if path == verification_summary.PARTS['avatar']:
                raise ApiError('unavailable', 'Avatar status unavailable.', 503)
            return real(path)
        with mock.patch.object(verification_summary, '_read', side_effect=flaky):
            r = self.get('/api/v1/verification/summary')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['data']['avatar'], {'error': {'code': 'unavailable', 'message': 'Avatar status unavailable.'}})
        self.assertIn('payment', r.get_json()['data'])


@unittest.skipUnless(os.environ.get('AUTH_TEST_POSTGRES_DSN_FILE'), 'No isolated PostgreSQL configured')
class SummarySpeedPostgresTests(unittest.TestCase):
    """p95 under 150 ms for the summary on local PostgreSQL, with realistic rows around it."""
    def test_summary_p95_under_150_ms(self):
        from pathlib import Path
        dsn = Path(os.environ['AUTH_TEST_POSTGRES_DSN_FILE']).read_text().strip()
        with mock.patch.dict(os.environ, {'DATABASE_URL': dsn}):
            conn = db.get_connection(); db.init_db(conn)
            uid = 'summary_speed_member'
            if not db.fetch_one(conn, 'User', id=uid):
                db.insert_row(conn, 'User', {'id': uid, 'journey_state': 'onboarding', 'bgv_status': 'declared'})
                db.insert_row(conn, 'Account', {'id': uid, 'user_id': uid, 'email': uid + '@test.example', 'auth_enabled': 1,
                                                'verification_required': 1, 'verified_email': 1, 'created_at': 'test'})
            for i in range(200):                                                  # other members' rows on the same tables
                other = f'summary_other_{i}'
                if not db.fetch_one(conn, 'User', id=other):
                    db.insert_row(conn, 'User', {'id': other, 'journey_state': 'onboarding', 'bgv_status': 'declared'})
            conn.commit()
            token = auth_sessions.issue(conn, uid)['access_token']; conn.commit(); conn.close()
            client = app_module.app.test_client()
            headers = {'Authorization': 'Bearer ' + token}
            with mock.patch('urllib.request.urlopen', side_effect=no_provider), mock.patch('urllib.request.build_opener', side_effect=no_provider):
                for _ in range(5): client.get('/api/v1/verification/summary', headers=headers)
                times = []
                for _ in range(40):
                    t = time.perf_counter(); r = client.get('/api/v1/verification/summary', headers=headers); times.append((time.perf_counter() - t) * 1000)
                    self.assertEqual(r.status_code, 200)
            times.sort()
            p95 = times[int(len(times) * .95)]
            print(f'verification summary on PostgreSQL: p50 {statistics.median(times):.1f} ms, p95 {p95:.1f} ms')
            self.assertLess(p95, 150)


if __name__ == '__main__':
    unittest.main()
