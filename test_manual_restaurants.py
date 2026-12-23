import concurrent.futures
import json
import os
import unittest
from datetime import datetime
from unittest.mock import patch

import db
import manual_restaurants as manual
import planning_service
from api_contract import ApiError
import test_booking_coordination as fixtures


class ManualRestaurantTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.BookingTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.prepare()
        for headers in self.f.headers.values():
            headers['X-DhaShu-Booking-Version'] = '1'
        for p in (patch.dict(os.environ, {'DHASHU_RESTAURANT_MODE': 'manual'}),
                  patch.object(manual, 'now', return_value=datetime(2026, 1, 5, tzinfo=manual.TZ))):
            p.start()
            self.addCleanup(p.stop)
        response = self.f.confirm()
        self.assertEqual(response.status_code, 200, response.json)
        self.plan = response.json['data']
        self.conn = self.f.conn
        self.pid = self.plan['id']
        self.body = {'city': 'BLR', 'neighbourhood': 'indiranagar', 'name': 'Test Kitchen',
            'address': 'Indiranagar, Bangalore', 'maps_url': 'https://maps.app.goo.gl/test',
            'date': self.plan['datetime'][:10], 'meal_slot': 'dinner', 'cuisines': ['south_indian'],
            'diets': ['vegetarian', 'vegan', 'jain', 'halal', 'eggetarian', 'no_red_meat', 'unrestricted'],
            'estimate_minor': 60000, 'capacity': 1, 'priority': 10, 'status': 'published', 'notes': ''}
        self.sid = manual.save_slot(self.conn, 'owner-admin', self.body)

    def choose(self, uid='owner', quote=None, pid=None, conn=None):
        conn, pid = conn or self.conn, pid or self.pid
        quote = quote or manual.view(conn, uid, pid)['options'][0]['quote_id']
        return manual.select(conn, uid, pid, {'action': 'select', 'revision': 0, 'quote_id': quote})

    def test_both_members_agree_and_retry_does_not_consume_twice(self):
        proposal = self.choose('partner')
        self.assertEqual(proposal['state'], 'waiting')
        self.assertEqual(db.fetch_one(self.conn, 'ManualRestaurantSlot', id=self.sid)['allocated'], 0)
        self.assertEqual(manual.view(self.conn, 'owner', self.pid)['partner_approval'], proposal['my_approval'])
        result = self.choose('owner')
        self.assertEqual(result['state'], 'selected')
        self.assertEqual(manual.view(self.conn, 'owner', self.pid)['selected']['name'], 'Test Kitchen')
        self.choose('owner', result['selected']['quote_id'])
        self.assertEqual(db.fetch_one(self.conn, 'ManualRestaurantSlot', id=self.sid)['allocated'], 1)
        manual.confirm_reservation(self.conn, 'admin', {'id': self.pid, 'revision': 1, 'reference': 'TABLE-123'})
        self.assertEqual(manual.view(self.conn, 'owner', self.pid)['state'], 'confirmed')

    def test_optional_mismatch_required_filter_and_off_labels(self):
        manual.save_slot(self.conn, 'admin', {**self.body, 'id': self.sid, 'revision': 1, 'cuisines': ['italian']})
        self.assertEqual(manual.view(self.conn, 'owner', self.pid)['options'][0]['matches']['cuisine'], 'different')
        rules = json.loads(json.dumps(manual.DEFAULTS))
        rules['cuisine'] = 'required'
        manual.save_rules(self.conn, 'admin', {'city': 'BLR', 'rules': rules, 'revision': 0})
        self.assertEqual(manual.view(self.conn, 'owner', self.pid)['options'], [])
        rules['cuisine'] = 'off'
        manual.save_rules(self.conn, 'admin', {'city': 'BLR', 'rules': rules, 'revision': 1})
        self.assertEqual(manual.view(self.conn, 'owner', self.pid)['options'][0]['matches']['cuisine'], 'not_checked')

    def test_diet_and_city_remain_required(self):
        manual.save_slot(self.conn, 'admin', {**self.body, 'id': self.sid, 'revision': 1, 'diets': ['unrestricted']})
        self.assertEqual(manual.view(self.conn, 'owner', self.pid)['options'], [])
        manual.save_slot(self.conn, 'admin', {**self.body, 'id': self.sid, 'revision': 2, 'city': 'DEL', 'neighbourhood': 'saket'})
        self.assertEqual(manual.view(self.conn, 'owner', self.pid)['options'], [])

    def test_stale_quote_draft_and_closed_date_do_not_allocate(self):
        quote = manual.view(self.conn, 'owner', self.pid)['options'][0]['quote_id']
        manual.save_slot(self.conn, 'admin', {**self.body, 'id': self.sid, 'revision': 1, 'status': 'draft'})
        with self.assertRaises(ApiError): self.choose(quote=quote)
        self.assertEqual(db.fetch_one(self.conn, 'ManualRestaurantSlot', id=self.sid)['allocated'], 0)
        manual.save_slot(self.conn, 'admin', {**self.body, 'id': self.sid, 'revision': 2})
        quote = manual.view(self.conn, 'owner', self.pid)['options'][0]['quote_id']
        self.conn.execute("UPDATE DatePlan SET status='cancelled'"); self.conn.commit()
        with self.assertRaises(ApiError): self.choose(quote=quote)

    def test_foreign_member_and_sold_option_edits_rejected(self):
        with self.assertRaises(ApiError): manual.view(self.conn, 'stranger', self.pid)
        self.choose('partner')
        self.choose()
        with self.assertRaises(ApiError):
            manual.save_slot(self.conn, 'admin', {**self.body, 'id': self.sid, 'revision': 1, 'name': 'Different restaurant'})
        manual.save_slot(self.conn, 'admin', {**self.body, 'id': self.sid, 'revision': 1, 'status': 'draft'})
        self.assertEqual(manual.view(self.conn, 'partner', self.pid)['selected']['name'], 'Test Kitchen')
        self.conn.execute("UPDATE DatePlan SET status='cancelled'"); self.conn.commit()
        self.assertTrue(manual.report(self.conn)['allocations'][0]['needs_followup'])
        self.assertEqual(db.fetch_one(self.conn, 'ManualRestaurantSlot', id=self.sid)['allocated'], 1)

    def test_two_couples_race_for_one_table(self):
        for uid in ('third', 'fourth'): self.f.make_user(uid)
        original = db.fetch_one(self.conn, 'LockIn', id='lock-1')
        planning_service.save(self.conn, 'LockIn', {**original, 'id': 'lock-2', 'user_a': 'third', 'user_b': 'fourth'})
        plan = db.fetch_one(self.conn, 'DatePlan', id=self.pid)
        planning_service.save(self.conn, 'DatePlan', {**plan, 'id': 'plan:second', 'lockin_id': 'lock-2'})
        snap = db.fetch_one(self.conn, 'BookingSnapshot', dateplan_id=self.pid)
        planning_service.save(self.conn, 'BookingSnapshot', {**snap, 'id': 'plan:second', 'dateplan_id': 'plan:second', 'lockin_id': 'lock-2'})
        self.conn.commit()
        quote = manual.view(self.conn, 'owner', self.pid)['options'][0]['quote_id']
        self.choose('partner', quote)
        self.choose('fourth', quote, 'plan:second')
        def attempt(args):
            conn = db.get_connection(self.f.db_path)
            try:
                self.choose(args[0], quote, args[1], conn)
                return 'selected'
            except ApiError as exc:
                return exc.code
            finally:
                conn.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, [('owner', self.pid), ('third', 'plan:second')]))
        self.assertEqual(sorted(results), ['selected', 'state_conflict'])
        self.assertEqual(len(db.fetch_all(self.conn, 'ManualRestaurantAllocation')), 1)

    def test_city_area_rule_override_stale_rules_and_maps_validation(self):
        rules = json.loads(json.dumps(manual.DEFAULTS)); rules['cuisine'] = 'required'
        manual.save_rules(self.conn, 'admin', {'city': 'BLR', 'neighbourhood': 'indiranagar', 'rules': rules, 'revision': 0})
        self.assertEqual(manual.policy(self.conn, 'BLR', 'indiranagar')['rules']['cuisine'], 'required')
        self.assertEqual(manual.policy(self.conn, 'BLR', 'koramangala')['rules']['cuisine'], 'optional')
        with self.assertRaises(ApiError): manual.save_rules(self.conn, 'admin', {'city': 'BLR', 'neighbourhood': 'indiranagar', 'rules': rules, 'revision': 0})
        for url in ('javascript:alert(1)', 'https://evil.com/maps', 'https://google.com.evil.com/maps', 'https://google.com:bad/maps'):
            with self.subTest(url=url), self.assertRaises(ApiError): manual.map_url(url)

    def test_available_slots_rank_first_and_api_requires_both_choices(self):
        active = db.fetch_one(self.conn, 'LockIn', id='lock-1')
        from test_segment_efg_routes import app_module
        ranked = manual.rank_slots(self.conn, active, [{'day': 'Sat', 'meal_slot': 'lunch'}, {'day': 'Sat', 'meal_slot': 'dinner'}], app_module.slot_datetime)
        self.assertEqual(ranked[0]['meal_slot'], 'dinner')
        path = '/date-plans/' + self.pid + '/restaurant'
        state = self.f.request(path).json['data']
        response = self.f.request(path + '/actions', uid='partner', method='POST', body={'action': 'select', 'revision': 0, 'quote_id': state['options'][0]['quote_id']})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['data']['state'], 'waiting')
        self.assertEqual(self.choose()['state'], 'selected')

    def test_older_app_cannot_mistake_manual_booking_for_simulation(self):
        self.f.headers['owner'].pop('X-DhaShu-Booking-Version')
        result = self.f.request('/date-plans/' + self.pid)
        self.assertIsNone(result.json['data']['restaurant'])
        self.assertEqual(self.f.request('/date-plans/' + self.pid + '/restaurant').status_code, 426)

    def test_deletion_clears_private_preferences_without_releasing_table(self):
        import account_deletion
        self.choose('partner')
        self.choose()
        account_deletion.purge(self.conn, 'owner')
        snapshot = json.loads(db.fetch_one(self.conn, 'BookingSnapshot', dateplan_id=self.pid)['payload_json'])
        self.assertEqual(snapshot['preferences'][0], {})
        self.assertTrue(snapshot['preferences'][1])
        self.assertEqual(db.fetch_one(self.conn, 'ManualRestaurantSlot', id=self.sid)['allocated'], 1)
        row = db.fetch_one(self.conn, 'ManualRestaurantAllocation', id=self.pid)
        self.assertEqual(row['selected_by'], account_deletion.tombstone_id('owner'))


class ManualAdminTests(unittest.TestCase):
    def setUp(self):
        import test_admin_dashboard
        self.f = test_admin_dashboard.AdminDashboardTests()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)

    def test_owner_csrf_validation_and_audit(self):
        client = self.f.client
        self.assertEqual(client.get('/api/reports/restaurants').status_code, 401)
        self.f.login()
        report = client.get('/api/reports/restaurants')
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.json['places_usage']['search']['limit'], 6000)
        self.assertEqual(report.json['places_usage']['details']['limit'], 30000)
        body = {'city': 'BLR', 'revision': 0, 'rules': manual.DEFAULTS}
        self.assertEqual(client.post('/api/restaurants/rules', json=body, headers={'Origin': 'http://localhost'}).status_code, 403)
        headers = {'Origin': 'http://localhost', 'X-CSRF-Token': self.f.csrf()}
        result = client.post('/api/restaurants/rules', json=body, headers=headers)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json['rules'][0]['revision'], 1)
        self.assertEqual(client.post('/api/restaurants/rules', json=body, headers=headers).status_code, 409)
        actions = [r['action'] for r in self.f.conn.execute('SELECT action FROM "AdminAudit"')]
        self.assertIn('restaurant_rules', actions)

    def test_support_cannot_view_or_change_inventory(self):
        self.f.login(role='support')
        self.assertEqual(self.f.client.get('/api/reports/restaurants').status_code, 403)
        response = self.f.client.post('/api/restaurants/rules', json={'city': 'BLR'},
            headers={'Origin': 'http://localhost', 'X-CSRF-Token': self.f.csrf()})
        self.assertEqual(response.status_code, 403)
