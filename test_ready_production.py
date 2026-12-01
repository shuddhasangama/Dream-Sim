"""ci-fix: the Railway readiness path and startup on an EXISTING database.

1. /api/v1/ready (and /health) answer like Railway's checker expects with production-like
   settings (secure sign-in on, billing off, Railway proxy, production): from a non-loopback
   address, Host: healthcheck.railway.app, no X-Forwarded-For, no auth header. They never pass
   through the rate layer and never load a member from the database.
2. db.init_db on a database created by an OLDER release: an index on a column added in this
   release must not crash startup (it did: CREATE INDEX ran before reconcile_columns added
   BillingPurchase.idempotency_key, so every deploy onto existing data failed).
"""
import os
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

import db
import rate_budgets
from test_segment_efg_routes import RouteTestCase, app_module

PRODUCTION_LIKE = {'DHASHU_PAYMENT_BYPASS': '1', 'DHASHU_BILLING_MODE': 'disabled', 'DHASHU_IDENTITY_VERIFICATION_MODE': 'disabled',
                   'DHASHU_TRUSTED_PROXY': 'railway', 'RAILWAY_ENVIRONMENT_NAME': 'production'}
CHECKER = {'Host': 'healthcheck.railway.app', 'User-Agent': 'RailwayHealthCheck/1.0'}
NEW_COLUMNS = ('idempotency_key', 'last_outcome', 'last_error_code', 'subscription_status', 'refund_reason', 'refund_actor')


def old_schema(text):
    """The schema as an older release had it: BillingPurchase without this release's columns."""
    return '\n'.join(line for line in text.splitlines()
                     if not (line.strip().split(' ')[0] in NEW_COLUMNS or 'idx_billing_idempotency' in line))


class ReadyForRailwayTests(RouteTestCase):
    def test_ready_answers_200_quickly_without_the_rate_layer_or_a_member_lookup(self):
        with mock.patch.dict(app_module.app.config, {'AUTH_ENABLED': True}), mock.patch.dict(os.environ, PRODUCTION_LIKE), \
                mock.patch('health_checks.database_ready', return_value=True), \
                mock.patch.object(rate_budgets, 'check', side_effect=AssertionError('rate layer used')), \
                mock.patch('auth.resolve', side_effect=AssertionError('member looked up')):
            for _ in range(5):
                ready = self.client.get('/api/v1/ready', headers=CHECKER, environ_base={'REMOTE_ADDR': '100.64.0.7'})
                self.assertEqual(ready.status_code, 200, ready.get_data(as_text=True))
                self.assertEqual(ready.json['data']['status'], 'ready')
            health = self.client.get('/api/v1/health', headers=CHECKER, environ_base={'REMOTE_ADDR': '100.64.0.7'})
            self.assertEqual(health.status_code, 200)

    def test_a_busy_database_never_turns_the_budget_check_into_a_503(self):
        # The budget fails OPEN: the route decides. Here the route is a signed-in write with its
        # own budget, and the database counter raises (pool exhausted).
        with app_module.app.test_request_context('/api/v1/payments/orders', method='POST'),                 mock.patch('auth_sessions.throttle', side_effect=RuntimeError('pool exhausted')):
            self.assertIsNone(rate_budgets.check('member:owner', lambda: None, path='/api/v1/payments/orders', method='POST', signed_in=True))


class ExistingDatabaseStartupTests(unittest.TestCase):
    def test_sqlite_database_from_an_older_release_starts_and_gains_the_new_columns_and_index(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'old.db'
            raw = sqlite3.connect(path)
            raw.executescript(old_schema(db.SQLITE_SCHEMA_PATH.read_text(encoding='utf-8')))
            raw.execute("INSERT INTO \"User\" (id, journey_state, bgv_status) VALUES ('u_old', 'dating', 'verified')")
            raw.execute('''INSERT INTO "BillingPurchase" (id,user_id,product,scope_id,reference_id,mode,provider,amount,currency,price_json,
                           status,payment_status,refund_status,created_at,updated_at,expires_at)
                           VALUES ('p_old','u_old','verification','u_old','u_old','sandbox','razorpay',100,'INR','{}','paid','captured','none',1,1,1)''')
            raw.commit()
            self.assertNotIn('idempotency_key', [r[1] for r in raw.execute('PRAGMA table_info("BillingPurchase")')])
            raw.close()
            conn = db.get_connection(path)
            try:
                db.init_db(conn)                                     # crashed before the ci-fix
                columns = {r[1] for r in conn.execute('PRAGMA table_info("BillingPurchase")')}
                self.assertLessEqual(set(NEW_COLUMNS), columns)
                indexes = {r[1] for r in conn.execute('PRAGMA index_list("BillingPurchase")')}
                self.assertIn('idx_billing_idempotency', indexes)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM "BillingPurchase"').fetchone()[0], 1)   # rows kept
            finally:
                conn.close()

    def test_every_index_statement_is_one_line_so_it_can_run_after_the_columns(self):
        for path in (db.SQLITE_SCHEMA_PATH, db.POSTGRES_SCHEMA_PATH):
            text = path.read_text(encoding='utf-8')
            tables, indexes = db.split_schema(text)
            self.assertNotRegex(tables, r'(?im)^\s*CREATE\s+(UNIQUE\s+)?INDEX', path.name)   # none left behind (multi-line)
            self.assertTrue(indexes and all(i.endswith(';') for i in indexes), path.name)


@unittest.skipUnless(os.environ.get('AUTH_TEST_POSTGRES_DSN_FILE'), 'No isolated PostgreSQL configured')
class ExistingPostgresStartupTests(unittest.TestCase):
    def test_postgres_database_from_an_older_release_starts(self):
        import psycopg
        dsn = Path(os.environ['AUTH_TEST_POSTGRES_DSN_FILE']).read_text().strip()
        admin, name = dsn.rsplit('/', 1)[0] + '/postgres', 'dhashu_ci_old_release'
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
            c.execute(f'CREATE DATABASE {name}')
        self.addCleanup(lambda: psycopg.connect(admin, autocommit=True).execute(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)'))
        target = dsn.rsplit('/', 1)[0] + '/' + name
        with psycopg.connect(target, autocommit=True) as c:
            c.execute(old_schema(db.POSTGRES_SCHEMA_PATH.read_text(encoding='utf-8')))
            c.execute("INSERT INTO \"User\" (id, journey_state, bgv_status) VALUES ('u_old', 'dating', 'verified')")
        with mock.patch.dict(os.environ, {'DATABASE_URL': target}):
            conn = db.get_connection()
            try:
                db.init_db(conn)                                     # crashed before the ci-fix
                columns = {r['column_name'] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'BillingPurchase'").fetchall()}
                self.assertLessEqual(set(NEW_COLUMNS), columns)
                index = conn.execute("SELECT 1 FROM pg_indexes WHERE indexname = 'idx_billing_idempotency'").fetchone()
                self.assertIsNotNone(index)
            finally:
                conn.close()


if __name__ == '__main__':
    unittest.main()
