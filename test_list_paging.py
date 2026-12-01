"""Bounded list reads for the local error page and daily discovery API."""
import os
import unittest
from unittest import mock

import db
import discovery
from paging import page_number
from test_segment_efg_routes import RouteTestCase
from test_discovery_release import DiscoveryTests


class PageQueryTests(unittest.TestCase):
    def setUp(self):
        self.conn = db.get_connection(':memory:')
        db.init_db(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_filter_order_pages_and_limit_in_sql(self):
        for uid in ('a', 'b', 'c', 'other'):
            db.insert_row(self.conn, 'User', {'id': uid, 'journey_state': 'dating'})
        statements = []
        self.conn.set_trace_callback(statements.append)
        first = db.fetch_page(self.conn, 'User', page_size=2, order_by=('id',), id='a')
        self.assertEqual([r['id'] for r in first['rows']], ['a'])
        self.assertFalse(first['has_more'])
        first = db.fetch_page(self.conn, 'User', page_size=2)
        second = db.fetch_page(self.conn, 'User', page=2, page_size=2)
        self.assertEqual([r['id'] for r in first['rows']], ['a', 'b'])
        self.assertEqual([r['id'] for r in second['rows']], ['c', 'other'])
        self.assertTrue(first['has_more'])
        self.assertFalse(second['has_more'])
        self.assertTrue(any('LIMIT 3 OFFSET 2' in sql for sql in statements))

    def test_rejects_unsafe_paging_and_identifiers(self):
        for options in ({'page': 0}, {'page': True}, {'page': 10001},
                        {'page_size': 0}, {'page_size': 101}, {'page_size': '5'},
                        {'order_by': ('id; DROP TABLE User',)},
                        {'order_by': ()}, {'id OR 1=1': 'a'}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                db.fetch_page(self.conn, 'User', **options)

    def test_page_number_accepts_only_short_ascii_decimal_values(self):
        self.assertEqual(page_number('1'), 1)
        self.assertEqual(page_number('10000'), 10000)
        for value in (None, 1, True, '', '0', '-1', '+1', '10001', '9'*10000,
                      '1 OR 1=1', '١'):
            with self.subTest(value=str(value)[:30]), self.assertRaises(ValueError):
                page_number(value)


class ErrorPageTests(RouteTestCase):
    def test_errors_page_is_bounded_and_reference_scoped(self):
        for index in range(105):
            db.insert_row(self.conn, 'ErrorReport', {'id': f'error-{index:03d}',
                'reference': 'REF-A' if index % 2 else 'REF-B',
                'occurred_at': f'2026-12-01T00:{index:03d}',
                'context_json': '{}'})
        first = self.client.get('/admin/errors')
        self.assertEqual(first.status_code, 200)
        self.assertIn(b'error report pages', first.data.lower())
        self.assertIn(b'page=2', first.data)
        self.assertNotIn(b'2026-12-01T00:000', first.data)
        second = self.client.get('/admin/errors?page=2')
        self.assertEqual(second.status_code, 200)
        self.assertIn(b'2026-12-01T00:000', second.data)
        self.assertNotIn(b'page=3', second.data)
        filtered = self.client.get('/admin/errors?ref=REF-A')
        self.assertEqual(filtered.status_code, 200)
        self.assertIn(b'REF-A', filtered.data)
        self.assertNotIn(b'REF-B', filtered.data)

    def test_invalid_page_is_rejected(self):
        for value in ('', '0', '-1', '10001', '1.5', '1 OR 1=1', '١'):
            with self.subTest(value=value):
                self.assertEqual(self.client.get('/admin/errors?page=' + value).status_code, 400)


class PickerPageTests(RouteTestCase):
    def test_picker_pages_users_without_repeating_or_losing_them(self):
        for index in range(52):
            self.make_user(f'pick_{index:02d}')
        first = self.client.get('/pool')
        second = self.client.get('/pool?page=2')
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertIn(b'page=2', first.data)
        self.assertNotIn(b'pick_51', first.data)
        self.assertIn(b'pick_51', second.data)
        self.assertNotIn(b'page=3', second.data)
        for value in ('0', '-1', '10001', '1 OR 1=1'):
            self.assertEqual(self.client.get('/pool?page=' + value).status_code, 400)


class DiscoveryPagingTests(DiscoveryTests):
    def test_own_passed_decisions_page_without_leaking_another_member(self):
        for index in range(22):
            uid = f'candidate-{index:02d}'
            db.insert_row(self.conn, 'User', {'id': uid, 'journey_state': 'dating'})
            db.insert_row(self.conn, 'DiscoveryDecision', {'id': f'decision-{index:02d}',
                'user_id': 'owner', 'candidate_id': uid, 'action': 'pass', 'updated_at': index})
        db.insert_row(self.conn, 'DiscoveryDecision', {'id': 'other-decision',
            'user_id': 'partner', 'candidate_id': 'stranger', 'action': 'pass', 'updated_at': 1})
        first = self.request('/discovery')
        self.assertEqual(first.status_code, 200, first.json)
        self.assertEqual(len(first.json['data']['passed']), 20)
        self.assertTrue(first.json['data']['passed_has_more'])
        second = self.request('/discovery?passed_page=2')
        self.assertEqual(second.status_code, 200, second.json)
        self.assertEqual(second.json['data']['passed'], ['candidate-20', 'candidate-21'])
        self.assertFalse(second.json['data']['passed_has_more'])
        self.assertNotIn('stranger', first.json['data']['passed'] + second.json['data']['passed'])

    def test_proposals_are_bounded_and_only_own_cycle(self):
        for index in range(21):
            db.insert_row(self.conn, 'DiscoveryProposal', {'id': f'proposal-{index:02d}',
                'user_a': 'owner', 'user_b': 'partner', 'cycle': 1, 'state': 'proposed',
                'expires_at': 9999999999, 'created_at': index})
        db.insert_row(self.conn, 'DiscoveryProposal', {'id': 'wrong-cycle',
            'user_a': 'owner', 'user_b': 'partner', 'cycle': 2, 'state': 'proposed',
            'expires_at': 9999999999, 'created_at': 99})
        db.insert_row(self.conn, 'DiscoveryProposal', {'id': 'wrong-user',
            'user_a': 'partner', 'user_b': 'stranger', 'cycle': 1, 'state': 'proposed',
            'expires_at': 9999999999, 'created_at': 99})
        with mock.patch.object(discovery, 'compatible', return_value=True):
            first = self.request('/discovery')
            second = self.request('/discovery?proposals_page=2')
        self.assertEqual(len(first.json['data']['proposals']), 20)
        self.assertTrue(first.json['data']['proposals_has_more'])
        self.assertEqual([p['id'] for p in second.json['data']['proposals']], ['proposal-00'])
        self.assertFalse(second.json['data']['proposals_has_more'])

    def test_invalid_pages_and_missing_login(self):
        self.assertEqual(self.client.get('/api/v1/discovery?passed_page=2').status_code, 401)
        for name in ('passed_page', 'proposals_page'):
            for value in ('', '0', '-1', '10001', '2.5', '1 OR 1=1', '١'):
                with self.subTest(name=name, value=value):
                    response = self.request(f'/discovery?{name}={value}')
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(response.json['error']['code'], 'validation_error')


@unittest.skipUnless(os.environ.get('AUTH_TEST_POSTGRES_DSN_FILE'), 'Local test DSN required')
class PostgresPageQueryTests(unittest.TestCase):
    from test_auth_postgres import PostgresAuthenticationTests as _PgBase
    cleanup = _PgBase.cleanup

    def setUp(self):
        self._PgBase.setUp(self)

    def test_local_postgres_page(self):
        db.insert_row(self.conn, 'User', {'id': 'second', 'journey_state': 'dating'})
        result = db.fetch_page(self.conn, 'User', page=2, page_size=1)
        self.assertEqual([r['id'] for r in result['rows']], ['second'])
