"""Regression checks for bounded member lookups and their supporting indexes."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet

import auth
import billing_service
import clock
import db
import discovery
import member_password
import reach_access
import week_service
from test_segment_efg_routes import app_module


class BoundedLookupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        env = patch.dict(os.environ, {'DATABASE_URL': '', 'DHASHU_BILLING_MODE': 'sandbox'})
        env.start()
        self.addCleanup(env.stop)
        self.conn = db.get_connection(Path(temporary.name) / 'lookups.db')
        self.addCleanup(self.conn.close)
        db.init_db(self.conn)

    def traced(self, action):
        statements = []
        self.conn.set_trace_callback(statements.append)
        try:
            result = action()
        finally:
            self.conn.set_trace_callback(None)
        return result, statements

    def assert_bounded(self, statements, table):
        selects = [s.upper() for s in statements if 'SELECT' in s.upper()
                   and (f'FROM "{table}"'.upper() in s.upper() or f'FROM {table}'.upper() in s.upper())]
        self.assertTrue(selects, statements)
        self.assertTrue(all(' WHERE ' in s for s in selects), selects)

    def test_phone_lookup_accepts_legacy_and_canonical_storage_without_table_scan(self):
        for uid, phone in [('legacy', '919876543210'), ('canonical', '+919876543211')]:
            db.insert_row(self.conn, 'User', {'id': uid, 'journey_state': 'dating', 'bgv_status': 'verified'})
            db.insert_row(self.conn, 'Account', {'id': uid, 'user_id': uid, 'phone': phone,
                          'auth_enabled': 1, 'verified_phone': 1, 'created_at': 'test'})
        for phone, expected in [('+919876543210', 'legacy'), ('+919876543211', 'canonical')]:
            with self.subTest(phone=phone):
                matches, statements = self.traced(lambda: auth.accounts_for_phone(self.conn, phone))
                self.assertEqual([row['user_id'] for row in matches], [expected])
                self.assert_bounded(statements, 'Account')
                account, statements = self.traced(lambda: member_password.account_for(self.conn, phone))
                self.assertEqual(account['user_id'], expected)
                self.assert_bounded(statements, 'Account')

    def test_phone_lookup_accepts_encrypted_storage_and_rejects_bad_input(self):
        keys = {'DHASHU_DATA_ENCRYPTION_KEY': Fernet.generate_key().decode(),
                'DHASHU_BLIND_INDEX_KEY': 'b' * 40, 'DHASHU_FIELD_ENCRYPTION': '1'}
        with patch.dict(os.environ, keys):
            db.insert_row(self.conn, 'User', {'id': 'encrypted', 'journey_state': 'dating', 'bgv_status': 'verified'})
            db.insert_row(self.conn, 'Account', {'id': 'encrypted', 'user_id': 'encrypted',
                          'phone': '+919876543212', 'auth_enabled': 1, 'verified_phone': 1,
                          'created_at': 'test'})
            matches, statements = self.traced(lambda: auth.accounts_for_phone(self.conn, '+919876543212'))
            self.assertEqual([row['user_id'] for row in matches], ['encrypted'])
            self.assert_bounded(statements, 'Account')
            for invalid in (None, '', 'https://evil.example', '//evil.example', 'x' * 300):
                with self.subTest(invalid=invalid):
                    self.assertEqual(auth.accounts_for_phone(self.conn, invalid), [])

    def test_active_lockin_uses_member_predicate(self):
        for uid in ('first', 'second', 'other'):
            db.insert_row(self.conn, 'User', {'id': uid, 'journey_state': 'dating', 'bgv_status': 'verified'})
        db.insert_row(self.conn, 'LockIn', {'id': 'pair', 'user_a': 'first', 'user_b': 'second',
                                           'week': 1, 'created_at': 'test'})
        for uid, expected in [('first', 'pair'), ('second', 'pair'), ('other', None)]:
            with self.subTest(uid=uid):
                row, statements = self.traced(lambda: week_service.active_for(self.conn, uid))
                self.assertEqual(row['id'] if row else None, expected)
                self.assert_bounded(statements, 'LockIn')
                self.assertTrue(any('USER_A' in s.upper() and 'USER_B' in s.upper() for s in statements))

    def test_web_pair_and_identifier_queries_are_bounded(self):
        with patch.object(app_module, 'get_db', return_value=self.conn):
            met, statements = self.traced(lambda: app_module._have_met('a', 'b'))
            self.assertFalse(met)
            self.assert_bounded(statements, 'LockIn')
            active, statements = self.traced(lambda: app_module._my_active_lockin('a'))
            self.assertIsNone(active)
            self.assert_bounded(statements, 'LockIn')
            clash, statements = self.traced(lambda: app_module._identifier_clash('new@example.test', '919876543210'))
            self.assertIsNone(clash)
            self.assert_bounded(statements, 'Account')

    def test_reach_and_discovery_pair_checks_are_bounded(self):
        user = {'user_id': 'first', 'journey_state': 'dating'}
        state, statements = self.traced(lambda: reach_access.state(
            self.conn, user, clock.SimulationClock.at(1, 'Mon', 12)))
        self.assertFalse(state['locked'])
        self.assert_bounded(statements, 'LockIn')
        excluded, statements = self.traced(lambda: discovery.excluded(self.conn, 'first', 'second'))
        self.assertFalse(excluded)
        self.assert_bounded(statements, 'LockIn')

    def test_billing_scope_is_filtered_in_sql(self):
        result, statements = self.traced(lambda: billing_service.entitled(self.conn, 'a', 'guru', 'a'))
        self.assertFalse(result)
        self.assertTrue(any('SCOPE_ID' in s.upper() and ' WHERE ' in s.upper()
                            for s in statements if 'BillingEntitlement' in s))

    def test_postgres_schema_has_the_requested_indexes(self):
        schema = Path(__file__).with_name('schema_postgres.sql').read_text()
        for definition in (
            '"Account" (phone)', '"LockIn" (user_a)', '"LockIn" (user_b)',
            '"LockIn" (status)', '"Couple" (partner_a_id)', '"Couple" (partner_b_id)',
            '"DatePlan" (lockin_id)', '"BgvRequest" (user_id)',
            '"Match" (candidate_id, week)',
            '"BillingEntitlement" (user_id, product, mode, scope_id)',
        ):
            with self.subTest(definition=definition):
                self.assertTrue(any(definition in line for line in schema.splitlines()
                                    if line.startswith('CREATE INDEX')))


    # adithya-merge, found in review ------------------------------------------------------------
    def test_encrypted_phone_without_blind_index_is_still_found(self):
        # A phone sealed before DHASHU_BLIND_INDEX_KEY existed has no phone_index. The indexed lookup
        # alone would miss it, and OTP sign-in could then create a second account for that number.
        keys = {'DHASHU_DATA_ENCRYPTION_KEY': Fernet.generate_key().decode(), 'DHASHU_FIELD_ENCRYPTION': '1'}
        with patch.dict(os.environ, keys):
            os.environ.pop('DHASHU_BLIND_INDEX_KEY', None)
            db.insert_row(self.conn, 'User', {'id': 'sealed', 'journey_state': 'dating', 'bgv_status': 'verified'})
            db.insert_row(self.conn, 'Account', {'id': 'sealed', 'user_id': 'sealed', 'phone': '+919876543213',
                          'auth_enabled': 1, 'verified_phone': 1, 'created_at': 'test'})
            row = self.conn.execute('SELECT phone, phone_index FROM "Account" WHERE id=?', ('sealed',)).fetchone()
            self.assertTrue(row['phone'].startswith('enc1:'))
            self.assertIsNone(row['phone_index'])
            self.assertEqual([r['user_id'] for r in auth.accounts_for_phone(self.conn, '+919876543213')], ['sealed'])
            self.assertEqual(auth.accounts_for_phone(self.conn, '+919876543219'), [])

    def test_signup_duplicate_check_matches_a_stored_plus_form(self):
        db.insert_row(self.conn, 'User', {'id': 'taken', 'journey_state': 'dating', 'bgv_status': 'verified'})
        db.insert_row(self.conn, 'Account', {'id': 'taken', 'user_id': 'taken', 'phone': '+919876543214',
                      'auth_enabled': 1, 'verified_phone': 1, 'created_at': 'test'})
        with patch.object(app_module, 'get_db', return_value=self.conn):
            self.assertEqual(app_module._identifier_clash(None, '919876543214'), 'phone')
            self.assertIsNone(app_module._identifier_clash(None, '919876543215'))
            self.assertIsNone(app_module._identifier_clash(None, '919876543214', exclude_user_id='taken'))

if __name__ == '__main__':
    unittest.main()

