"""Run in the same disposable localhost schema as the existing pair tests."""
import json
import os
import unittest
from unittest.mock import patch

import db
import places_search as places
import planning_service
import suggest_restaurants as service
import test_booking_postgres


@unittest.skipUnless(os.getenv('AUTH_TEST_POSTGRES_DSN_FILE'), 'No isolated PostgreSQL configured')
class SuggestionPostgresTests(unittest.TestCase):
    def setUp(self):
        self.f = test_booking_postgres.BookingPostgresTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        for uid in ('owner', 'partner'):
            stats = json.loads(db.fetch_one(self.f.conn, 'User', id=uid)['stats_json'])
            stats['neighbourhoods'] = ['indiranagar']
            self.f.conn.execute('UPDATE "User" SET stats_json=%s WHERE id=%s', (json.dumps(stats), uid))
        self.f.conn.commit()
        config = patch.dict(os.environ, {'DHASHU_RESTAURANT_MODE': 'manual,suggest',
                                         'DHASHU_PLACES_TIER': 'pro', 'DHASHU_PLACES_DAILY_LIMIT': '1'})
        config.start()
        self.addCleanup(config.stop)

    def test_last_available_request_is_claimed_once(self):
        def consume(conn, _):
            try:
                service.charge(conn)
                return 'ok'
            except places.Unavailable:
                return 'limited'
        self.assertCountEqual(self.f.parallel(consume), ['ok', 'limited'])
        self.assertEqual(db.fetch_one(self.f.conn, 'PlacesDailyUsage', id=service.manual.now().date().isoformat())['attempts'], 1)

    def test_concurrent_last_monthly_attempt_rolls_back_other_counters(self):
        import places_usage
        with patch.dict(os.environ, {'DHASHU_PLACES_DAILY_LIMIT':'750'}), patch.dict(places_usage.MONTHLY, search=1):
            self.test_last_available_request_is_claimed_once()
            report = places_usage.report(self.f.conn, service.manual.now())
            self.assertEqual(report['daily']['used'], 1)
            self.assertEqual(report['search']['remaining'], 0)
            self.assertEqual(report['week']['search'], 1)

    def test_two_simultaneous_votes_agree(self):
        pid = test_booking_postgres.confirm_pair(self.f.conn,'owner','2099-01-03T19:30')['id']
        with patch.object(places, 'search_text', return_value=[
                {'id': 'example', 'businessStatus': 'OPERATIONAL', 'displayName': {'text': 'Cafe'},
                 'location': {'latitude':12.9784, 'longitude':77.6408}}]):
            service.search(self.f.conn, 'owner', pid, {'revision': 0})

        def vote(conn, who):
            return service.decide(conn, who, pid, {'revision': 1, 'place_id': 'example'}, 'choose')['state']

        self.assertCountEqual(self.f.parallel(vote), ['waiting', 'chosen'])
        self.assertEqual(service.load(self.f.conn, pid)['selected'], 'example')
