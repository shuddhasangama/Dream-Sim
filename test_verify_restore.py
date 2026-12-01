"""perf-backup: tools/verify_restore.py (the owner's restore check). Local PostgreSQL only; the
restored copy is a database created from a local test database, never a real backup."""
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit, urlunsplit

from tools import verify_restore as vr

PG = os.getenv('ADMIN_TEST_POSTGRES_URL')


class OfflineTests(unittest.TestCase):
    def test_fingerprint_is_where_not_who(self):
        url = 'postgresql://{}:{}@db.example.test:5432/{}'.format   # built, so no credential-shaped literal
        a = vr.fingerprint(url('user', 'pw1', 'railway'))
        self.assertEqual(a, vr.fingerprint(url('other', 'pw2', 'railway')))   # the password never matters
        self.assertNotEqual(a, vr.fingerprint(url('user', 'pw1', 'restored')))
        self.assertNotIn('pw1', a)
        self.assertEqual(len(a), 16)

    def test_tolerance(self):
        self.assertTrue(vr.within(100, 100, 0.05, 0))
        self.assertTrue(vr.within(95, 100, 0.05, 0))
        self.assertFalse(vr.within(90, 100, 0.05, 0))
        self.assertTrue(vr.within(3, 0, 0.05, 5))            # tiny tables: a few rows of slack
        self.assertFalse(vr.within(0, 1000, 0.05, 5))

    def test_refuses_the_database_the_counts_came_from(self):
        url = 'postgresql://{}@prod.example.test:5432/railway'.format('u')
        counts = {'format': vr.FORMAT, 'source_fingerprint': vr.fingerprint(url), 'tables': {}}
        with mock.patch.object(vr, 'connect') as connect, self.assertRaises(SystemExit) as stop:
            vr.verify(url, counts)
        connect.assert_not_called()                                # refused before connecting
        self.assertIn('SAME database', str(stop.exception))

    def test_rejects_a_file_that_is_not_a_counts_file(self):
        with self.assertRaises(SystemExit):
            vr.verify('postgresql://h/db', {'tables': {}})

    def test_code_tables_and_head(self):
        self.assertIn('User', vr.code_tables())
        self.assertIn('PushDevice', vr.code_tables())
        self.assertTrue(vr.code_head())


@unittest.skipUnless(PG, 'No isolated PostgreSQL test configured')
class RestoredCopyTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql
        base = urlsplit(PG)
        self.admin = psycopg.connect(urlunsplit(base._replace(path='/postgres')), autocommit=True)
        self.addCleanup(self.admin.close)
        self.names = [f'vr_src_{uuid.uuid4().hex[:8]}', f'vr_copy_{uuid.uuid4().hex[:8]}']
        self.urls = [urlunsplit(base._replace(path='/' + n)) for n in self.names]
        self.admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(self.names[0])))
        self.addCleanup(self.drop)
        import db
        with mock.patch.dict(os.environ, {'DATABASE_URL': self.urls[0], 'DHASHU_DB_POOL': '0'}):
            conn = db.get_connection()
            db.init_db(conn)
            conn.execute('CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)')
            conn.execute('INSERT INTO alembic_version VALUES (%s)', (vr.code_head(),))
            for i in range(20):
                conn.execute('INSERT INTO "User" (id, journey_state, bgv_status, stats_json, vision_json, preferences_json, skills_json) '
                             "VALUES (%s, 'dating', 'verified', '{}', '[]', '{}', '{}')", (f'u_{i}',))
                conn.execute('INSERT INTO "Account" (id, user_id, created_at, auth_enabled) VALUES (%s, %s, %s, 1)',
                             (f'a_{i}', f'u_{i}', f'2026-12-01T10:{i:02d}:00'))
            conn.commit()
            conn.close()
        self.admin.execute(sql.SQL('CREATE DATABASE {} TEMPLATE {}').format(sql.Identifier(self.names[1]), sql.Identifier(self.names[0])))   # the "restored" copy

    def drop(self):
        from psycopg import sql
        for name in self.names:
            self.admin.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(name)))

    def counts(self):
        out = Path(tempfile.mkdtemp()) / 'counts.json'
        data = vr.export(self.urls[0], out)
        self.assertEqual(json.loads(out.read_text())['tables']['Account'], 20)
        self.assertNotIn('u_1', out.read_text())                    # no ids, names or values in the file
        return data

    def run_verify(self, url, counts, **kw):
        lines = []
        ok = vr.verify(url, counts, out=lines.append, **kw)
        return ok, '\n'.join(lines)

    def test_a_faithful_copy_passes(self):
        ok, report = self.run_verify(self.urls[1], self.counts())
        self.assertTrue(ok, report)
        self.assertIn('PASS  migration head', report)
        self.assertIn('PASS  rows Account', report)
        self.assertIn('newest times: ', report)
        self.assertNotIn('u_1', report)                             # never row contents

    def test_missing_rows_and_orphans_fail(self):
        counts = self.counts()
        import psycopg
        with psycopg.connect(self.urls[1], autocommit=True) as conn:
            conn.execute('DELETE FROM "Account" WHERE id LIKE %s', ('a_1%',))
            conn.execute('SET session_replication_role = replica')   # local superuser only: make an orphan on purpose
            conn.execute("INSERT INTO \"Account\" (id, user_id, created_at, auth_enabled) VALUES ('orphan', 'no_such_user', 'x', 1)")
        ok, report = self.run_verify(self.urls[1], counts)
        self.assertFalse(ok)
        self.assertIn('FAIL  rows Account', report)
        self.assertRegex(report, r'FAIL  foreign key \S+ - 1 orphan rows')

    def test_the_session_is_read_only(self):
        import psycopg
        with vr.connect(self.urls[1]) as conn, self.assertRaises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("INSERT INTO alembic_version VALUES ('x')")

    def test_the_source_needs_i_know(self):
        counts = self.counts()
        with self.assertRaises(SystemExit):
            vr.verify(self.urls[0], counts, out=lambda _: None)
        ok, _ = self.run_verify(self.urls[0], counts, i_know=True)
        self.assertTrue(ok)


if __name__ == '__main__':
    unittest.main()
