"""Owner decision 2026-11-28: on the Custom plan Emotional intimacy is OPTIONAL (members may
skip it); Family, Together and Travel together still require it. A Custom member without
it saves, shows, appears in REACH and is matched without errors."""
import json
from unittest import mock

import db
import matching
import vision
import vision_plans
from api_contract import ApiError
from test_segment_efg_routes import RouteTestCase, app_module

FAMILY = [{'key': 'Intimacy', 'stance': ['Emotional']}, {'key': 'Kids', 'stance': None},
          {'key': 'Cohabitate', 'stance': None}, {'key': 'Travel together', 'stance': None}]


class CustomEmotionalRuleTests(RouteTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.make_user('owner'))

    def put(self, template, pillars, **extra):
        return self.client.put('/api/v1/profile/vision/template',
                               json={'schema_version': 2, 'template': template, 'pillars': pillars, **extra})

    def saved(self, uid='owner'):
        row = db.fetch_one(self.conn, 'User', id=uid)
        return json.loads(row['vision_json']), json.loads(row['stats_json'])

    def test_rule_per_plan(self):
        no_emotional = {'Intimacy': ['Physical'], 'Travel together': []}
        for template in ('grow', 'two', 'explore'):
            with self.assertRaises(ApiError):
                vision_plans.validate(no_emotional, template)
        self.assertEqual(vision_plans.validate(no_emotional, 'custom'), no_emotional)
        self.assertEqual(vision_plans.validate({'Kids': []}, 'custom'), {'Kids': []})
        for bad in ({'Intimacy': []}, {'Intimacy': ['Physical']}, {'Intimacy': [], 'Kids': []}):
            with self.assertRaises(ApiError):
                vision_plans.validate(bad, 'custom')
        # A set without Emotional is never one of the three named plans.
        self.assertEqual(vision_plans.plan_for({'Intimacy': ['Physical'], 'Travel together': []}), 'custom')
        self.assertEqual(vision_plans.plan_for({'Intimacy': ['Emotional'], 'Travel together': []}), 'explore')
        self.assertFalse(vision.emotional_required({'vision_template': 'custom'}))
        self.assertTrue(vision.emotional_required({'vision_template': 'grow'}))
        self.assertTrue(vision.emotional_required({}))

    def test_save_and_show_custom_without_emotional(self):
        for pillars in ({'Intimacy': ['Physical'], 'Kids': []}, {'Cohabitate': [], 'Travel together': []}):
            r = self.put('custom', pillars)
            self.assertEqual(r.status_code, 200, r.json)
            goals, stats = self.saved()
            self.assertEqual({g['key'] for g in goals}, set(pillars))
            self.assertEqual(stats['vision_template'], 'custom')
            self.assertEqual(r.json['data']['template_key'], 'custom')
            self.assertEqual(r.json['data']['template_label'], 'Custom together')
        # The three named plans still refuse it.
        for template, pillars in (('explore', {'Intimacy': ['Physical'], 'Travel together': []}),
                                  ('grow', {'Intimacy': ['Physical'], 'Kids': [], 'Cohabitate': [], 'Travel together': []})):
            self.assertEqual(self.put(template, pillars).status_code, 400)
        page = self.client.get('/vision').get_data(as_text=True)
        self.assertIn('Emotional intimacy is optional', page)

    def test_declare_change_can_remove_emotional_on_custom_only(self):
        self.assertEqual(self.put('custom', {'Intimacy': ['Emotional', 'Physical'], 'Kids': []}).status_code, 200)
        with mock.patch('vision.rc_open', return_value=True):
            body = {'pillar': 'Intimacy', 'remove': ['Emotional'], 'disclosed_to_partner': True, 'request_id': 'c1'}
            r = self.client.post('/api/v1/profile/vision/changes', json=body)
            self.assertEqual(r.status_code, 200, r.json)
            self.assertEqual({g['key']: g['stance'] for g in self.saved()[0]}['Intimacy'], ['Physical'])
            r = self.client.post('/api/v1/profile/vision/changes', json={**body, 'remove': ['Physical'], 'request_id': 'c2'})
            self.assertEqual(r.status_code, 200, r.json)
            self.assertNotIn('Intimacy', {g['key'] for g in self.saved()[0]})       # Custom: Intimacy left out
            # On Family it stays required.
            family = {'Intimacy': ['Emotional', 'Physical'], 'Kids': [], 'Cohabitate': [], 'Travel together': []}
            self.assertEqual(self.put('grow', family).status_code, 200)
            r = self.client.post('/api/v1/profile/vision/changes', json={**body, 'request_id': 'c3'})
            self.assertEqual(r.status_code, 400)
            self.assertIn('Emotional intimacy is required', r.json['error']['message'])

    def test_reach_and_matching_work_without_the_pillar(self):
        self.put('custom', {'Cohabitate': [], 'Travel together': []})
        self.make_user('partner')
        for uid, gender, goals in (('owner', 'female', None), ('partner', 'male', FAMILY)):
            row = db.fetch_one(self.conn, 'User', id=uid)
            stats = json.loads(row['stats_json'])
            stats['gender'] = gender
            fields = {'stats_json': json.dumps(stats),
                      'preferences_json': json.dumps({'fixed': {'dealbreakers': []}, 'adjustable': {}})}
            if goals is not None:
                fields['vision_json'] = json.dumps(goals)
            self.conn.execute('UPDATE User SET ' + ','.join(k + '=?' for k in fields) + ' WHERE id=?', (*fields.values(), uid))
        self.conn.commit()
        r = self.client.get('/api/v1/reach')
        self.assertEqual(r.status_code, 200, r.json)
        with app_module.app.test_request_context('/'):
            users = {u['user_id']: u for u in app_module.load_pool()}
            owner, partner = users['owner'], users['partner']
            partner_pool = [u['user_id'] for u in app_module.reach_pool(partner)[0]]
        # Compatibility compares only pillars both chose; Intimacy is only on the partner side.
        self.assertTrue(matching.visions_compatible(owner, partner))
        self.assertTrue(matching.mutual_open(owner, partner))
        self.assertEqual([c['user_id'] for c in matching.eligible_candidates(owner, [owner, partner], set(), set())], ['partner'])
        self.assertIn('owner', partner_pool)                      # counted in the partner's REACH
        # Kept Intimacy as Physical only: no overlap with an Emotional-only partner (unchanged rule).
        physical = {**owner, 'visions': [{'key': 'Intimacy', 'stance': ['Physical']}, {'key': 'Travel together', 'stance': None}]}
        self.assertFalse(matching.visions_compatible(physical, partner))
