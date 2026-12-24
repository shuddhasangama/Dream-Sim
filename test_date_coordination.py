"""Two-phone scheduling and restaurant handoff in Google-only mode, offline."""
from datetime import datetime
import json
import os
import unittest
from unittest.mock import patch

import ceremony
import db
import manual_restaurants as manual
import places_search as places
import planning_service as planning
import suggest_restaurants as suggestions
import test_booking_coordination as fixtures
from test_suggest_restaurants import SAMPLE, response


class CoordinationTests(unittest.TestCase):
    def setUp(self):
        f = self.f = fixtures.BookingTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.conn = f.conn
        for headers in f.headers.values():
            headers['X-DhaShu-Booking-Version'] = '2'
        for p in (patch.dict(os.environ, {
                'DHASHU_RESTAURANT_MODE': 'suggest', 'DHASHU_PLACES_DETAILS': 'pro',
                'DHASHU_PLACES_TIER': 'enterprise', 'DHASHU_PLACES_DAILY_LIMIT': '25',
                'GOOGLE_PLACES_API_KEY': 'offline-only', 'DHASHU_ASYNC_TEST': '0',
                'DHASHU_MANUAL_CLOCK_START': '2027-06-09T18:00',
                'BETA_DATE_SIMULATION_ENABLED': '1', 'DHASHU_IDENTITY_CAPTURE_ENABLED': '0'}),
                patch.object(manual, 'now', return_value=datetime(2027, 6, 10, tzinfo=manual.TZ))):
            p.start()
            self.addCleanup(p.stop)
        http = patch.object(places.http.client, 'HTTPSConnection')
        self.http = http.start()
        self.addCleanup(http.stop)
        self.cafes = {str(i): dict(SAMPLE, id=str(i), displayName={'text': 'Cafe ' + str(i)},
            formattedAddress='Address ' + str(i), location={'latitude': 12.975, 'longitude': 77.607},
            regularOpeningHours={'periods': [{'open': {'day': 0, 'hour': 0}}]}) for i in range(4)}
        self.http.return_value.getresponse.return_value = response(self.cafes.values())
        self.conn.execute("UPDATE LockIn SET week=75, meeting_area='mg-road'")
        self.conn.commit()
        for who in ('owner', 'partner'):
            self.assertEqual(f.align(who).status_code, 200)
        self.week = self.calendar()['planning_week']
        self.time = {'day': 'Sun', 'meal_slot': 'lunch', 'neighbourhood': 'mg-road',
                     'cycle': 1, 'week': self.week}
        self.save('owner', 'Sat')
        self.save('partner', 'Sun')

    def calendar(self, who='owner'):
        return self.f.request(self.f.base+'/calendar', uid=who).json['data']

    def save(self, who, day, share=True, dining=True):
        body = {'week': self.week, 'share_offer': share, 'share_dining': dining,
                'slots': [{'day': day, 'meal_slot': m} for m in ('lunch', 'coffee')]}
        r = self.f.request(self.f.base+'/availability', uid=who, method='PUT', body=body)
        self.assertEqual(r.status_code, 200, r.json)

    def submit(self, who='owner', **changes):
        return self.f.request(self.f.base+'/date-plan', uid=who, method='POST', body={**self.time, **changes})

    def propose(self):
        os.environ['DHASHU_MANUAL_CLOCK_START'] = '2027-06-10T12:00'
        result = self.submit(accept_offer=True)
        self.assertEqual(result.status_code, 200, result.json)
        self.http.assert_not_called()
        return result.json['data']['time_proposal']['id']

    def confirm(self, token):
        r = self.submit('partner', proposal_id=token)
        self.assertEqual(r.status_code, 200, r.json)
        self.path = '/date-plans/' + r.json['data']['id']
        return r.json['data']

    def act(self, action, who='owner', revision=1, **extra):
        return self.f.request(self.path+'/restaurant/suggestions/'+action, uid=who, method='POST',
                              body={'revision': revision, **extra})

    def detail(self, who, pid, revision=1):
        self.http.return_value.getresponse.return_value.read.return_value = json.dumps(self.cafes[pid]).encode()
        r = self.act('details', who, revision, place_id=pid)
        self.assertEqual(r.status_code, 200, r.json)
        return r.json['data']

    def flexible(self,who):
        for uid in ('owner','partner'):
            row=db.fetch_one(self.conn,'User',id=uid)
            stats=db.load_json_field(row['stats_json'],{})
            stats['neighbourhoods']=['Any'] if uid==who else ['hsr-layout','koramangala']
            db.insert_row(self.conn,'User',{**row,'stats_json':json.dumps(stats),
                          'preferences_json':json.dumps({'date_areas':['Any']})})
        os.environ['DHASHU_MANUAL_CLOCK_START']='2027-06-10T12:00'

    def test_any_keeps_both_neighbourhoods_in_every_google_request(self):
        self.flexible('partner')
        for uid in ('owner','partner'):
            view=self.calendar(uid)
            self.assertEqual(set(view['booking']['shared_neighbourhoods']),{'hsr-layout','koramangala'})
            self.assertTrue(view['booking']['search_all_shared'])
            self.assertIsNone(view['date_neighbourhoods']['agreed'])
        self.assertEqual(self.submit(accept_offer=True).status_code,409)
        del self.time['neighbourhood']
        restaurant=self.confirm(self.propose())['restaurant']
        self.assertEqual(set(restaurant['areas']),{'HSR Layout','Koramangala'})
        self.assertTrue(self.http.return_value.request.called)
        for request in self.http.return_value.request.call_args_list:
            body=json.loads(request.args[2])
            self.assertIn('HSR Layout',body['textQuery'])
            self.assertIn('Koramangala',body['textQuery'])
            self.assertNotIn('MG Road',body['textQuery'])
            self.assertIn('locationRestriction',body)

    def test_reversed_any_explicit_area_narrows(self):
        self.flexible('owner')
        self.assertEqual(set(self.calendar()['booking']['shared_neighbourhoods']),{'hsr-layout','koramangala'})
        self.time['neighbourhood']='koramangala'
        self.assertEqual(self.confirm(self.propose())['restaurant']['areas'],['Koramangala'])

    def test_changed_areas_require_new_proposal_and_never_fall_back_to_preview(self):
        self.flexible('partner')
        del self.time['neighbourhood']
        token=self.propose()
        row=db.fetch_one(self.conn,'User',id='partner')
        db.insert_row(self.conn,'User',{**row,'preferences_json':json.dumps({'date_areas':['whitefield']})})
        self.assertTrue(self.calendar()['date_neighbourhoods']['no_overlap'])
        self.assertEqual(self.submit('partner',proposal_id=token).status_code,409)
        db.insert_row(self.conn,'User',{**row,'preferences_json':json.dumps({'date_areas':['hsr-layout']})})
        self.assertIsNone(self.calendar()['time_proposal'])
        self.assertEqual(self.submit('partner',proposal_id=token).status_code,409)
        self.http.assert_not_called()
        self.assertEqual(self.confirm(self.propose())['restaurant']['areas'],['HSR Layout'])

    def test_mg_road_disjoint_dining_choices_search_after_time_confirmation(self):
        for who, budget, cuisine, diet in [('owner', 0, 'Thai', 'Jain'), ('partner', 2, 'Italian', 'Vegetarian')]:
            r = self.f.request(self.f.base+'/alignment', uid=who, method='PUT',
                               body={'budget':[places.BANDS[budget]], 'cuisine':[cuisine], 'diet':diet})
            self.assertEqual(r.status_code, 200, r.json)
        self.save('owner', 'Sat')
        self.save('partner', 'Sun')
        token = self.propose()
        plan = self.confirm(token)
        self.assertEqual(plan['budget_estimate'], places.BANDS[0])
        self.assertEqual(plan['cuisine'], 'Multi-cuisine')
        self.assertEqual(len(plan['restaurant']['options']), 3)
        self.assertEqual(self.http.call_count, 1)
        query = json.loads(self.http.return_value.request.call_args.args[2])['textQuery']
        self.assertIn('jain vegetarian multi-cuisine restaurants in MG Road', query)
        self.assertNotIn('INR', query)
        self.assertEqual(self.confirm(token)['id'], plan['id'])
        self.assertEqual(self.http.call_count, 1)

    def test_two_weekend_schedules_then_one_time_one_search(self):
        self.assertIsNone(self.calendar()['booking'])
        self.assertIsNone(self.calendar()['partner_preferences'])
        self.assertEqual(self.submit(accept_offer=True).status_code, 409)
        os.environ['DHASHU_MANUAL_CLOCK_START'] = '2027-06-10T12:00'
        before = self.calendar()
        other = self.calendar('partner')
        for mine, theirs in ((before, other), (other, before)):
            self.assertEqual(mine['booking']['offered_slots'], theirs['my_slots'])
            self.assertEqual(mine['partner_preferences']['slots'], theirs['my_slots'])
            self.assertEqual(mine['booking']['shared_neighbourhoods'], ['mg-road'])
            self.assertFalse(mine['overlap'])
        self.assertEqual(self.submit(accept_offer=True, neighbourhood='indiranagar').status_code, 409)
        self.assertEqual(self.submit(accept_offer=True, week=self.week-1).status_code, 409)
        token = self.propose()
        self.assertEqual(before['my_slots'], self.calendar()['my_slots'])
        self.assertEqual(self.submit(proposal_id=token).status_code, 409)
        other_proposal = self.submit('partner', day='Sat', accept_offer=True).json['data']['time_proposal']
        self.assertFalse(other_proposal['mine'])
        self.assertEqual(other_proposal['id'], token)
        self.assertFalse(db.fetch_all(self.conn, 'DatePlan'))
        self.http.assert_not_called()
        result = self.confirm(token)
        self.assertEqual(result['restaurant']['state'], 'options', result)
        self.assertEqual(len(result['restaurant']['options']), 3)
        self.assertEqual(result['booking']['neighbourhoods'], [{'id':'mg-road', 'name':'MG Road'}])
        self.assertIn('MG Road', json.loads(self.http.return_value.request.call_args.args[2])['textQuery'])
        self.assertEqual(self.calendar()['overlap'], [{'day':'Sun', 'meal_slot':'lunch'}])
        self.assertEqual(len(self.calendar()['my_slots']), 3)
        self.assertEqual(other['my_slots'], self.calendar('partner')['my_slots'])
        self.assertFalse(self.calendar()['editable'])
        self.assertEqual(self.confirm(token)['id'], result['id'])
        self.assertEqual(self.act('search', revision=0).json['data']['state'], 'options')
        self.assertEqual(len(db.fetch_all(self.conn, 'DatePlan')), 1)
        self.assertEqual(self.http.call_count, 1)

    def test_edits_expiry_and_private_slots(self):
        token = self.propose()
        self.save('partner', 'Sun', share=False, dining=False)
        self.assertIsNone(self.calendar()['booking'])
        self.assertIsNone(self.calendar()['partner_preferences'])
        self.assertEqual(self.submit('partner', proposal_id=token).status_code, 409)
        self.assertEqual(self.submit(accept_offer=True).status_code, 409)
        self.save('partner', 'Sun', dining=False)
        self.assertIsNone(self.calendar()['partner_preferences'])
        self.assertEqual(len(self.calendar()['booking']['offered_slots']), 2)
        with patch.object(planning, 'paid', return_value=False):
            self.assertIsNone(self.calendar()['booking'])
            self.assertEqual(self.submit(accept_offer=True).status_code, 403)
        token = self.propose()
        os.environ['DHASHU_MANUAL_CLOCK_START'] = '2027-06-11T00:00'
        self.assertEqual(self.f.request(self.f.base+'/calendar').status_code, 409)
        self.assertEqual(self.submit('partner', proposal_id=token).status_code, 409)
        self.http.assert_not_called()

    def test_existing_overlap_does_not_add_slots_and_timeout_keeps_time(self):
        self.save('owner', 'Sun')
        os.environ['DHASHU_MANUAL_CLOCK_START'] = '2027-06-10T12:00'
        self.assertTrue(self.calendar()['booking']['ready'])
        token = self.submit().json['data']['time_proposal']['id']
        self.http.assert_not_called()
        self.http.return_value.getresponse.side_effect = TimeoutError()
        self.assertEqual(self.confirm(token)['restaurant']['state'], 'unavailable')
        self.assertEqual(len(self.calendar()['my_slots']), 2)
        self.assertEqual(self.confirm(token)['restaurant']['state'], 'unavailable')
        self.assertEqual(self.http.call_count, 1)

    def test_votes_booking_and_signed_plan_can_reopen_immediately(self):
        plan = self.confirm(self.propose())
        self.assertEqual(self.act('choose', 'owner', place_id='0').status_code, 409)
        with patch.object(suggestions.time, 'time', return_value=suggestions.time.time()+601):
            again = self.act('search', 'partner').json['data']
            self.assertFalse(again['can_search'])
            self.assertEqual([o['place_id'] for o in again['options']],
                             [o['place_id'] for o in plan['restaurant']['options']])
            self.assertFalse(any('name' in o for o in again['options']))
            self.assertEqual(self.http.call_count, 1)
        for pid in ('0', '1', '2'):
            self.detail('owner', pid)
        self.detail('partner', '2')
        self.assertEqual(self.act('choose', 'owner', place_id='0').json['data']['state'], 'waiting')
        self.assertEqual(self.act('choose', 'partner', place_id='2').json['data']['state'], 'different')
        self.assertEqual(self.f.request(self.path+'/agreement/steps', method='POST',
                                        body={'step':'playbook'}).json['error']['code'], 'venue_required')
        self.assertEqual(self.detail('owner', '2', 1)['options'][2]['name'], 'Cafe 2')
        self.assertEqual(self.act('choose', 'owner', 1, place_id='2').status_code, 409)
        self.assertEqual(self.act('choose', 'owner', 2, place_id='2').json['data']['state'], 'chosen')
        self.assertEqual(self.act('choose', 'partner', 3, place_id='0').status_code, 409)
        self.assertEqual(self.act('booked', 'partner', 3).json['data']['state'], 'booked')
        self.assertEqual(self.act('details', 'partner', 4, place_id='1').status_code, 400)
        os.environ['DHASHU_MANUAL_CLOCK_START'] = '2027-06-10T18:00'
        with patch('dateplan.verify_face', return_value=True):
            for who in ('owner','partner'):
                for body in ({'step':'playbook'}, {'step':'sign', 'signed_name':who,
                        'acks':list(ceremony.ack_keys(ceremony.DATE_AGREEMENT))}, {'step':'face'}):
                    r = self.f.request(self.path+'/agreement/steps', uid=who, method='POST', body=body)
                    self.assertEqual(r.status_code, 200, r.json)
        signatures = db.fetch_all(self.conn, 'Signature')
        self.assertEqual(len(signatures), 2)
        for who in ('owner', 'partner', 'owner'):
            calls = self.http.call_count
            full = self.f.request(self.path, uid=who).json['data']
            agreement = self.f.request(self.path+'/agreement', uid=who).json['data']
            text = agreement['clauses'][1]['body']
            for value in ('MG Road','2027','IST','Google Place ID 2','query_place_id=2'):
                self.assertIn(value, text)
            self.assertNotIn('Cafe 2', text)
            self.assertNotIn('Address 2', text)
            self.assertTrue(full['my_signed'] and full['partner_signed'])
            self.assertEqual(full['restaurant']['state'], 'booked')
            self.assertTrue(full['restaurant']['selected']['can_load'])
            self.f.request(self.path+'/restaurant', uid=who)
            self.assertEqual(self.http.call_count, calls)
            item = self.detail(who, '2', 4)['selected']
            self.assertEqual((item['name'], item['address']), ('Cafe 2','Address 2'))
            self.assertIn('query_place_id=2', item['maps_url'])
        self.assertEqual(db.fetch_all(self.conn, 'Signature'), signatures)
        stored = db.fetch_one(self.conn, 'RestaurantSuggestion', id=plan['id'])['payload_json']
        self.assertNotIn('Cafe 2', stored)
        self.assertNotIn('Address 2', stored)

    def test_partner_vote_during_details_and_predeployment_lookup_record(self):
        plan = self.confirm(self.propose())
        pid = plan['id']
        data = suggestions.load(self.conn, pid)
        data.pop('list_revision')
        data.pop('displayed')
        data['lookups'] = {'a': {'1': int(suggestions.time.time())}}
        suggestions.save(self.conn, pid, data)
        self.conn.commit()
        self.assertTrue(self.f.request(self.path).json['data']['restaurant']['options'][1]['can_load'])
        self.detail('owner', '0')
        self.detail('partner', '1')
        self.act('choose', 'owner', place_id='0')

        def vote_during_lookup(place, charge):
            result = suggestions.decide(self.conn, 'partner', pid, {'revision':1, 'place_id':'1'}, 'choose')
            self.assertEqual(result['state'], 'different')
            return {'place_id': place, 'name': 'Cafe 1'}

        with patch.object(places, 'details', side_effect=vote_during_lookup):
            result = self.detail('owner', '1')
        self.assertEqual(result['revision'], 2)
        self.assertEqual(result['options'][1]['name'], 'Cafe 1')
        self.assertEqual(result['partner_choice'], '1')
        self.assertEqual(self.act('choose', 'owner', 2, place_id='1').json['data']['state'], 'chosen')

    def test_no_shared_area_prevents_proposal_and_search(self):
        self.conn.execute('UPDATE LockIn SET meeting_area=NULL')
        self.conn.commit()
        body = self.calendar('partner')['alignment']['mine']
        body['neighbourhoods'] = ['hsr-layout']
        r = self.f.request(self.f.base+'/alignment', uid='partner', method='PUT', body=body)
        self.assertEqual(r.status_code, 200, r.json)
        os.environ['DHASHU_MANUAL_CLOCK_START'] = '2027-06-10T12:00'
        self.assertFalse(self.calendar()['booking']['offered_neighbourhoods'])
        self.assertEqual(self.submit(accept_offer=True, neighbourhood='hsr-layout').status_code, 409)
        self.http.assert_not_called()

    def test_partner_can_also_propose_and_failed_plan_does_not_add_time(self):
        os.environ['DHASHU_MANUAL_CLOCK_START'] = '2027-06-10T12:00'
        token = self.submit('partner', day='Sat', accept_offer=True).json['data']['time_proposal']['id']
        original = planning.save

        def interrupt(conn, table, row):
            if table == 'DatePlan':
                raise RuntimeError('interrupted')
            original(conn, table, row)

        with patch.object(planning, 'save', side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                planning.confirm(self.conn, 'owner', 'lock-1', 'Sat', 'lunch',
                                 fixtures.app_module.slot_datetime, 1, area='mg-road', supplied_week=self.week,
                                 clock=fixtures.app_module.clock_module.SimulationClock.at(self.week, 'Thu', 12),
                                 proposal_id=token)
        self.assertEqual(len(self.calendar('partner')['my_slots']), 2)
        self.assertEqual(self.calendar()['time_proposal']['id'], token)
        self.assertFalse(db.fetch_all(self.conn, 'BookingSnapshot'))
        self.http.assert_not_called()
        result = self.submit('owner', day='Sat', proposal_id=token)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(len(self.calendar('partner')['my_slots']), 3)
        self.assertEqual(self.http.call_count, 1)

    def test_quota_fallback_preserves_maps_and_prevents_blind_vote(self):
        os.environ['DHASHU_PLACES_DAILY_LIMIT'] = '1'
        self.confirm(self.propose())
        result = self.detail('owner', '1')
        self.assertTrue(result['details_unavailable'])
        self.assertEqual(result['details_reason'], 'daily_limit')
        usage = manual.report(self.conn)['places_usage']
        self.assertEqual(usage['days']['2027-06-10']['blocked'], 1)
        self.assertEqual(usage['details']['used'], 0)
        self.assertIn('query_place_id=1', result['options'][1]['maps_url'])
        self.assertEqual(self.act('choose', place_id='1').status_code, 409)
        self.assertEqual(self.http.call_count, 1)
