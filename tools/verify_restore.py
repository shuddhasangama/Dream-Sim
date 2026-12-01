r"""perf-backup: check a RESTORED copy of the database against production counts. Read-only.

Two commands (see docs/BACKUP_RESTORE.md for the whole runbook):

  1. On production, export the counts file (row counts, newest timestamps, migration head;
     NO data, no names, no numbers, no ids):
       railway run --service Postgres .venv\Scripts\python.exe tools\verify_restore.py export --database-url-env DATABASE_PUBLIC_URL --out prod-counts.json

  2. On the restored copy (a NEW, separate Postgres service), check it:
       .venv\Scripts\python.exe tools\verify_restore.py verify --database-url-env RESTORE_DATABASE_URL --counts prod-counts.json

Every session is read-only (default_transaction_read_only=on); the script never writes. It refuses
to "verify" the very database the counts came from (production) unless --i-know is given: the
counts file holds a one-way fingerprint of where it came from (a hash of host, port and database
name; never the password or the full URL).

Checks (each prints PASS or FAIL; the exit code is 0 only when every check passes):
  - the migration head in the copy is the head this code expects;
  - every table this code defines exists;
  - each table's row count is within the tolerance of the production count;
  - the newest created/updated time per table (shown so the owner sees how fresh the backup is);
  - no orphan rows: every foreign key's child rows have their parent.
Only table names, counts, timestamps and constraint names are printed: never row contents.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
TIME_COLUMNS = ('created_at', 'updated_at', 'occurred_at', 'revealed_at')
FORMAT = 'dhashu-restore-counts-v1'


def fingerprint(url: str) -> str:
    """A one-way id of WHERE a database is (host, port, database name). No secret goes in."""
    parts = urlsplit(url)
    where = f'{(parts.hostname or "").lower()}:{parts.port or 5432}/{parts.path.lstrip("/")}'
    return hashlib.sha256(where.encode('utf-8')).hexdigest()[:16]


def code_tables() -> list[str]:
    schema = (ROOT / 'schema_postgres.sql').read_text(encoding='utf-8')
    return sorted(set(re.findall(r'CREATE TABLE IF NOT EXISTS "?(\w+)"?', schema)))


def code_head() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    heads = ScriptDirectory.from_config(Config(str(ROOT / 'alembic.ini'))).get_heads()
    return heads[0] if len(heads) == 1 else ','.join(sorted(heads))


def connect(url: str):
    import psycopg
    if not url or urlsplit(url).scheme not in ('postgres', 'postgresql'):
        raise SystemExit('A PostgreSQL URL is required (postgresql://...).')
    # Read-only for the whole session: this tool can never change the database it checks.
    return psycopg.connect(url, options='-c default_transaction_read_only=on', connect_timeout=15)


def snapshot(conn) -> dict:
    tables = {}
    present = {r[0] for r in conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")}
    for table in code_tables():
        if table not in present:
            continue
        count = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        cols = {r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = %s", (table,))}
        newest = None
        for col in TIME_COLUMNS:
            if col in cols:
                value = conn.execute(f'SELECT MAX("{col}")::text FROM "{table}"').fetchone()[0]
                if value is not None and (newest is None or str(value) > newest):
                    newest = str(value)
        tables[table] = {'rows': int(count), 'newest': newest}
    head = None
    if 'alembic_version' in present:
        row = conn.execute('SELECT version_num FROM alembic_version').fetchone()
        head = row[0] if row else None
    return {'tables': tables, 'head': head}


def orphan_checks(conn) -> list[tuple[str, int]]:
    """(constraint, orphan rows) for every single-column foreign key in the schema."""
    rows = conn.execute("""
        SELECT con.conname, child.relname, ccol.attname, parent.relname, pcol.attname
        FROM pg_constraint con
        JOIN pg_class child ON child.oid = con.conrelid
        JOIN pg_class parent ON parent.oid = con.confrelid
        JOIN pg_namespace ns ON ns.oid = child.relnamespace AND ns.nspname = current_schema()
        JOIN pg_attribute ccol ON ccol.attrelid = con.conrelid AND ccol.attnum = con.conkey[1]
        JOIN pg_attribute pcol ON pcol.attrelid = con.confrelid AND pcol.attnum = con.confkey[1]
        WHERE con.contype = 'f' AND array_length(con.conkey, 1) = 1
        ORDER BY con.conname""").fetchall()
    out = []
    for name, child, ccol, parent, pcol in rows:
        n = conn.execute(f'SELECT COUNT(*) FROM "{child}" c LEFT JOIN "{parent}" p ON p."{pcol}" = c."{ccol}" '
                         f'WHERE c."{ccol}" IS NOT NULL AND p."{pcol}" IS NULL').fetchone()[0]
        out.append((name, int(n)))
    return out


def export(url: str, out: Path) -> dict:
    with connect(url) as conn:
        snap = snapshot(conn)
    data = {'format': FORMAT, 'exported_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'source_fingerprint': fingerprint(url), 'head': snap['head'],
            'tables': {t: v['rows'] for t, v in snap['tables'].items()},
            'newest': {t: v['newest'] for t, v in snap['tables'].items() if v['newest']}}
    out.write_text(json.dumps(data, indent=1, sort_keys=True), encoding='utf-8')
    return data


def within(actual: int, expected: int, tolerance: float, slack: int) -> bool:
    low = max(0, int(expected * (1 - tolerance)) - slack)
    high = int(expected * (1 + tolerance)) + slack
    return low <= actual <= high


def verify(url: str, counts: dict, tolerance: float = 0.05, slack: int = 5, i_know: bool = False, out=print) -> bool:
    if counts.get('format') != FORMAT:
        raise SystemExit('That is not a counts file from "verify_restore.py export".')
    if counts.get('source_fingerprint') == fingerprint(url) and not i_know:
        raise SystemExit('Refusing: this is the SAME database the counts came from (production). '
                         'Restore into a new, separate Postgres service and check that one. (--i-know overrides.)')
    results = []

    def check(ok, label, detail=''):
        results.append(ok)
        out(f"{'PASS' if ok else 'FAIL'}  {label}{(' - ' + detail) if detail else ''}")

    with connect(url) as conn:
        snap = snapshot(conn)
        expected_head = code_head()
        check(snap['head'] == expected_head, 'migration head', f"copy {snap['head']}, code {expected_head}")
        missing = [t for t in code_tables() if t not in snap['tables']]
        check(not missing, 'every table exists', ('missing: ' + ', '.join(missing)) if missing else f"{len(snap['tables'])} tables")
        for table, expected in sorted((counts.get('tables') or {}).items()):
            actual = snap['tables'].get(table, {}).get('rows')
            ok = actual is not None and within(actual, int(expected), tolerance, slack)
            check(ok, f'rows {table}', f'copy {actual}, production {expected}')
        newest = [f"{t} {v['newest']}" for t, v in sorted(snap['tables'].items()) if v['newest']]
        out('INFO  newest times: ' + ('; '.join(newest[:12]) if newest else 'none') + (' …' if len(newest) > 12 else ''))
        for name, orphans in orphan_checks(conn):
            if orphans:
                check(False, f'foreign key {name}', f'{orphans} orphan rows')
        check(True, 'orphan rows checked on every foreign key')
    passed = all(results)
    out('RESULT ' + ('PASS: the restored copy matches production.' if passed else 'FAIL: see the lines above.'))
    return passed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('export', 'verify'):
        p = sub.add_parser(name)
        src = p.add_mutually_exclusive_group(required=True)
        src.add_argument('--database-url', help='postgresql://... (prefer --database-url-env so the URL never sits in shell history)')
        src.add_argument('--database-url-env', help='the name of an environment variable that holds the URL')
        if name == 'export':
            p.add_argument('--out', required=True, type=Path)
        else:
            p.add_argument('--counts', required=True, type=Path)
            p.add_argument('--tolerance', type=float, default=0.05, help='allowed difference per table (default 5%%)')
            p.add_argument('--slack', type=int, default=5, help='rows allowed on top of the tolerance (default 5)')
            p.add_argument('--i-know', action='store_true', help='allow checking the database the counts came from')
    args = parser.parse_args(argv)
    url = args.database_url or os.environ.get(args.database_url_env or '', '')
    if not url:
        raise SystemExit(f'Environment variable {args.database_url_env} is not set.')
    if args.command == 'export':
        data = export(url, args.out)
        print(f"Wrote {args.out}: {len(data['tables'])} tables, head {data['head']} (counts and times only).")
        return 0
    counts = json.loads(args.counts.read_text(encoding='utf-8'))
    return 0 if verify(url, counts, args.tolerance, args.slack, args.i_know) else 1


if __name__ == '__main__':
    sys.exit(main())
