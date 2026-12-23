"""Offline fixtures in Google's v1 wire format. No live credentials or customer data."""
import concurrent.futures
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
import time
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import db
import manual_restaurants as manual
import places_search as places
import places_usage
import suggest_restaurants as suggestions
import test_booking_coordination as fixtures

SAMPLE = {
    'id': 'ChIJ_sample_1', 'businessStatus': 'OPERATIONAL',
    'displayName': {'text': 'Sample Kitchen'}, 'formattedAddress': 'Sample Lane',
    'location': {'latitude':12.9784, 'longitude':77.6408},
    'rating': 4.2, 'userRatingCount': 50,
    'regularOpeningHours': {'periods': [{'open': {'day': 6, 'hour': 18},
                                         'close': {'day': 0, 'hour': 2}}]},
    'priceRange': {'startPrice': {'currencyCode': 'INR', 'units': '400'},
                   'endPrice': {'currencyCode': 'INR', 'units': '700'}}
}
SECOND = {**SAMPLE, 'id': 'ChIJ_sample_2', 'rating': 4.8}
SATURDAY = datetime(2026, 1, 10, 19, 30, tzinfo=manual.TZ)


def response(items=(), status=200):
    r = Mock(status=status)
    r.read.return_value = json.dumps({'places': list(items)} if items else {}).encode()
    return r


class FilteringTests(unittest.TestCase):
    def test_hours_include_start_exclude_close_and_roll_over_week(self):
        hours = SAMPLE['regularOpeningHours']
        for stamp, expected in [('2026-01-10T17:59', False), ('2026-01-10T18:00', True),
                                ('2026-01-11T01:59', True), ('2026-01-11T02:00', False),
                                ('2026-01-10T13:00+00:00', True), ('2026-01-12T01:00', False)]:
            self.assertEqual(places.open_at(hours, places.local_time(stamp, 'Asia/Kolkata')), expected)
        self.assertTrue(places.open_at({'periods': [{'open': {'day': 0, 'hour': 0}}]}, SATURDAY))
        for missing in (None, {}, {'periods': []}, {'periods': [{'open': {'day': 6}}]}):
            self.assertFalse(places.open_at(missing, SATURDAY))

    def test_enterprise_filters_ranks_and_marks_missing_prices(self):
        for values in ({'rating': 3.9}, {'userRatingCount': 49}, {'regularOpeningHours': {}},
                       {'businessStatus': 'CLOSED_TEMPORARILY'}, {'priceRange': {
                           'startPrice': {'currencyCode': 'INR', 'units': '800'}}}):
            self.assertEqual(places.shortlist([{**SAMPLE, **values}], 'enterprise', SATURDAY, [0]), [])
        cheap = {**SAMPLE, 'id': 'approx', 'priceRange': None, 'rating': 5}
        cards = places.shortlist([cheap, SAMPLE, SECOND, SECOND], 'enterprise', SATURDAY, [0])
        self.assertEqual([c['place_id'] for c in cards], [SECOND['id'], SAMPLE['id'], 'approx'])
        self.assertTrue(cards[-1]['approximate'])
        self.assertEqual(len(places.shortlist([{**SAMPLE, 'id': str(i)} for i in range(8)],
                                              'enterprise', SATURDAY, [0])), 3)

    def test_pro_mask_is_an_exact_allowlist_and_does_not_claim_extra_checks(self):
        self.assertEqual(set(places.PRO_MASK.split(',')), {'places.id', 'places.businessStatus',
            'places.displayName', 'places.formattedAddress', 'places.attributions', 'places.location'})
        self.assertNotIn('rating', places.shortlist([SAMPLE], 'pro', SATURDAY, [0])[0])
        self.assertFalse(places.shortlist([{**SAMPLE, 'businessStatus': 'CLOSED_PERMANENTLY'}],
                                          'pro', SATURDAY, [0]))

    def test_telemetry_scrubs_google_headers(self):
        import observability
        event = {'request': {'headers': {'X-Goog-Api-Key': 'private-example'}},
                 'extra': {'GOOGLE_PLACES_API_KEY': 'private-example'}}
        self.assertNotIn('private-example', json.dumps(observability.scrub(event)))

    @patch.dict(os.environ, {'DHASHU_PLACES_TIER': 'enterprise'})
    def test_lowest_fallback_is_symmetric_and_keeps_diet_area_and_budget_on_retry(self):
        a = dict(budget=places.BANDS[2], cuisine=['Thai'], diet='Jain', neighbourhoods=['mg-road'])
        b = dict(budget=[places.BANDS[3], places.BANDS[1]], cuisine=['Italian'], diet='Everything',
                 neighbourhoods=['mg-road', 'jayanagar'])
        for prefs in ((a,b), (b,a)):
            queries, budgets = places.queries(dict(city_code='BLR', city='Bangalore', preferences=prefs))
            self.assertEqual(budgets, [1])
            self.assertEqual(len(queries), 2)
            self.assertIn('multi-cuisine', queries[0])
            self.assertNotIn('multi-cuisine', queries[1])
            for query in queries:
                self.assertIn('jain', query)
                self.assertIn('MG Road', query)
                self.assertNotIn('Jayanagar', query)
                self.assertNotIn('INR', query)
        self.assertEqual(places.suggestion_bands(a, dict(b, budget=['Any'])), [places.BANDS[2]])
        self.assertEqual(places.suggestion_bands(a, dict(b, budget=['unknown'])), [])
        self.assertEqual(places.suggestion_bands(a, dict(b, budget=places.BANDS[:3])), [places.BANDS[2]])
        legacy = dict(a, cuisine=['Multi-cuisine'])
        self.assertIn('multi-cuisine', places.queries(dict(city_code='BLR', city='Bangalore',
                                                          preferences=[legacy, legacy]))[0][0])

    @patch.dict(os.environ, {'DHASHU_PLACES_TIER': 'pro'})
    def test_shared_preferences_only_and_fallback_order(self):
        a = {'cuisine': ['Italian', 'Thai'], 'diet': 'Jain', 'budget': places.BANDS[:2],
             'neighbourhoods': ['indiranagar', 'jayanagar']}
        b = {'cuisine': ['Thai'], 'diet': 'Vegetarian', 'budget': places.BANDS[:1],
             'neighbourhoods': ['indiranagar']}
        queries, budgets = places.queries({'city_code': 'BLR', 'city': 'Bangalore', 'preferences': [a, b]})
        self.assertEqual(budgets, [0])
        self.assertEqual(len(queries), 2)
        self.assertIn('thai', queries[0])
        self.assertNotIn('thai', queries[1])
        self.assertIn('Indiranagar', queries[1])
        for q in queries:
            self.assertIn('jain vegetarian', q)
            self.assertIn('under 800', q)
            self.assertNotIn('italian', q)
            self.assertNotIn('Jayanagar', q)

    def test_rectangle_covers_multiple_circles_but_gap_is_not_eligible(self):
        areas = [{'lat': 12.91, 'lon': 77.61}, {'lat': 13.02, 'lon': 77.72}]
        box = places.search_rectangle(areas)
        for a in areas:
            for key, coord in [('latitude', 'lat'), ('longitude', 'lon')]:
                self.assertLess(box['low'][key], a[coord] - 0.026)
                self.assertGreater(box['high'][key], a[coord] + 0.026)
        gap = {'location': {'latitude': 12.965, 'longitude': 77.665}}
        self.assertFalse(places.near_area(gap, areas))


class SuggestionTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.BookingTests()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.f.prepare()
        self.conn = self.f.conn
        for headers in self.f.headers.values():
            headers['X-DhaShu-Booking-Version'] = '2'
        for p in (patch.dict(os.environ, {'DHASHU_RESTAURANT_MODE': 'manual,suggest',
                                         'GOOGLE_PLACES_API_KEY': 'offline-only', 'DHASHU_PLACES_DETAILS': 'off',
                                         'DHASHU_PLACES_TIER': 'enterprise', 'DHASHU_PLACES_DAILY_LIMIT': '180'}),
                  patch.object(manual, 'now', return_value=datetime(2026, 1, 5, tzinfo=manual.TZ))):
            p.start()
            self.addCleanup(p.stop)
        http = patch.object(places.http.client, 'HTTPSConnection')
        self.http = http.start()
        self.addCleanup(http.stop)
        self.client = self.http.return_value
        self.client.getresponse.return_value = response([SAMPLE, SECOND])
        result = self.f.confirm()
        self.assertEqual(result.status_code, 200, result.json)
        self.plan = result.json['data']
        self.pid = self.plan['id']
        self.path = '/date-plans/' + self.pid + '/restaurant'
        self.assertEqual(self.plan['restaurant']['mode'], 'suggest')
        self.http.assert_not_called()

    def get(self, who='owner'):
        return self.f.request(self.path, uid=who)

    def post(self, action='search', who='owner', revision=0, **values):
        return self.f.request(self.path + '/suggestions/' + action, uid=who, method='POST',
                              body={'revision': revision, **values})

    def test_day_and_month_caps_are_atomic_across_midnight(self):
        os.environ['DHASHU_PLACES_DAILY_LIMIT'] = '999'
        self.assertEqual(suggestions.daily_limit(), 750)
        for key, used in [('2026-01:search',5999), ('2026-01:details',29999), ('2026-01-05',748)]:
            db.insert_row(self.conn, 'PlacesDailyUsage', dict(id=key, attempts=used))
        self.conn.commit()
        suggestions.charge(self.conn)
        with self.assertRaisesRegex(places.Unavailable, 'monthly_limit'):
            suggestions.charge(self.conn)
        self.assertEqual(places_usage.report(self.conn, manual.now())['daily']['remaining'], 1)
        suggestions.charge(self.conn, 'details')
        with self.assertRaisesRegex(places.Unavailable, 'daily_limit'):
            suggestions.charge(self.conn, 'details')
        manual.now.return_value = datetime(2026,1,6,tzinfo=manual.TZ)
        with self.assertRaisesRegex(places.Unavailable, 'monthly_limit'):
            suggestions.charge(self.conn, 'details')
        self.assertEqual(places_usage.report(self.conn,manual.now())['daily']['used'], 0)
        manual.now.return_value = datetime(2026,2,1,tzinfo=manual.TZ)
        suggestions.charge(self.conn, 'details')
        report = places_usage.report(self.conn, manual.now())
        self.assertEqual(report['details']['remaining'], 29999)
        self.assertEqual(report['search']['remaining'], 6000)
        self.assertEqual(report['months']['2026-01']['unknown'], 748)
        self.assertEqual(report['months']['2026-01']['total'], 750)

    def test_archives_keep_older_daily_totals_and_roll_week_across_year(self):
        def record(year, month, day, hour, kind):
            places_usage.charge(self.conn,datetime(year,month,day,hour,tzinfo=manual.TZ),kind)
        record(2025, 9, 1, 11, 'search')
        record(2025, 12, 28, 23, 'details')
        record(2025, 12, 31, 23, 'search')
        record(2026, 1, 1, 0, 'details')
        record(2026, 1, 1, 0, 'search')
        manual.now.return_value = datetime(2026,1,1,0,1,tzinfo=manual.TZ)
        data = manual.report(self.conn)['places_usage']
        self.assertEqual(data['hours']['2026-01-01T00'], {'details':1, 'search':1})
        self.assertEqual(data['week']['total'], 3)
        self.assertEqual(data['months']['2025-12']['total'], 2)
        self.assertEqual(data['days']['2025-09-01']['search'], 1)
        self.assertNotIn('2025-09-01T11',data['hours'])
        self.assertIsNone(db.fetch_one(self.conn,'PlacesDailyUsage',id='hour:2025-09-01T11:search'))
        self.http.assert_not_called()

    def test_last_slot_concurrent_search_and_details(self):
        os.environ['DHASHU_PLACES_DAILY_LIMIT'] = '1'
        def reserve(kind):
            conn = db.get_connection(self.f.db_path)
            try:
                suggestions.charge(conn,kind)
                return True
            except places.Unavailable:
                return False
            finally:
                conn.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(reserve, ['details','search'])),[True,False])
        report = manual.report(self.conn)['places_usage']
        self.assertEqual(report['daily']['used'], 1)
        self.assertEqual(report['details']['used'] + report['search']['used'], 1)
        self.assertEqual(report['week']['unknown'], 0)

    def test_only_three_nearby_distinct_choices_with_matching_map_ids(self):
        os.environ['DHASHU_RESTAURANT_MODE'] = 'suggest'
        os.environ['DHASHU_PLACES_DETAILS'] = 'pro'
        distant = {**SAMPLE, 'id':'far', 'rating':5, 'location':{'latitude':13.10,'longitude':77.60}}
        nearby = [{**SAMPLE,'id':str(i),'rating':4+i/10} for i in range(5)]
        self.client.getresponse.return_value = response([distant,*nearby,nearby[4]])
        result = self.post().json['data']
        self.assertEqual([o['place_id'] for o in result['options']], ['4','3','2'])
        for option in self.get('partner').json['data']['options']:
            self.assertTrue(option['can_load'])
            self.assertIn('query_place_id='+option['place_id'], option['maps_url'])

    def test_pair_agreement_mismatch_booking_and_only_ids_persist(self):
        resp = self.post()
        self.assertEqual(resp.status_code, 200, resp.json)
        self.assertIn('no-store', resp.headers.get('Cache-Control', ''))
        first = resp.json['data']
        self.assertEqual(first['state'], 'options')
        self.assertEqual(first['options'][0]['name'], SAMPLE['displayName']['text'])
        self.assertEqual(self.http.call_args.kwargs['timeout'], 5)
        self.assertEqual(self.client.request.call_args.args[3]['X-Goog-FieldMask'], places.ENTERPRISE_MASK)
        self.assertEqual(self.get('partner').json['data']['options'][0]['place_id'], SECOND['id'])
        self.assertEqual(self.post('booked', revision=1).status_code, 409)
        self.assertEqual(self.post('choose', revision=1, place_id='invented').status_code, 400)
        self.assertEqual(self.post('choose', revision=1, place_id=SAMPLE['id']).json['data']['state'], 'waiting')
        self.assertIsNone(self.get('partner').json['data']['my_choice'])
        other = self.post('choose', 'partner', 1, place_id=SECOND['id']).json['data']
        self.assertEqual(other['state'], 'different')
        self.assertEqual(self.get().json['data']['my_choice'], SAMPLE['id'])
        self.assertEqual(self.get().json['data']['partner_choice'], SECOND['id'])
        self.assertEqual(self.post('choose', revision=1, place_id=SAMPLE['id']).status_code, 409)
        self.post('choose', 'partner', 2, place_id=SECOND['id'])
        chosen = self.post('choose', 'owner', 2, place_id=SECOND['id']).json['data']
        self.assertEqual(chosen['state'], 'chosen')
        self.assertIn('query_place_id=' + SECOND['id'], chosen['selected']['maps_url'])
        self.assertEqual(self.post('booked', 'partner', 3, note='a'*161).status_code, 400)
        self.assertEqual(self.post('booked', 'partner', 3, note='Table for two').json['data']['state'], 'booked')
        self.assertEqual(self.get().json['data']['note'], 'Table for two')
        self.assertEqual(self.post('booked', 'owner', 3, note='Overwrite').status_code, 409)
        raw = db.fetch_one(self.conn, 'RestaurantSuggestion', id=self.pid)['payload_json']
        for value in ('Sample Kitchen', 'Sample Lane', 'rating', 'offline-only', 'owner', 'partner'):
            self.assertNotIn(value, raw)
        self.assertFalse(db.fetch_all(self.conn, 'ManualRestaurantAllocation'))
        self.assertFalse(db.fetch_all(self.conn, 'RestaurantBooking'))
        self.assertEqual(self.http.call_count, 1)

    def test_empty_after_widening_has_no_generic_maps_and_keeps_shared_cooldown(self):
        self.client.getresponse.return_value = response()
        first = self.post().json['data']
        self.assertEqual(first['state'], 'empty')
        self.assertEqual(first['relaxed_filters'], [])
        self.assertEqual(manual.report(self.conn)['places_usage']['week']['empty'], 1)
        self.assertFalse(first['maps_url'])
        self.assertEqual(self.http.call_count, 3)
        self.assertEqual(manual.report(self.conn)['places_usage']['daily']['used'], 3)
        self.assertEqual(self.post(who='partner', revision=1).status_code, 429)
        self.assertEqual(self.http.call_count, 3)
        with patch.object(time, 'time', return_value=time.time()+601):
            self.assertTrue(self.get().json['data']['can_search'])

    def test_strict_no_cuisine_result_beats_relaxed_cuisine_result(self):
        small = dict(SAMPLE, id='small', userRatingCount=20, rating=5)
        self.client.getresponse.side_effect = [response([small]), response([SAMPLE])]
        result = self.post().json['data']
        self.assertEqual([x['place_id'] for x in result['options']], [SAMPLE['id']])
        self.assertEqual(result['relaxed_filters'], ['cuisine'])
        self.assertEqual(self.http.call_count, 2)

    def test_review_fallback_reuses_both_searches(self):
        small = dict(SAMPLE, id='small', userRatingCount=20)
        other = dict(SECOND, id='other', userRatingCount=49)
        self.client.getresponse.side_effect = [response([small]), response([small,other])]
        result = self.post().json['data']
        self.assertEqual([x['place_id'] for x in result['options']], ['other', 'small'])
        self.assertEqual(result['relaxed_filters'], ['cuisine','reviews'])
        self.assertEqual(self.http.call_count, 2)

    def test_any_cuisine_does_not_repeat_search_or_claim_it_was_relaxed(self):
        snap = json.loads(db.fetch_one(self.conn, 'BookingSnapshot', dateplan_id=self.pid)['payload_json'])
        for pref in snap['preferences']:
            pref.update(cuisine=['Any'])
        self.conn.execute('UPDATE BookingSnapshot SET payload_json=? WHERE dateplan_id=?',
                          (json.dumps(snap), self.pid))
        self.conn.commit()
        self.client.getresponse.return_value = response([dict(SAMPLE, userRatingCount=25)])
        result = self.post().json['data']
        self.assertEqual(result['relaxed_filters'], ['reviews'])
        self.assertEqual(self.http.call_count, 1)

    def test_rating_fallback_prefers_nearby_over_higher_rated_distant_place(self):
        near = dict(SAMPLE, id='near', rating=3.8, userRatingCount=20)
        far = dict(SECOND, location={'latitude':13.014, 'longitude':77.6408})
        self.client.getresponse.side_effect = [response(), response(), response([far,near])]
        result = self.post().json['data']
        self.assertEqual([x['place_id'] for x in result['options']], ['near'])
        self.assertEqual(result['relaxed_filters'], ['cuisine','reviews','rating'])
        calls = [json.loads(c.args[2]) for c in self.client.request.call_args_list]
        self.assertEqual([c['minRating'] for c in calls], [4, 4, 3.5])
        self.assertEqual(calls[1]['textQuery'], calls[2]['textQuery'])
        self.assertIn('Indiranagar', calls[2]['textQuery'])
        self.assertGreater(calls[2]['locationRestriction']['rectangle']['high']['latitude'], 13.02)

    def test_wide_search_keeps_distance_hours_price_reviews_and_status_guards(self):
        valid = dict(SAMPLE, location={'latitude':13.014,'longitude':77.6408}, rating=3.8, userRatingCount=20)
        bad = [dict(valid, id=str(i), **change) for i,change in enumerate([
            {'rating':3.7}, {'userRatingCount':19}, {'regularOpeningHours':{}},
            {'businessStatus':'CLOSED_TEMPORARILY'}, {'location':{'latitude':13.025,'longitude':77.6408}},
            {'priceRange':{'startPrice':{'currencyCode':'INR','units':'5000'}}}, {'displayName':{}}
        ])]
        self.client.getresponse.side_effect = [response(),response(),response([*bad,valid])]
        result = self.post().json['data']
        self.assertEqual([x['place_id'] for x in result['options']], [valid['id']])
        self.assertEqual(result['relaxed_filters'], ['cuisine','reviews','rating','radius'])
        self.assertEqual(self.get('partner').json['data']['relaxed_filters'], result['relaxed_filters'])
        voted = self.post('choose', revision=1, place_id=valid['id']).json['data']
        self.assertEqual(voted['state'], 'waiting')
        self.assertEqual(voted['relaxed_filters'], result['relaxed_filters'])
        self.assertIn('query_place_id='+valid['id'], result['options'][0]['maps_url'])
        self.assertEqual(self.get('partner').json['data']['options'][0]['place_id'], valid['id'])
        self.assertEqual(self.http.call_count, 3)

    def test_last_attempt_still_returns_usable_nearby_candidate(self):
        os.environ['DHASHU_PLACES_DAILY_LIMIT'] = '1'
        self.client.getresponse.return_value = response([dict(SAMPLE,userRatingCount=20)])
        result = self.post().json['data']
        self.assertEqual(result['state'], 'options')
        self.assertEqual(result['relaxed_filters'], ['reviews'])
        self.assertEqual(self.http.call_count, 1)

    def test_wider_lookup_outage_is_not_an_empty_search(self):
        self.client.getresponse.side_effect = [response(),response(),response(status=403)]
        result = self.post().json['data']
        self.assertFalse(result['maps_url'])
        self.assertEqual(result['state'], 'unavailable')
        self.assertEqual(result['unavailable_reason'], 'provider_error')

    def test_empty_review_is_private_and_retains_diets_in_all_searches(self):
        snap = json.loads(db.fetch_one(self.conn, 'BookingSnapshot', dateplan_id=self.pid)['payload_json'])
        snap['preferences'][0].update(diet='No red meat', budget=['Any'], cuisine=['South Indian'])
        snap['preferences'][1].update(diet='Jain', budget=['Any'], cuisine=['South Indian'])
        self.conn.execute('UPDATE BookingSnapshot SET payload_json=? WHERE dateplan_id=?',
                          (json.dumps(snap), self.pid))
        self.conn.commit()
        self.client.getresponse.return_value = response()
        first = self.post().json['data']
        self.assertEqual(first['state'], 'empty')
        for call in self.client.request.call_args_list:
            text = json.loads(call.args[2])['textQuery']
            self.assertIn('jain no red meat', text)
            self.assertNotIn('INR', text)
        pair = db.fetch_one(self.conn, 'LockIn', id=self.plan['lockin_id'])
        for pref, key in zip(snap['preferences'], ['user_a','user_b']):
            own = self.get(pair[key]).json['data']['my_date_preferences']
            self.assertEqual(own, {k: pref[k] for k in ('diet', 'budget', 'cuisine')})
        self.assertEqual(self.http.call_count, 3)

    def test_retry_once_on_server_error_only_and_cap_counts_every_attempt(self):
        os.environ['DHASHU_PLACES_DAILY_LIMIT'] = '2'
        self.client.getresponse.side_effect = [response(status=503), response()]
        self.assertEqual(self.post().json['data']['state'], 'unavailable')
        self.assertEqual(self.http.call_count, 2)
        self.assertEqual(db.fetch_one(self.conn, 'PlacesDailyUsage', id='2026-01-05')['attempts'], 2)
        self.assertEqual(self.client.close.call_count, 2)

    def test_timeout_and_credentials_are_not_returned(self):
        self.client.getresponse.side_effect = TimeoutError('offline-only')
        result = self.post()
        self.assertEqual(result.json['data']['state'], 'unavailable')
        self.assertEqual(result.json['data']['unavailable_reason'], 'provider_error')
        self.assertEqual(manual.report(self.conn)['places_usage']['week']['provider_error'],1)
        self.assertNotIn('offline-only', result.get_data(as_text=True))
        self.assertEqual(self.http.call_count, 1)
        self.client.close.assert_called_once()

    def test_no_charge_without_explicit_tier_or_outside_pair(self):
        self.assertEqual(self.post(who='stranger').status_code, 404)
        self.assertEqual(self.get('stranger').status_code, 404)
        os.environ.pop('DHASHU_PLACES_TIER')
        self.assertFalse(self.get().json['data']['can_search'])
        self.assertEqual(self.post().json['data']['state'], 'unavailable')
        self.http.assert_not_called()

    def test_explicit_details_lookup_only_for_current_list_no_extra_search(self):
        self.post()
        self.assertEqual(self.post('details', 'partner', 1, place_id=SAMPLE['id']).status_code, 404)
        os.environ['DHASHU_PLACES_DETAILS'] = 'pro'
        self.assertEqual(self.post('details', 'stranger', 1, place_id=SAMPLE['id']).status_code, 404)
        self.assertEqual(self.post('details', 'partner', 1, place_id='other').status_code, 400)
        self.client.getresponse.return_value.read.return_value = json.dumps(SAMPLE).encode()
        result = self.post('details', 'partner', 1, place_id=SAMPLE['id']).json['data']
        self.assertEqual(result['options'][1]['name'], 'Sample Kitchen')
        self.assertNotIn('rating', result['options'][1])
        self.assertNotIn('name', self.get().json['data']['options'][1])
        self.assertEqual(self.post('details', 'partner', 1, place_id=SAMPLE['id']).status_code, 429)
        args = self.client.request.call_args.args
        self.assertEqual(args[:2], ('GET', '/v1/places/' + SAMPLE['id']))
        self.assertEqual(args[3]['X-Goog-FieldMask'], 'id,displayName,formattedAddress,businessStatus,attributions')
        self.assertEqual(self.http.call_count, 2)
        self.assertEqual(manual.report(self.conn)['places_attempts_today'], 2)

    def test_pair_note_removed_on_deletion_and_usage_preserved(self):
        import account_deletion
        self.post()
        for role in ('owner', 'partner'):
            self.post('choose', role, 1, place_id=SAMPLE['id'])
        self.assertEqual(self.post('booked', 'owner', 2, note='Birthday').status_code, 200)
        account_deletion.purge(self.conn, 'owner')
        self.assertIsNone(db.fetch_one(self.conn, 'RestaurantSuggestion', id=self.pid))
        self.assertEqual(db.fetch_one(self.conn, 'PlacesDailyUsage', id='2026-01-05')['attempts'], 1)

    def test_hsr_empty_plan_retry_shares_three_sunday_lunch_choices(self):
        os.environ.update(DHASHU_RESTAURANT_MODE='suggest', DHASHU_PLACES_DETAILS='pro')
        snap = json.loads(db.fetch_one(self.conn, 'BookingSnapshot', dateplan_id=self.pid)['payload_json'])
        for pref in snap['preferences']:
            pref.update(neighbourhoods=['hsr-layout'], budget=['Any'],
                        cuisine=['South Indian'], diet='No red meat')
        self.conn.execute('UPDATE BookingSnapshot SET payload_json=? WHERE dateplan_id=?',
                          (json.dumps(snap), self.pid))
        self.conn.execute('UPDATE DatePlan SET datetime=? WHERE id=?', ('2027-07-04T13:00', self.pid))
        suggestions.save(self.conn, self.pid, dict(revision=2, searched_at=int(time.time())-601,
                         state='empty', ids=[], votes={}))
        self.conn.commit()
        nearby = dict(SAMPLE, location={'latitude':12.9116, 'longitude':77.6389},
                      regularOpeningHours={'periods':[{'open':{'day':0,'hour':12},
                                                       'close':{'day':0,'hour':15}}]})
        corner = dict(nearby, id='corner', rating=5, location={'latitude':12.937,'longitude':77.664})
        closed = dict(nearby, id='closed', rating=5, regularOpeningHours=SAMPLE['regularOpeningHours'])
        valid = [dict(nearby, id=str(i), rating=4+i/10) for i in range(4)]
        self.client.getresponse.return_value = response([corner, closed, *valid])
        self.assertTrue(self.get().json['data']['can_search'])
        self.assertEqual(self.post(revision=2).json['data']['state'], 'options')
        self.assertEqual(self.get().json['data']['relaxed_filters'], [])
        body = json.loads(self.client.request.call_args.args[2])
        self.assertEqual(body['textQuery'], 'no red meat south indian restaurants in HSR Layout, Bangalore, India')
        self.assertEqual((body['pageSize'], body['minRating']), (20, 4.0))
        box = body['locationRestriction']['rectangle']
        self.assertAlmostEqual(box['low']['latitude'], 12.88462, places=4)
        self.assertAlmostEqual(box['high']['longitude'], 77.66658, places=4)
        for who in ('owner', 'partner'):
            result = self.get(who).json['data']
            self.assertEqual([o['place_id'] for o in result['options']], ['3','2','1'])
            self.assertTrue(all(o['can_load'] for o in result['options']))
            self.assertFalse(result['can_search'])
        self.assertEqual(self.http.call_count, 1)

    def test_saved_unavailable_plan_can_retry_at_lowest_budget_without_changing_answers(self):
        os.environ['DHASHU_RESTAURANT_MODE'] = 'suggest'
        record = db.fetch_one(self.conn, 'BookingSnapshot', dateplan_id=self.pid)
        snap = json.loads(record['payload_json'])
        snap['preferences'][0].update(budget=[places.BANDS[3], places.BANDS[2]], cuisine=['Thai'])
        snap['preferences'][1].update(budget=[places.BANDS[1], places.BANDS[0]], cuisine=['Italian'])
        snap['budget_bands'] = places.BANDS[:]
        original = json.dumps(snap)
        self.conn.execute('UPDATE BookingSnapshot SET payload_json=? WHERE id=?', (original, self.pid))
        suggestions.save(self.conn, self.pid, dict(revision=1, searched_at=int(time.time())-601,
            state='unavailable', ids=[], votes={}))
        self.conn.commit()
        expensive = dict(SAMPLE, id='pricey', priceRange={'startPrice': {'currencyCode':'INR','units':'2200'}})
        self.client.getresponse.return_value = response([expensive, SAMPLE])
        self.assertTrue(self.get().json['data']['can_search'])
        self.http.assert_not_called()
        result = self.post(revision=1).json['data']
        self.assertEqual(result['state'], 'options')
        self.assertEqual([o['place_id'] for o in result['options']], [SAMPLE['id']])
        self.assertEqual(self.http.call_count, 1)
        query = json.loads(self.client.request.call_args.args[2])['textQuery']
        self.assertIn('multi-cuisine', query)
        self.assertNotIn('INR', query)
        self.assertEqual(db.fetch_one(self.conn, 'BookingSnapshot', dateplan_id=self.pid)['payload_json'], original)

    def test_missing_budget_never_triggers_google(self):
        record = db.fetch_one(self.conn, 'BookingSnapshot', dateplan_id=self.pid)
        snap = json.loads(record['payload_json'])
        snap['preferences'][1]['budget'] = []
        self.conn.execute('UPDATE BookingSnapshot SET payload_json=? WHERE id=?', (json.dumps(snap), self.pid))
        self.conn.commit()
        self.assertEqual(self.post().json['data']['state'], 'unavailable')
        self.http.assert_not_called()

    def test_version_mode_and_closed_date_guards(self):
        self.f.headers['owner']['X-DhaShu-Booking-Version'] = '1'
        self.assertEqual(self.get().json['data']['mode'], 'manual')
        self.assertEqual(self.post().status_code, 426)
        for mode in ['disabled', 'manual', 'simulation', 'simulation,suggest', 'suggest,manual']:
            os.environ['DHASHU_RESTAURANT_MODE'] = mode
            self.assertEqual(self.post().status_code, 404)
        os.environ['DHASHU_RESTAURANT_MODE'] = 'suggest'
        self.f.headers['owner']['X-DhaShu-Booking-Version'] = '2'
        self.assertEqual(self.get().json['data']['mode'], 'suggest')
        self.conn.execute("UPDATE DatePlan SET status='cancelled'")
        self.conn.commit()
        self.assertEqual(self.post().status_code, 409)
        self.http.assert_not_called()

    def test_pro_provider_minimum_and_no_server_retry_on_bad_key(self):
        os.environ['DHASHU_PLACES_TIER'] = 'pro'
        self.client.getresponse.return_value = response(status=403)
        self.assertEqual(self.post().json['data']['state'], 'unavailable')
        args = self.client.request.call_args.args
        self.assertEqual(args[3]['X-Goog-FieldMask'], places.PRO_MASK)
        self.assertEqual(json.loads(args[2])['minRating'], 4.0)
        self.assertEqual(self.http.call_count, 1)

    def publish(self):
        manual.save_slot(self.conn, 'owner-admin', {'city': 'BLR', 'neighbourhood': 'indiranagar',
            'name': 'Held Table', 'address': 'Kitchen Lane', 'maps_url': 'https://maps.app.goo.gl/example',
            'date': self.plan['datetime'][:10], 'meal_slot': 'dinner', 'cuisines': ['south_indian'],
            'diets': list(places.DIETS.values()), 'estimate_minor': 60000, 'capacity': 1,
            'priority': 10, 'status': 'published', 'notes': ''})

    def test_manual_priority_and_direct_search_cannot_bypass_it(self):
        self.publish()
        self.assertEqual(self.get().json['data']['mode'], 'manual')
        self.assertEqual(self.post().status_code, 409)
        self.http.assert_not_called()

    def test_late_admin_stock_cannot_duplicate_a_pair_choice(self):
        self.post()
        self.post('choose', revision=1, place_id=SAMPLE['id'])
        self.publish()
        self.assertEqual(self.get().json['data']['state'], 'waiting')
        quote = manual.view(self.conn, 'owner', self.pid)['options'][0]['quote_id']
        result = self.f.request(self.path+'/actions', method='POST',
            body={'action': 'select', 'revision': 0, 'quote_id': quote})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(manual.report(self.conn)['demand'], [])

    def test_concurrent_searches_only_one_provider_call(self):
        def attempt(who):
            conn = db.get_connection(self.f.db_path)
            try:
                return suggestions.search(conn, who, self.pid, {'revision': 0})['state']
            except suggestions.ApiError as error:
                return error.status
            finally:
                conn.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(attempt, ['owner', 'partner']))
        self.assertCountEqual(result, ['options', 409])
        self.assertEqual(self.http.call_count, 1)


class PilotTests(unittest.TestCase):
    def test_preview_and_production_guard(self):
        from tools import places_pilot
        with patch.object(db, 'get_connection') as connect, redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
            places_pilot.main(['--count', '20'])
            self.assertEqual(output.getvalue().count('Bengaluru'), 20)
            with patch.dict(os.environ, {'RAILWAY_ENVIRONMENT_NAME': 'production'}), self.assertRaises(SystemExit):
                places_pilot.main(['--send'])
            connect.assert_not_called()

    def test_pilot_uses_only_aggregate_output_and_closes_connection(self):
        from tools import places_pilot
        config = {'RAILWAY_ENVIRONMENT_NAME':'staging', 'DATABASE_URL':'postgresql://example.invalid',
                  'GOOGLE_PLACES_API_KEY':'fixture', 'DHASHU_PLACES_TIER':'enterprise'}
        with patch.dict(os.environ, config, clear=True), patch.object(db, 'get_connection') as connect, \
                patch.object(places, 'search_text', return_value=[SAMPLE]) as search, redirect_stdout(StringIO()) as output:
            places_pilot.main(['--start', '2', '--count', '19', '--send'])
            self.assertEqual(search.call_count, 19)
            self.assertIn('Regular hours present: 19/19', output.getvalue())
            self.assertNotIn('Sample Kitchen', output.getvalue())
            connect.return_value.close.assert_called_once()
