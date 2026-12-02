"""bgv-results "Funnel fix" (owner, Admin > Overview, 2 Dec 12:03): the sign-up funnel showed later
steps larger than earlier ones (DigiLocker 2 > Paid 1), "--1", "-0" and "-100%".

Rule now: the funnel is CUMULATIVE. A member counts at a step when the furthest step they reached is
that step or a later one, so every step is <= the step before and a drop-off is never negative.
Chemistry was recorded only from 2 Dec: a member before then who reached a later step counts as having
passed it; one who stopped at Stats is "unknown", shown apart and never counted as a drop. Clicking a
step opens the members stuck before it (furthest step = the step before), consistent with the counts.
"""
import uuid

import db
from admin_dashboard import features
from test_admin_features import NOW, _Base, member, paid

FULL = {'vision_schema_version': 2, 'signup_stats_saved': True, 'chemistry_saved_at': NOW - 100}
OLD = features.CHEMISTRY_SINCE - 60 * 86400                     # joined before Chemistry was recorded, > 30 days ago


def digilocker(conn, uid):
    conn.execute('INSERT INTO "DigiLockerSession" (id,user_id,environment,state,consent_version,created_at,updated_at,expires_at,attempts) VALUES (?,?,?,?,?,?,?,?,?)',
                 (uuid.uuid4().hex, uid, 'preproduction', 'complete', 'v3', '2026-12-01', '2026-12-01', '2026-12-01', 1))


def face(conn, uid):
    conn.execute('''INSERT INTO "LivenessSession" (id,flow_id,state,digilocker_session_id,next_fetch_at,consent_version,consent_at,created_at,updated_at,capture_until,expires_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)''', (uid, uuid.uuid4().hex, 'matched', 'dl', 'x', 'v1', 'x', 'x', 'x', 'x', 'x'))


class CumulativeFunnelTests(_Base):
    """The owner's live shape: 5 sign-ups, one did DigiLocker before the payment step existed,
    Chemistry unknown for members who joined before 2 Dec."""

    def setUp(self):
        super().setUp()
        self.conn.execute('DELETE FROM "Account"'); self.conn.execute('DELETE FROM "User"')
        member(self.conn, 'su_a', {}, created=OLD)                                                      # signed up only
        member(self.conn, 'su_b', {'vision_schema_version': 2}, created=OLD)                            # vision
        member(self.conn, 'su_c', {'vision_schema_version': 2, 'signup_stats_saved': True}, created=OLD)   # stats, chemistry unknown
        member(self.conn, 'su_d', {'vision_schema_version': 2, 'signup_stats_saved': True}, created=OLD)   # chemistry unknown but DigiLocker + face (no payment)
        digilocker(self.conn, 'su_d'); face(self.conn, 'su_d')
        member(self.conn, 'su_e', FULL); paid(self.conn, 'su_e'); digilocker(self.conn, 'su_e'); face(self.conn, 'su_e')
        member(self.conn, 'test_synthetic', FULL, bgv='verified')                                       # test account
        member(self.conn, 'su_mysore', {'city': 'Mysore', 'vision_schema_version': 2}, created=NOW - 40 * 86400)
        self.conn.commit()
        self.login()

    def funnel(self, **q):
        r = self.client.get('/api/funnel', query_string=q)
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def test_every_step_is_at_most_the_step_before_and_no_drop_is_negative(self):
        for q in ({}, {'tests': '1'}, {'city': 'Bangalore'}, {'city': 'Mysore'}, {'days': '30'}):
            data = self.funnel(**q)
            previous = None
            for s in data['steps']:
                if previous is not None:
                    self.assertLessEqual(s['count'], previous, (q, s))
                    self.assertGreaterEqual(s['drop'], 0, (q, s))
                    self.assertTrue(s['drop_pct'] is None or 0 <= s['drop_pct'] <= 100, (q, s))
                previous = s['count']

    def test_counts_follow_the_furthest_step_reached(self):
        data = self.funnel()
        counts = {s['key']: s['count'] for s in data['steps']}
        # su_d reached DigiLocker + face without a payment: it counts as having passed Paid and Chemistry.
        self.assertEqual(counts, {'signed_up': 6, 'vision': 5, 'stats': 3, 'chemistry': 2, 'paid': 2, 'digilocker': 2, 'face': 2, 'verified': 0})
        self.assertEqual(data['chemistry_unknown'], 1)                                   # su_c only: stopped at Stats before 2 Dec
        chem = next(s for s in data['steps'] if s['key'] == 'chemistry')
        self.assertEqual((chem['drop'], chem['unknown']), (0, 1))                        # su_c is unknown, not a drop
        self.assertEqual(chem['drop_pct'], 0.0)

    def test_percentages_conversion_and_biggest_drop(self):
        steps = {s['key']: s for s in self.funnel()['steps']}
        self.assertEqual((steps['vision']['drop'], steps['vision']['drop_pct']), (1, 16.7))
        self.assertEqual((steps['stats']['drop'], steps['stats']['drop_pct']), (2, 40.0))
        self.assertEqual(steps['paid']['drop'], 0)
        self.assertEqual(steps['paid']['drop_pct'], 0.0)
        self.assertEqual(steps['verified']['drop_pct'], 100.0)
        self.assertEqual(steps['signed_up']['conversion_pct'], 100.0)
        self.assertEqual(steps['digilocker']['conversion_pct'], 33.3)
        biggest = [k for k, s in steps.items() if s['biggest_drop']]
        self.assertEqual(biggest, ['verified'])                                        # 2 left (100%); Stats also lost 2 but only 40%

    def test_stuck_lists_match_the_counts(self):
        steps = self.funnel()['steps']
        for previous, s in zip(steps, steps[1:]):
            r = self.client.get('/api/reports/users', query_string={'filter': 'stuck:' + s['key']})
            self.assertEqual(r.status_code, 200)
            ids = {row['user_id'] for row in r.get_json()['rows']} - {'test_synthetic'}
            self.assertEqual(len(ids), s['drop'] + s.get('unknown', 0), s['key'])
        r = self.client.get('/api/reports/users', query_string={'filter': 'stuck:paid'})
        self.assertNotIn('su_d', {row['user_id'] for row in r.get_json()['rows']})     # passed Paid by reaching DigiLocker
        r = self.client.get('/api/reports/users', query_string={'filter': 'stuck:verified'})
        self.assertEqual({row['user_id'] for row in r.get_json()['rows']}, {'su_d', 'su_e'})

    def test_filters_and_test_accounts(self):
        self.assertEqual(self.funnel(tests='1')['steps'][0]['count'], 7)
        self.assertEqual(self.funnel(city='Mysore')['steps'][0]['count'], 1)
        self.assertEqual(self.funnel(days='30')['steps'][0]['count'], 1)                # only su_e joined in the last 30 days
        self.assertEqual(self.funnel(city='Nowhere')['steps'][0]['count'], 0)
        for s in self.funnel(city='Nowhere')['steps']:
            self.assertIsNone(s['drop_pct'] if s['key'] != 'signed_up' else None)
            self.assertFalse(s['biggest_drop'])

    def test_rule_is_stated(self):
        self.assertIn('furthest step', self.funnel()['rule'])
