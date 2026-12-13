"""Run in the same disposable localhost schema as the existing pair tests."""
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
        self.assertEqual(db.fetch_all(self.f.conn, 'PlacesDailyUsage')[0]['attempts'], 1)

    def test_two_simultaneous_votes_agree(self):
        pid = planning_service.confirm(self.f.conn, 'owner', 'pair', 'Sat', 'dinner',
                                       lambda *args: '2099-01-03T19:30')['id']
        with patch.object(places, 'search_text', return_value=[
                {'id': 'example', 'businessStatus': 'OPERATIONAL', 'displayName': {'text': 'Cafe'}}]):
            service.search(self.f.conn, 'owner', pid, {'revision': 0})

        def vote(conn, who):
            return service.decide(conn, who, pid, {'revision': 1, 'place_id': 'example'}, 'choose')['state']

        self.assertCountEqual(self.f.parallel(vote), ['waiting', 'chosen'])
        self.assertEqual(service.load(self.f.conn, pid)['selected'], 'example')
