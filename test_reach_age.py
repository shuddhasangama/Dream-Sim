"""bug-age (Dec): REACH said "add your age" although the member's age was filled.

Root cause: whether a REACH filter exists was stored in preferences_json apart from the Stats it
depends on, and only two save paths (sign-up Stats, the profile editor) opened it. The age
DigiLocker confirms (verified_identity.apply), and any other writer, left the filter "locked".
Now the member's own Stats are the one source: generate_users.from_user_row opens a filter on
every read whenever its stat is filled. Nationality and education had the same mismatch."""
import json

import db
import matching
import verified_identity
from test_segment_efg_routes import RouteTestCase, app_module


def user_row(uid, stats, preferences):
    row = app_module.onboarding.build_user_row(user_id=uid, city='Bangalore', gender='female', stats={'age': 30, **stats},
                                               visions=[], activities={})
    if 'age' not in stats:   # a member with no age at all (build_user_row itself needs one)
        stored = json.loads(row['stats_json'])
        stored.pop('age', None)
        stored.pop('age_band', None)
        row['stats_json'] = json.dumps(stored)
    row.update(journey_state='dating', bgv_status='verified', preferences_json=json.dumps(preferences))
    return row


ONLY_DISTANCE = {'fixed': {'dealbreakers': []}, 'adjustable': {'distance_km': [0, 30]}}   # a new self sign-up


class ReachAgeTests(RouteTestCase):
    def locked(self, uid):
        with app_module.app.test_request_context('/'):
            user = app_module.load_user(uid)
            return {entry['lever']: entry for entry in app_module.locked_lever_view(user)}, user

    def test_age_filled_any_way_never_asks_for_age(self):
        # 1) written straight into Stats (an import or an older save path); filters never touched
        db.insert_row(self.conn, 'User', user_row('direct', {'age': 31, 'nationality': 'IN', 'education': "Master's"}, ONLY_DISTANCE))
        # 2) confirmed by DigiLocker: verified_identity.apply sets the age
        db.insert_row(self.conn, 'User', user_row('digilocker', {'signup_version': 3}, ONLY_DISTANCE))
        self.conn.commit()
        with app_module.app.test_request_context('/'):
            verified_identity.apply(app_module.get_db(), 'digilocker', 'sess-1', {'age': 29}, 'preproduction')
            app_module.get_db().commit()
        # 3) through the sign-up Stats save (already opened the filter before this fix)
        prefs = matching.unlock_levers_for(ONLY_DISTANCE, {'age': 33})
        db.insert_row(self.conn, 'User', user_row('signup', {'age': 33}, prefs))
        self.conn.commit()
        for uid, age in (('direct', 31), ('digilocker', 29), ('signup', 33)):
            with self.subTest(uid=uid):
                locked, user = self.locked(uid)
                self.assertNotIn('age', locked)
                self.assertEqual(user['preferences']['adjustable']['age'], [age - 6, age + 6])
        stored = json.loads(db.fetch_one(self.conn, 'User', id='digilocker')['preferences_json'])
        self.assertEqual(stored['adjustable']['age'], [23, 35])       # the stored row is kept in step too

    def test_age_truly_missing_shows_the_message_and_the_field_to_open(self):
        db.insert_row(self.conn, 'User', user_row('no_age', {}, ONLY_DISTANCE))
        self.conn.commit()
        locked, _ = self.locked('no_age')
        self.assertEqual((locked['age']['needs'], locked['age']['stat']), ('your age', 'age'))

    def test_other_filters_follow_their_stats_and_open_without_excluding_anyone(self):
        db.insert_row(self.conn, 'User', user_row('filled', {'age': 30, 'height_cm': 170, 'nationality': 'IN', 'education': "Bachelor's"}, ONLY_DISTANCE))
        db.insert_row(self.conn, 'User', user_row('empty', {'age': 30}, ONLY_DISTANCE))
        self.conn.commit()
        locked, user = self.locked('filled')
        for lever in ('age', 'height_cm', 'nationality', 'education'):
            self.assertNotIn(lever, locked, lever)
        adjustable = user['preferences']['adjustable']
        self.assertEqual(adjustable['nationality'], ['IN', 'NRI', 'Any'])           # widest tier: nobody newly excluded
        self.assertEqual(adjustable['education'], matching.EDUCATION_OPTIONS[-1])
        locked, _ = self.locked('empty')
        self.assertEqual({k: v['stat'] for k, v in locked.items() if k in ('height_cm', 'nationality', 'education')},
                         {'height_cm': 'height_cm', 'nationality': 'nationality', 'education': 'education'})

    def test_a_range_the_member_set_is_never_changed(self):
        mine = {'fixed': {'dealbreakers': []}, 'adjustable': {'distance_km': [0, 30], 'age': [25, 40], 'nationality': ['IN']}}
        db.insert_row(self.conn, 'User', user_row('chosen', {'age': 31, 'nationality': 'IN'}, mine))
        self.conn.commit()
        _, user = self.locked('chosen')
        self.assertEqual(user['preferences']['adjustable']['age'], [25, 40])
        self.assertEqual(user['preferences']['adjustable']['nationality'], ['IN'])

    def test_web_fix_link_opens_the_stats_field(self):
        db.insert_row(self.conn, 'User', user_row('owner', {}, ONLY_DISTANCE))
        self.conn.commit()
        self.login('owner')
        page = self.client.get('/reach').get_data(as_text=True)
        self.assertIn('/stats#field-age', page)
        stats = self.client.get('/stats').get_data(as_text=True)
        self.assertIn('id="field-age"', stats)
