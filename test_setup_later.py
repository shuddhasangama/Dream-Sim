"""bug-setup (Dec): optional sign-up details left with "Set up later" are offered back on Home.

GET /api/v1/journey/status carries setup_later.date_preferences (the member's own missing date
preferences, as labels) while any are missing, and drops it once they are saved. The app shows one
gentle card ("Finish your date preferences": Set them now / Not now); it never blocks anything."""
import json
import unittest

import db
import test_evolution_api


class SetupLaterTests(unittest.TestCase):
    def setUp(self):
        self.f = test_evolution_api.EvolutionApiTests('test_marriage_preset_owned_atomic_and_retry_safe')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.conn = self.f.conn

    def stats(self, **changes):
        row = dict(db.fetch_one(self.conn, 'User', id='owner'))
        stats = json.loads(row['stats_json'])
        for key, value in changes.items():
            if value is None:
                stats.pop(key, None)
            else:
                stats[key] = value
        row.update(stats_json=json.dumps(stats), journey_state='dating')
        db.insert_row(self.conn, 'User', row)
        self.conn.commit()

    def test_missing_date_preferences_are_offered_back_then_disappear_once_saved(self):
        self.stats(neighbourhoods=None, diet=None, cuisine=None, budget=None)
        later = self.f.request('/journey/status').json['data'].get('setup_later')
        self.assertTrue(later and later['date_preferences'])
        self.assertIn('Diet', later['date_preferences'])
        self.assertTrue(all(isinstance(label, str) for label in later['date_preferences']))   # labels only, no values
        import date_preferences
        city = json.loads(db.fetch_one(self.conn, 'User', id='owner')['stats_json']).get('city')
        opts = date_preferences.options(city)
        first = lambda c: next((c[k] for k in ('key', 'slug', 'id', 'value', 'name') if isinstance(c, dict) and k in c), c)
        self.stats(neighbourhoods=[first(opts['neighbourhoods'][0])] if opts['neighbourhoods'] else None,
                   diet=opts['diet'][0], cuisine=[opts['cuisine'][0]], budget=[opts['budget'][0]])
        self.assertEqual(date_preferences.missing(json.loads(db.fetch_one(self.conn, 'User', id='owner')['stats_json'])), [])
        self.assertNotIn('setup_later', self.f.request('/journey/status').json['data'])


if __name__ == '__main__':
    unittest.main()
