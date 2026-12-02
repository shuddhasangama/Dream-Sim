"""markets-admin (owner, 2 Dec 12:15): Admin › City readiness as one compact table.

Business rule unchanged (weekly matches and dates need Discovery + Verification + Payments +
Restaurants + Support on and the city not paused). New: turning a city Live, Pausing and un-pausing
need a reason (10-300 characters); every change is audited and kept in Recent changes (who, when,
city, before -> after, reason); members per city (app accounts); the Simulation tag for restaurants."""
import json
import os
from unittest.mock import patch

import discovery
import launch_cities
import test_admin_dashboard

ALL_ON = dict(discovery=True, verification=True, payments=True, restaurants=True, support=True, paused=False)
NOT_READY = {**ALL_ON, 'restaurants': False}


class Base(test_admin_dashboard.AdminDashboardTests):
    pass


for _name in [n for n in dir(test_admin_dashboard.AdminDashboardTests) if n.startswith('test_')]:
    setattr(Base, _name, None)


class StatusRuleTests(Base):
    def test_status_and_impact_follow_the_unchanged_rule(self):
        self.assertEqual(discovery.status(ALL_ON), ('live', []))
        self.assertEqual(discovery.status(NOT_READY), ('not_ready', ['restaurants']))
        self.assertEqual(discovery.status({**ALL_ON, 'discovery': False, 'support': False}), ('not_ready', ['discovery', 'support']))
        self.assertEqual(discovery.status({**ALL_ON, 'paused': True}), ('paused', []))
        # status 'live' is exactly market()['ready']
        for flags in (ALL_ON, NOT_READY, {**ALL_ON, 'paused': True}):
            discovery.configure_market(self.conn, 'BLR', flags)
            self.assertEqual(discovery.market(self.conn, 'Bangalore')['ready'], discovery.status(flags)[0] == 'live')
        self.assertTrue(discovery.impactful(NOT_READY, ALL_ON))                       # turning Live
        self.assertTrue(discovery.impactful(ALL_ON, {**ALL_ON, 'paused': True}))      # Pause
        self.assertTrue(discovery.impactful({**NOT_READY, 'paused': True}, NOT_READY))  # un-pause
        self.assertFalse(discovery.impactful(NOT_READY, {**NOT_READY, 'support': False}))
        self.assertFalse(discovery.impactful(ALL_ON, NOT_READY))                      # a live city losing a switch saves at once (with undo)


class RouteTests(Base):
    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def post(self, code, values, reason=None, headers=None):
        body = {'code': code, 'values': values, **({'reason': reason} if reason is not None else {})}
        return self.client.post('/api/markets/readiness', json=body, headers=headers or self.headers())

    def report(self):
        r = self.client.get('/api/reports/markets')
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def test_table_lists_every_city_sorted_with_members_and_summary(self):
        self.login()
        self.assertEqual(self.post('BOM', ALL_ON, 'Mumbai launch approved by the owner.').status_code, 200)
        self.assertEqual(self.post('DEL', {**ALL_ON, 'paused': True}, 'Delhi paused for a venue review.').status_code, 200)
        data = self.report()
        names = [m['name'] for m in data['markets']]
        self.assertEqual(sorted(names), sorted(c['name'] for c in launch_cities.CITIES))
        self.assertEqual(data['markets'][0]['name'], 'Mumbai')                       # live first
        self.assertEqual(data['markets'][-1]['name'], 'Delhi')                       # paused last
        not_ready = [m for m in data['markets'] if m['status'] == 'not_ready']
        self.assertEqual(not_ready[0]['name'], 'Bangalore')                          # then by members: u1 is in Bangalore
        blr = next(m for m in data['markets'] if m['name'] == 'Bangalore')
        self.assertEqual(blr['members'], 1)                                          # u2 has sign-in off: not counted
        self.assertTrue(blr['needs'])
        self.assertEqual(data['summary'], {'live': 1, 'not_ready': len(names) - 2, 'paused': 1})
        self.assertIn('rule', data)

    def test_simple_switch_saves_at_once_audited_and_recorded(self):
        self.login()
        r = self.post('BLR', {**NOT_READY, 'support': False})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()['market']['status'], 'not_ready')
        self.assertIn('support', r.get_json()['market']['needs'])
        history = self.report()['history']
        self.assertEqual(history[0]['city'], 'Bangalore')
        self.assertIn('by', history[0]); self.assertEqual(history[0]['by'], 'office@shuddhasangama.org')
        self.assertNotIn('changed_by', history[0])
        actions = [row['action'] for row in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()]
        self.assertIn('market_readiness', actions)

    def test_live_pause_and_unpause_need_a_reason(self):
        self.login()
        self.post('BLR', NOT_READY)
        # quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): a reason is optional with no minimum; only more than 1,000 characters is refused.
        for reason in ('x' * 1001,):
            r = self.post('BLR', ALL_ON, reason)
            self.assertEqual(r.status_code, 400, reason)
            self.assertEqual(r.get_json().get('code'), 'validation_error')
            self.assertIn('1,000 characters', r.get_json()['error'])
        self.assertFalse(discovery.market(self.conn, 'Bangalore')['ready'])        # nothing changed
        self.assertEqual(self.post('BLR', ALL_ON, 'Bangalore launch approved.').status_code, 200)
        self.assertTrue(discovery.market(self.conn, 'Bangalore')['ready'])
        paused = {**ALL_ON, 'paused': True}
        # quick-fixes bug 3: pausing with no reason is accepted and records the default reason; un-pausing with an
        # over-long reason is refused (nothing changes); every impactful change still carries a reason in history.
        self.assertEqual(self.post('BLR', paused).status_code, 200)
        self.assertEqual(self.post('BLR', ALL_ON, 'x' * 1001).status_code, 400)
        self.assertTrue(discovery.market(self.conn, 'Bangalore')['paused'])        # still paused
        self.assertEqual(self.post('BLR', ALL_ON, 'Venue issue resolved today.').status_code, 200)
        history = self.report()['history']
        self.assertEqual([h['reason'] for h in history[:3]], ['Venue issue resolved today.', 'City readiness changed by the owner', 'Bangalore launch approved.'])
        self.assertEqual((history[0]['status_before'], history[0]['status_after']), ('paused', 'live'))
        self.assertEqual(history[1]['changes'], [{'switch': 'paused', 'before': False, 'after': True}])

    def test_undo_of_a_simple_switch_restores_the_previous_values(self):
        self.login()
        self.post('BLR', ALL_ON, 'Bangalore launch approved.')
        r = self.post('BLR', NOT_READY)                                              # simple (a live city loses a switch)
        self.assertEqual(r.status_code, 200)
        before = r.get_json()['before']
        self.assertEqual(before, ALL_ON)
        r = self.post('BLR', before, 'Undo: restored the previous setting.')        # what the Undo button sends
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['market']['status'], 'live')
        self.assertEqual(self.report()['history'][0]['reason'], 'Undo: restored the previous setting.')

    def test_owner_only_and_csrf(self):
        self.login()
        self.assertEqual(self.post('BLR', NOT_READY, headers={'Origin': 'http://localhost'}).status_code, 403)
        self.conn.execute('UPDATE "AdminIdentity" SET role=?', ('support',)); self.conn.commit()
        self.assertEqual(self.client.get('/api/reports/markets').status_code, 403)
        self.assertEqual(self.post('BLR', NOT_READY).status_code, 403)

    def test_bad_input_is_refused(self):
        self.login()
        self.assertEqual(self.post('XXX', ALL_ON, 'Unknown city code test.').status_code, 400)
        self.assertEqual(self.post('BLR', {**ALL_ON, 'paused': 'no'}).status_code, 400)
        self.assertEqual(self.client.post('/api/markets/readiness', json={'code': 'BLR', 'values': ALL_ON, 'extra': 1}, headers=self.headers()).status_code, 400)

    def test_simulation_tag_and_recent_changes_limit(self):
        self.login()
        with patch.dict(os.environ, {'DHASHU_RESTAURANT_MODE': 'simulation'}):
            self.assertTrue(self.report()['restaurant_simulation'])
        with patch.dict(os.environ, {'DHASHU_RESTAURANT_MODE': 'disabled'}):
            self.assertFalse(self.report()['restaurant_simulation'])
        for i in range(12):
            self.post('BLR', {**NOT_READY, 'support': i % 2 == 0})
            self.post('HYD', {**NOT_READY, 'payments': i % 2 == 0})
        history = self.report()['history']
        self.assertEqual(len(history), 20)
        self.assertEqual(history, sorted(history, key=lambda h: h['changed_at'], reverse=True))
        text = json.dumps(history)
        for private in ('+9190', 'PRIVATE', 'u1', 'u2'):
            self.assertNotIn(private, text)
