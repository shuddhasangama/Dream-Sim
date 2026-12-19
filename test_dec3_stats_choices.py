"""dec3 phone fixes (owner, 3 Dec): Stats choices the app and the server agree on.

* Sign-up "Previous step" > Save refused unchanged answers ("Choose listed budget options; religion and
  ethnicity allow up to two"). An unchanged answer is never refused now; only changed ones are checked,
  each with its own message.
* Budget and cuisine allow multiple answers or Any on its own.
* Religion / ethnicity: one or two listed choices.
* Never married: "Already have children?" is No (and a stale count is cleared), on the server too.
No provider calls.
"""
import json
import os
import uuid
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

import auth_delivery
import db
import onboarding
import stats_edit
import test_week_api
from test_segment_efg_routes import RouteTestCase, app_module

BUDGET = onboarding.STAT_OPTIONS['budget']
RELIGION = onboarding.STAT_OPTIONS['religion']


class TidyTests(unittest.TestCase):
    def test_saved_multi_budget_keeps_all_listed_bands(self):
        self.assertEqual(stats_edit.tidy({'budget': [BUDGET[2], BUDGET[0]]}, onboarding.STAT_OPTIONS)['budget'], [BUDGET[2], BUDGET[0]])
        self.assertEqual(stats_edit.tidy({'budget': ['old band', BUDGET[1]]}, onboarding.STAT_OPTIONS)['budget'], [BUDGET[1]])

    def test_a_listed_band_with_a_comma_stays_whole(self):
        self.assertIn(',', BUDGET[1])
        self.assertEqual(stats_edit.tidy({'budget': BUDGET[1]}, onboarding.STAT_OPTIONS)['budget'], [BUDGET[1]])
        self.assertEqual(onboarding.normalise_stats({'budget': BUDGET[1]})['budget'], [BUDGET[1]])
        self.assertEqual(onboarding.normalise_stats({'cuisine': 'South Indian, Thai'})['cuisine'], ['South Indian', 'Thai'])

    def test_religion_drops_unlisted_and_duplicates_and_keeps_two(self):
        got = stats_edit.tidy({'religion': ['Renamed', RELIGION[0], RELIGION[0], RELIGION[1], RELIGION[2]]}, onboarding.STAT_OPTIONS)
        self.assertEqual(got['religion'], [RELIGION[0], RELIGION[1]])
        self.assertEqual(stats_edit.tidy({'religion': RELIGION[3]}, onboarding.STAT_OPTIONS)['religion'], [RELIGION[3]])
        self.assertNotIn('religion', stats_edit.tidy({'religion': ['Renamed']}, onboarding.STAT_OPTIONS))

    def test_never_married_means_no_children(self):
        got = stats_edit.tidy({'marital_history': 'Never married', 'has_children': 'Yes', 'children_count': 2}, onboarding.STAT_OPTIONS)
        self.assertEqual(got['has_children'], 'No')
        self.assertNotIn('children_count', got)
        self.assertEqual(stats_edit.tidy({'marital_history': 'Divorced', 'has_children': 'Yes'}, onboarding.STAT_OPTIONS)['has_children'], 'Yes')

    def test_messages_name_the_field(self):
        opts = onboarding.STAT_OPTIONS
        self.assertIsNone(stats_edit.check_choice('budget', BUDGET[:2], opts['budget']))
        self.assertEqual(stats_edit.check_choice('religion', RELIGION[:3], opts['religion']), 'Religion: choose up to two.')
        self.assertEqual(stats_edit.check_choice('ethnicity', ['Martian'], opts['ethnicity']), 'Ethnicity: choose a listed option.')
        self.assertIsNone(stats_edit.check_choice('religion', RELIGION[:1], opts['religion']))
        self.assertIsNone(stats_edit.check_choice('budget', [BUDGET[0]], opts['budget']))


class SignupSaveTests(RouteTestCase):
    def setUp(self):
        super().setUp()
        for p in [patch.dict(app_module.app.config, {'AUTH_ENABLED': True}),
                  patch.dict(os.environ, {'SIGNZY_ENV': 'preproduction', 'DHASHU_BILLING_MODE': 'disabled', 'SIGNZY_RECEIPT_ENCRYPTION_KEY': Fernet.generate_key().decode()}),
                  patch.object(auth_delivery, 'configured', return_value=True),
                  patch.object(auth_delivery, 'start', side_effect=lambda *a: 'VE' + uuid.uuid4().hex),
                  patch.object(auth_delivery, 'check', return_value=True)]:
            p.start(); self.addCleanup(p.stop)
        r = self.client.post('/api/v1/auth/signup/request', json={'channel': 'phone', 'destination': '+919000000077'})
        r = self.client.post('/api/v1/auth/verify', json={'challenge_id': r.json['data']['challenge_id'], 'code': '123456'})
        self.uid, self.h = r.json['data']['user_id'], {'Authorization': 'Bearer ' + r.json['data']['access_token']}

    def body(self, **fields):
        return {'age': 30, 'gender': 'female', 'city': 'Bangalore', 'fields': fields,
                'health': {'disclosure': 'undisclosed', 'categories': [], 'note': '', 'consent': False}}

    def put(self, **fields):
        return self.client.put('/api/v1/signup/stats', headers=self.h, json=self.body(**fields))

    def store(self, **stats):
        user = db.fetch_one(self.conn, 'User', id=self.uid)
        current = json.loads(user['stats_json']); current.update(stats)
        user['stats_json'] = json.dumps(current); db.insert_row(self.conn, 'User', user)

    def test_unchanged_old_answers_never_block_save(self):
        self.assertEqual(self.put().status_code, 200)
        # Saved earlier under an older option list / shape: two budgets, a renamed religion, a comma string.
        self.store(budget=[BUDGET[1], BUDGET[2]], religion=['Renamed faith', RELIGION[0]], ethnicity='Indian')
        state = self.client.get('/api/v1/signup/state/lite', headers=self.h).json['data']['values']
        self.assertEqual(state['budget'], BUDGET[1:3])
        self.assertEqual(state['religion'], [RELIGION[0]])        # the renamed one is gone
        self.assertEqual(state['ethnicity'], ['Indian'])
        # The app sends the whole form back as it was shown, plus one real change: it saves.
        r = self.put(budget=state['budget'], religion=state['religion'], ethnicity=state['ethnicity'], smoking='Never')
        self.assertEqual(r.status_code, 200, r.json)
        stored = json.loads(db.fetch_one(self.conn, 'User', id=self.uid)['stats_json'])
        self.assertEqual(stored['budget'], BUDGET[1:3])
        self.assertEqual(stored['religion'], [RELIGION[0]])
        # And the raw stored shape sent back unchanged is also accepted (kept tidy).
        self.store(budget=[BUDGET[1], BUDGET[2]])
        self.assertEqual(self.put(budget=[BUDGET[1], BUDGET[2]]).status_code, 200)
        self.assertEqual(json.loads(db.fetch_one(self.conn, 'User', id=self.uid)['stats_json'])['budget'], BUDGET[1:3])

    def test_changed_answers_are_checked_with_their_own_message(self):
        self.assertEqual(self.put(budget=BUDGET[:2], cuisine=['Thai','Italian']).status_code, 200)
        result = self.put(budget=['Any'], cuisine=['Any'], employment_category='Freelancer')
        self.assertEqual(result.status_code, 200)
        data = result.json['data']
        self.assertNotIn('Freelancer', data['options']['fields']['employment_category'])
        self.assertEqual(data['values']['employment_category'], 'Self-employed')
        for key in ('budget', 'cuisine'):
            self.assertEqual(data['values'][key], ['Any'])
            self.assertIn('Any', data['options']['fields'][key])
        self.assertEqual(self.put(cuisine=['Thai','Any']).status_code, 400)
        r = self.put(budget=['Any', BUDGET[0]])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json['error']['message'], 'Food budget per person: choose Any on its own.')
        r = self.put(religion=RELIGION[:3], budget=['nope'])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json['error']['message'], 'Food budget per person: choose a listed option; Religion: choose up to two.')
        self.assertEqual(self.put(religion=RELIGION[:2], budget=[BUDGET[3]]).status_code, 200)
        self.assertEqual(self.put(religion=RELIGION[:1], budget=BUDGET[3]).status_code, 200)   # a plain string is one choice

    def test_never_married_saves_no_children(self):
        r = self.put(marital_history='Never married', has_children='Yes')
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(r.json['data']['values']['has_children'], 'No')


class ProfileStatsTests(test_week_api.WeekApiTests):
    """Home's Stats editor (PATCH /api/v1/profile/stats) and the date-preferences sheet, as member 'owner'."""
    locals().update({name: None for name in dir(test_week_api.WeekApiTests) if name.startswith('test_')})

    def _stats(self):
        return json.loads(db.fetch_one(self.conn, 'User', id='owner')['stats_json'])

    def _set(self, **values):
        stats = self._stats(); stats.update(values)
        self.conn.execute('UPDATE User SET stats_json=? WHERE id=?', (json.dumps(stats), 'owner')); self.conn.commit()

    def patch_stats(self, fields):
        return self.request('/profile/stats', method='PATCH', body={'fields': fields})

    def test_multiple_budgets_and_never_married_on_the_server(self):
        r = self.patch_stats({'budget': BUDGET[:2]})
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(self._stats()['budget'], BUDGET[:2])
        self.assertEqual(self.patch_stats({'budget':['Any',BUDGET[0]]}).status_code, 400)
        self.assertEqual(self.patch_stats({'cuisine':['Any','Italian']}).status_code, 400)
        self.assertEqual(self.patch_stats({'budget':['Any'],'cuisine':['Any']}).status_code, 200)
        self.assertEqual(self._stats()['cuisine'], ['Any'])
        self.assertEqual(self.patch_stats({'budget': [BUDGET[0]]}).status_code, 200)
        self.assertEqual(self._stats()['budget'], [BUDGET[0]])
        self._set(marital_history='Divorced', has_children='Yes', children_count=2)
        r = self.patch_stats({'marital_history': 'Never married'})
        self.assertEqual(r.status_code, 200, r.json)
        stats = self._stats()
        self.assertEqual(stats['has_children'], 'No')
        self.assertNotIn('children_count', stats)
        rows = {row['key']: row['value'] for row in self.request('/profile/stats').json['data']['rows']}
        self.assertEqual(rows['has_children'], 'No')

    def test_a_saved_multi_budget_survives_an_unrelated_save(self):
        self._set(budget=[BUDGET[2], BUDGET[1]], religion=['Renamed faith', RELIGION[1]])
        rows = {row['key']: row['value'] for row in self.request('/profile/stats').json['data']['rows']}
        self.assertEqual(rows['budget'], [BUDGET[2], BUDGET[1]])
        self.assertEqual(rows['religion'], [RELIGION[1]])
        self.assertEqual(self.patch_stats({'smoking': 'Never'}).status_code, 200)
        self.assertEqual(self._stats()['budget'], [BUDGET[2], BUDGET[1]])
        # Sending the shown (unchanged) values back is never refused.
        self.assertEqual(self.patch_stats({'budget': [BUDGET[2], BUDGET[1]], 'religion': [RELIGION[1]]}).status_code, 200)

    def test_multiple_budgets_on_the_date_preferences_sheet(self):
        self._set(budget=[BUDGET[0], BUDGET[1]])
        self.assertEqual(self.request('/profile/date-preferences').json['data']['values']['budget'], BUDGET[:2])
        r = self.request('/profile/date-preferences', method='PUT', body={'budget': BUDGET[:2]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json['data']['values']['budget'], BUDGET[:2])
        for key in ('budget','cuisine'):
            r = self.request('/profile/date-preferences', method='PUT', body={key:['Any']})
            self.assertEqual(r.json['data']['values'][key], ['Any'])
            self.assertNotIn(key, r.json['data']['missing'])
        r = self.request('/profile/date-preferences', method='PUT', body={'budget': [BUDGET[1]]})
        self.assertEqual(r.json['data']['values']['budget'], [BUDGET[1]])


if __name__ == '__main__':
    unittest.main()
