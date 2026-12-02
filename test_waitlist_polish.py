"""waitlist-polish (owner, 2 Dec 12:14): Admin › Waitlist invites.

One card per person whatever each registration's status (same name + email, case/spacing ignored),
the most advanced status shown, nothing deleted; invite state on the card; a new link cancels the old
one (audited); Cancel invite (owner, audited); test-entry invites flagged; invites made with a wrong
address flagged. No SMS is ever sent (MSG91 is off in these tests)."""
import json
import os
import time
from unittest.mock import patch

import db
import waitlist_invites
import waitlist_service
import test_admin_fixes
from test_admin_fixes import ENTRY

_Wait = type('_Wait', (test_admin_fixes.WaitlistTests,),
             {k: None for k in dir(test_admin_fixes.WaitlistTests) if k.startswith('test_')})


class WaitlistPolishTests(_Wait):
    def report(self):
        r = self.client.get('/api/reports/waitlist')
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def raw_entry(self, row_id, status, created, **change):
        payload = waitlist_service.cipher().encrypt(json.dumps(dict(ENTRY, **change)).encode()).decode()
        db.insert_row(self.conn, 'WaitlistEntry', {'id': row_id, 'contact_hash': 'hash-' + row_id, 'market_id': 'IN-BLR', 'status': status,
                                                   'contact_verified': 0, 'protected_data': payload, 'created_at': created})
        self.conn.commit()

    def audits(self):
        return [r['action'] for r in self.conn.execute('SELECT action FROM "AdminAudit" WHERE section = ?', ('waitlist',)).fetchall()]

    def test_same_person_merges_across_statuses_most_advanced_shows(self):
        first = self.add()
        self.login()
        made = self.client.post('/api/waitlist/invites', json={'entry_id': first}, headers=self.headers()).get_json()
        # The same person registers again later: different case, spacing and a zero-width space.
        self.raw_entry('again', 'waiting', '2099-01-01T00:00:00+00:00', name='  ASHA ​ RAO ', email=' Asha.Rao@Example.COM ')
        people = [e for e in self.report()['entries'] if not e['test_entry']]
        self.assertEqual(len(people), 1)
        person = people[0]
        self.assertEqual((person['status'], person['registrations']), ('invited', 2))
        self.assertEqual(person['entry_id'], first)                              # the invited registration leads
        self.assertEqual(person['invite']['invite_id'], made['invite_id'])
        self.assertEqual(person['invite']['status'], 'pending')
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM "WaitlistEntry"').fetchone()[0], 2)   # nothing deleted

    def test_joined_person_shows_joined_and_no_invite(self):
        first = self.add()
        self.login()
        made = self.client.post('/api/waitlist/invites', json={'entry_id': first}, headers=self.headers()).get_json()
        self.raw_entry('later', 'waiting', '2099-01-01T00:00:00+00:00')             # a second registration, still waiting
        db.insert_row(self.conn, 'User', {'id': 'joined1', 'journey_state': 'onboarding', 'bgv_status': 'declared', 'stats_json': '{}'}); self.conn.commit()
        waitlist_invites.redeem(self.conn, made['code'], 'joined1')
        person = next(e for e in self.report()['entries'] if not e['test_entry'])
        self.assertEqual((person['status'], person['invite'], person['registrations']), ('joined', None, 2))
        self.assertTrue(person['joined_at'])

    def test_new_link_cancels_the_old_one_and_is_audited(self):
        entry = self.add(); self.login()
        old = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers()).get_json()
        new = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers()).get_json()
        self.assertEqual(new['replaced'], 1)
        statuses = {i['invite_id']: i['status'] for i in self.report()['invites']}
        self.assertEqual((statuses[old['invite_id']], statuses[new['invite_id']]), ('revoked', 'pending'))
        self.assertIn('waitlist_invite_replaced', self.audits())
        from api_contract import ApiError
        with self.assertRaises(ApiError):
            waitlist_invites.check(self.conn, old['code'])                        # the old code no longer works
        self.assertTrue(waitlist_invites.check(self.conn, new['code'])['valid'])

    def test_cancel_invite_owner_only_audited_and_person_back_to_waiting(self):
        entry = self.add(); self.login()
        made = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers()).get_json()
        self.assertEqual(self.client.post('/api/waitlist/invites/cancel', json={'invite_id': made['invite_id']}, headers={'Origin': 'http://localhost'}).status_code, 403)  # CSRF
        self.assertEqual(self.client.post('/api/waitlist/invites/cancel', json={'invite_id': 'nope'}, headers=self.headers()).status_code, 404)
        self.assertEqual(self.client.post('/api/waitlist/invites/cancel', json={'invite_id': 1}, headers=self.headers()).status_code, 400)
        r = self.client.post('/api/waitlist/invites/cancel', json={'invite_id': made['invite_id']}, headers=self.headers())
        self.assertEqual(r.status_code, 200, r.get_json())
        report = self.report()
        self.assertEqual(report['invites'][0]['status'], 'revoked')
        self.assertEqual((report['entries'][0]['status'], report['entries'][0]['invite']), ('waiting', None))
        self.assertIn('waitlist_invite_cancelled', self.audits())
        self.assertEqual(self.client.post('/api/waitlist/invites/cancel', json={'invite_id': made['invite_id']}, headers=self.headers()).status_code, 400)  # never twice
        self.conn.execute('UPDATE "AdminIdentity" SET role = ?', ('support',)); self.conn.commit()
        self.assertEqual(self.client.post('/api/waitlist/invites/cancel', json={'invite_id': made['invite_id']}, headers=self.headers()).status_code, 403)

    def test_mark_sent_per_row_owner_and_audited(self):
        entry = self.add(); self.login()
        made = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers()).get_json()
        r = self.client.post('/api/waitlist/invites/sent', json={'invite_id': made['invite_id']}, headers=self.headers())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.report()['entries'][0]['invite']['status'], 'sent')
        self.assertIn('waitlist_invite_marked_sent', self.audits())

    def test_test_entry_invites_are_flagged(self):
        self.add()
        smoke = self.add(email='smoke@example.invalid', name='Deploy Smoke', source='deployment-smoke-test')
        self.login()
        self.client.post('/api/waitlist/invites', json={'entry_id': smoke}, headers=self.headers())
        invites = self.report()['invites']
        self.assertEqual([i['test_entry'] for i in invites], [True])

    def test_wrong_address_flag_for_links_made_before_the_public_address(self):
        entry = self.add(); self.login()
        deployed = {'RAILWAY_ENVIRONMENT': 'production'}
        with patch.dict(os.environ, {**deployed, 'AUTH_PUBLIC_ORIGIN': ''}):
            old = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers()).get_json()
            self.assertTrue(self.report()['invites'][0]['wrong_address'])        # no real address yet: flagged
        # Backdate the old invite (it was made before the address was set), then set the address.
        self.conn.execute('UPDATE "WaitlistInvite" SET created_at = ? WHERE id = ?', (int(time.time()) - 3600, old['invite_id'])); self.conn.commit()
        with patch.dict(os.environ, {**deployed, 'AUTH_PUBLIC_ORIGIN': 'https://app.example.org'}):
            report = self.report()                                                # first sight of a real address is recorded
            self.assertTrue(report['invites'][0]['wrong_address'])
            self.assertTrue(report['entries'][0]['invite']['wrong_address'])
            new = self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers()).get_json()
            report = self.report()
            fresh = next(i for i in report['invites'] if i['invite_id'] == new['invite_id'])
            self.assertFalse(fresh['wrong_address'])
            self.assertFalse(report['entries'][0]['invite']['wrong_address'])
        # The code and link are never stored.
        dump = json.dumps([dict(r) for r in self.conn.execute('SELECT * FROM "WaitlistAudit"').fetchall()])
        self.assertNotIn(new['code'].replace('-', ''), dump); self.assertNotIn('/invite/', dump)

    def test_local_admin_never_flags_a_wrong_address(self):
        entry = self.add(); self.login()
        self.client.post('/api/waitlist/invites', json={'entry_id': entry}, headers=self.headers())
        self.assertFalse(self.report()['invites'][0]['wrong_address'])

    def test_person_key_ignores_case_spacing_and_invisible_characters(self):
        a = waitlist_invites.person_key({'name': 'Shekhar', 'email': 'shekhar@gmail.com'}, 'a')
        for name, email in (('  SHEKHAR ', 'Shekhar@Gmail.com '), ('Shek​har', 'shekhar@gmail.com'), ('Shekhar', ' shekhar @gmail.com')):
            self.assertEqual(waitlist_invites.person_key({'name': name, 'email': email}, 'b'), a, (name, email))
        self.assertNotEqual(waitlist_invites.person_key({'name': 'Shekhar K', 'email': 'shekhar@gmail.com'}, 'c'), a)
        self.assertEqual(waitlist_invites.person_key({'name': 'X'}, 'row9'), ('row', 'row9'))
