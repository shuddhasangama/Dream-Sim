"""Database persistence for the DREAM simulation harness.

Naming rule (docs/CLAUDE.md): never use the word "contract" in identifiers or
messages here — use "playbook" / "plan" / "agreement of understanding".

The persistence API intentionally hides database-specific SQL differences so
the application can run on SQLite locally and PostgreSQL in deployment.

Usage:
    conn = get_connection()
    init_db(conn)
    insert_row(conn, "User", {"id": "u1", "journey_state": "dating"})
    fetch_one(conn, "User", id="u1")
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

SQLITE_SCHEMA_PATH = Path(__file__).with_name("schema.sql")
POSTGRES_SCHEMA_PATH = Path(__file__).with_name("schema_postgres.sql")
DEFAULT_DB_PATH = Path(__file__).parent / "data" / "dream.db"

# Every table defined in schema.sql. insert_row/fetch_all validate against
# this so a bad table name fails fast with a clear error instead of a raw
# database syntax error from string-interpolating an identifier.
TABLES = {
    "DiscoveryMarket", "DiscoveryExposure", "DiscoveryDecision", "DiscoveryProposal", "DiscoveryAllocation", "DiscoveryEvent", "DiscoveryBlock",
    "ActivityAlias", "ActivitySuggestion",
    "UserActivity", "PasswordGrant", "MemberEmailChallenge",
    "SignzyGuard",
    "AvatarJob", "AvatarLockRelease", "FaceImageLease", "FaceMatchJob", "LivenessSession",
    "BgvPolicy", "BgvMarketPolicy", "BgvProviderCoverage", "BgvCase", "BgvCaseCheck", "BgvAttempt", "BgvReview",
    "DigiLockerSession",
    "WaitlistEntry", "WaitlistMarket", "WaitlistAudit", "WaitlistInvite",
    "NotificationPreference", "ProblemReport", "MemberSafetyAction",
    "GuruChecklist", "GuruFeedback", "VerificationReset", "AdminNote", "GuruAccessGrant", "AppSetting", "AppSettingHistory", "GuruUsageDay", "VerificationRules",
    "BgvEvidence",
    "BgvRequest",
    "ProviderJob",
    "PushDevice",
    "SecurityEvent",
    "MemberLockEvent",
    "DeletionRecord",
    "DeletedContactRetention",
    "RestaurantBooking", "RestaurantEvent", "RestaurantSuggestion", "PlacesDailyUsage",
    "BookingPreference", "BookingSnapshot",
    "ManualBookingRule", "ManualRestaurantSlot", "ManualRestaurantAllocation", "ManualBookingHistory",
    "BillingPurchase", "BillingEntitlement", "BillingEvent", "BillingRefund",
    "GatewayCredential", "PaymentWebhookLog", "PaymentLink", "IdentityFingerprint",
    "GuruPrivate", "GuruDiscussion",
    "IdentityCapture", "IdentityEvent",
    "ProfilePhoto",
    "RehearsalIntro",
    "RehearsalReady",
    "EnrollmentDraft",
    "JourneyAction",
    "AuthSession", "AuthRefresh", "AuthThrottle", "AuthChallenge",
    "User",
    "Account",
    "Verification",
    "Payment",
    "Ceremony",
    "Couple",
    "RoadProfile",
    "StatChange",
    "CalendarEntry",
    "Playbook",
    "Difference",
    "GuruTopic",
    "WeeklyReport",
    "Exit",
    "Invite",
    # Dating stage (docs/dating-stage-spec.md §10)
    "Match",
    "MatchBatch",
    "WeeklyIntroduction",
    "LockIn",
    "Availability",
    "DatePlan",
    "Signature",
    "DateOutcome",
    "DateFeedback",
    "DateResolution",
    "DateCharge",
    "ComplianceEvent",
    # Progressive disclosure during Dating (docs/relationship-stage-spec.md Part A)
    "ContactRequest",
    "GuruExchange",
    "HomeInvite",
    # Dating exit / Relationship entry gate (docs/relationship-stage-spec.md Part B)
    "StageGate",
    # Error capture (errors.py) — written best-effort when a route fails
    "ErrorReport",
    # Contact verification for new sign-ups (signup_verification.py)
    "SignupVerification",
    "GateResponse",
    "GateAnalysis",
    "GateAsk",
    # Vision / Chemistry at Relationship entry (docs/relationship-stage-spec.md Part C)
    "VisionEntry",
    "VisionChange",
    "ChemistryEntry",
    # Next Level conversation / invite-home rebuild (docs/intimacy-expectations-spec.md)
    "NextLevelThread",
}

CONFLICT_COLUMNS = {
    "UserActivity": ("user_id",),
    "AppSetting": ("key",),                     # guru-admin: one row per setting key
    "GuruUsageDay": ("user_id", "day"),         # guru-admin: one counter row per member per IST day
    "PasswordGrant": ("session_id",),
    "BgvMarketPolicy": ("country_code", "city_code"),
    "Verification": ("user_id", "field"),
    "Payment": ("user_id", "purpose", "scope_id"),
    "Ceremony": ("user_id", "kind", "scope_id"),
    "GateAsk": ("pair_id", "round_no", "question_key"),
    "RoadProfile": ("user_id", "couple_id"),
    "Playbook": ("couple_id", "stage"),
    "GuruTopic": ("couple_id", "stage", "topic_key"),
    "WeeklyReport": ("couple_id", "week_index"),
    "Match": ("user_id", "week", "slot"),
    "Availability": ("lockin_id", "user_id", "day", "meal_slot"),
    "Signature": ("dateplan_id", "user_id"),
    "DateOutcome": ("dateplan_id",),
    "GateResponse": ("pair_id", "user_id", "question_key"),
    "ChemistryEntry": ("user_id", "key"),
    "NextLevelThread": ("pair_id", "question_key"),
    "NotificationPreference": ("user_id",),
}


def _is_postgres_connection(conn: Any) -> bool:
    """Return True when `conn` is a PostgreSQL connection."""
    module = conn.__class__.__module__
    return module.startswith("psycopg") or module.startswith("psycopg2")


def _placeholder(conn: Any) -> str:
    """Return the parameter placeholder used by the active database."""
    return "%s" if _is_postgres_connection(conn) else "?"

def _table_name(conn: Any, table: str) -> str:
    """Return a safely formatted table identifier."""
    return f'"{table}"' if _is_postgres_connection(conn) else table

def _row_to_dict(row: Any) -> dict[str, Any]:
    """Convert a database row into a plain dictionary."""
    if row is None:
        return {}

    if isinstance(row, dict):
        return dict(row)

    return dict(row)


def _execute(conn: Any, sql: str, values: tuple[Any, ...] = ()) -> Any:
    """Execute SQL using the connection's DB-API interface."""
    return conn.execute(sql, values)


_deferred_connections = ContextVar('deferred_database_commits', default=())


@contextmanager
def defer_commits(conn):
    """Let an explicit outer transaction own legacy helper writes.

    Connection-specific and context-local: concurrent requests never suppress
    each other's commits. This does not start or commit a transaction itself.
    """
    token = _deferred_connections.set((*_deferred_connections.get(), conn))
    try:
        yield
    finally:
        _deferred_connections.reset(token)


def _commit(conn: Any) -> None:
    """Commit the current transaction."""
    if not any(item is conn for item in _deferred_connections.get()):
        conn.commit()


def get_connection(db_path: str | Path = DEFAULT_DB_PATH) -> Any:
    """Open the configured database connection.

    PostgreSQL is required for the default application database. SQLite is
    available only for an explicitly local path or the guarded local harness.
    """
    database_url = os.environ.get("DATABASE_URL")

    scheme = urlsplit(database_url).scheme.lower() if database_url else ""
    if database_url and scheme in ("postgres", "postgresql"):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "DATABASE_URL points to PostgreSQL, but the 'psycopg' package "
                "is not installed."
            ) from exc

        conn = psycopg.connect(database_url, row_factory=dict_row, connect_timeout=5)
        apply_timeouts(conn)
        return conn

    import local_harness
    if database_url and not local_harness.active():
        raise RuntimeError("DATABASE_URL must use PostgreSQL; SQLite is local-only.")
    if not database_url and db_path == DEFAULT_DB_PATH and not local_harness.active():
        raise RuntimeError("DATABASE_URL is required for the application database; SQLite is local-only.")

    if db_path != ":memory:":
        db_path = Path(db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ── connection pool (perf-pool) ────────────────────────────────────────────
# Opening a PostgreSQL connection costs a TCP + TLS + auth round trip per
# request. Requests now borrow from a per-process psycopg_pool instead.
#
#   DHASHU_DB_POOL          1 (default) pool when DATABASE_URL is PostgreSQL; 0 = old behaviour
#   DHASHU_DB_POOL_MIN      connections kept open (default 1)
#   DHASHU_DB_POOL_MAX      hard cap per process (default 10); see docs/SCALING.md budget
#   DHASHU_DB_POOL_TIMEOUT  seconds to wait for a free connection (default 5), then
#                           PoolTimeout: a full pool fails fast instead of hanging.
#
# Borrow with acquire(), always give back with release(). A connection is
# checked before it is handed out; on return an unfinished transaction is
# rolled back and session settings are reset, so nothing leaks between
# requests. SQLite (local/tests) is unaffected: acquire() = get_connection().

import threading as _threading
import weakref as _weakref

_POOLS: dict = {}
_POOL_LOCK = _threading.Lock()
_POOLED = _weakref.WeakKeyDictionary()   # connection -> pool it came from


def _int_setting(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(os.environ.get(name, default))
    except ValueError:
        value = default
    return max(low, min(high, value))


def pool_settings() -> dict[str, float]:
    low = _int_setting("DHASHU_DB_POOL_MIN", 1, 0, 50)
    high = max(low, _int_setting("DHASHU_DB_POOL_MAX", 10, 1, 100))
    return {"min_size": low, "max_size": high,
            "timeout": float(_int_setting("DHASHU_DB_POOL_TIMEOUT", 5, 1, 60))}


def pool_enabled() -> bool:
    url = os.environ.get("DATABASE_URL", "")
    return (url.startswith(("postgres://", "postgresql://"))
            and os.environ.get("DHASHU_DB_POOL", "1").strip() != "0")


def db_timeouts() -> tuple[int, int]:
    """c-resilience: (statement_timeout_ms, lock_timeout_ms) for PostgreSQL sessions.
    DHASHU_DB_STATEMENT_TIMEOUT_MS (default 15000) and DHASHU_DB_LOCK_TIMEOUT_MS
    (default 5000); 0 disables. A slow query or a stuck lock fails that one
    request (503 service_busy) instead of holding a worker and connection forever."""
    return (_int_setting("DHASHU_DB_STATEMENT_TIMEOUT_MS", 15000, 0, 600000),
            _int_setting("DHASHU_DB_LOCK_TIMEOUT_MS", 5000, 0, 600000))


def apply_timeouts(conn: Any) -> None:
    """SET (not connect options), so a URL's own options such as search_path stay intact."""
    statement_ms, lock_ms = db_timeouts()
    with conn.cursor() as cur:
        cur.execute("SELECT set_config('statement_timeout', %s, false), set_config('lock_timeout', %s, false)",
                    (str(statement_ms), str(lock_ms)))
    conn.commit()


def _reset_session(conn: Any) -> None:
    # Called by the pool on return (after it rolled back any open transaction):
    # clear whatever the request set, then restore the standard timeouts.
    with conn.cursor() as cur:
        cur.execute("RESET ALL")
    conn.commit()
    apply_timeouts(conn)


def get_pool() -> Any:
    """The pool for the current DATABASE_URL (created on first use, per process)."""
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
    url = os.environ["DATABASE_URL"]
    with _POOL_LOCK:
        pool = _POOLS.get(url)
        if pool is None:
            pool = ConnectionPool(url, kwargs={"row_factory": dict_row, "connect_timeout": 5}, open=True,
                                  check=ConnectionPool.check_connection, configure=apply_timeouts,
                                  reset=_reset_session, name="dhashu", **pool_settings())
            _POOLS[url] = pool
    return pool


def acquire() -> Any:
    """Borrow a connection: pooled for PostgreSQL, a fresh one otherwise."""
    if not pool_enabled():
        return get_connection()
    pool = get_pool()
    conn = pool.getconn()
    _POOLED[conn] = pool
    return conn


def _end_open_transaction(conn: Any) -> None:
    """speed-verify: a request that only read (or failed) leaves its transaction open, and
    psycopg_pool then logs "rolling back returned connection" on every return. Roll back
    here first, quietly. Never commit: uncommitted work is always discarded, as before; the
    pool's own reset (RESET ALL) still runs on return."""
    try:
        from psycopg.pq import TransactionStatus
        if conn.info.transaction_status in (TransactionStatus.INTRANS, TransactionStatus.INERROR):
            conn.rollback()
    except Exception:            # noqa: BLE001 — the pool still checks and discards a broken connection
        pass


def release(conn: Any) -> None:
    """Give a connection back (pooled) or close it (not pooled). Never raises."""
    if conn is None:
        return
    try:
        pool = _POOLED.pop(conn, None)
    except TypeError:            # e.g. sqlite3 connections cannot be weakly referenced
        pool = None
    try:
        if pool is not None:
            _end_open_transaction(conn)
            pool.putconn(conn)
        else:
            conn.close()
    except Exception:            # noqa: BLE001 — releasing must never mask the real error
        try:
            conn.close()
        except Exception:        # noqa: BLE001
            pass


def close_pools() -> None:
    """Close every pool (process shutdown, tests)."""
    with _POOL_LOCK:
        pools = list(_POOLS.values())
        _POOLS.clear()
    for pool in pools:
        pool.close()


__import__("atexit").register(close_pools)


# ── row locks instead of table locks (perf-rowlock) ───────────────────────
def lock_user_rows(conn: Any, *user_ids: str) -> None:
    """Lock exactly these members' User rows for the current transaction, in
    sorted order (every caller uses the same order, so no deadlocks). Replaces
    table-wide LOCK TABLE, which serialised every member. SQLite: no-op (its
    BEGIN IMMEDIATE already serialises writers)."""
    ids = sorted({u for u in user_ids if u})
    if ids and _is_postgres_connection(conn):
        with conn.cursor() as cur:
            cur.execute('SELECT id FROM "User" WHERE id = ANY(%s) ORDER BY id FOR UPDATE', (ids,))


def advisory_lock(conn: Any, *names: str) -> None:
    """Transaction-scoped PostgreSQL advisory locks by name (sorted; no-op on
    SQLite). For uniqueness that is not one row: e.g. "no second account for
    this phone" locks just that phone, not the whole Account table."""
    if _is_postgres_connection(conn):
        with conn.cursor() as cur:
            for name in sorted({n for n in names if n}):
                cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('dhashu:' + name,))


# ── uniqueness that the schema file cannot safely carry ──────────────────
# 2026-09-09 (evening), user's rule: "Avoiding duplicates is essential."
# Account.email and Account.phone had PLAIN indexes, so nothing stopped
# two accounts sharing either.
#
# These are NOT in the schema file, deliberately. init_db() runs that file
# as one script, so a CREATE UNIQUE INDEX that fails — which is exactly
# what happens if the deployed database already holds a duplicate — would
# take down every request rather than one feature. Applied here instead,
# one at a time, reporting rather than raising: the same discipline
# reconcile_columns() uses for a NOT NULL it cannot safely add.
#
# The app checks for duplicates before writing either way (see
# app._identifier_clash). This is the backstop, not the gate.

# Tables where a UNIQUE conflict must RAISE rather than replace. Any
# table carrying a unique key other than its primary key belongs here —
# see the SQLite branch of insert_row() for why.
NO_SILENT_REPLACE = {"Account"}

UNIQUE_INDEXES = [
    ("uq_account_email", "Account", "email"),
    ("uq_account_phone", "Account", "phone"),
    # sec-enc: encrypted phones are never equal, so uniqueness moves to the blind index.
    ("uq_account_phone_index", "Account", "phone_index"),
]

# perf-rowlock: partial unique indexes (name, table, column, WHERE). One ACTIVE
# lock-in per member in each position; the cross-position case (a member as
# user_a in one and user_b in another) is prevented by week_service's row locks
# (tested in test_week_postgres.py). Same no-crash reporting as above.
PARTIAL_UNIQUE_INDEXES = [
    ("uq_lockin_active_user_a", "LockIn", "user_a", "status = 'active'"),
    ("uq_lockin_active_user_b", "LockIn", "user_b", "status = 'active'"),
]


def enforce_unique_indexes(conn: Any) -> list[dict[str, str]]:
    """Create each unique index if it is missing. Returns what could not
    be created and why, rather than raising — a database that already
    holds duplicates needs a person, not a crash loop.

    NULLs do not collide under a unique index on either backend, which is
    what we want: an account may carry only one of the two identifiers.
    """
    problems = []
    for name, table, column, where in [(*i, None) for i in UNIQUE_INDEXES] + PARTIAL_UNIQUE_INDEXES:
        target = _table_name(conn, table)
        sql = f'CREATE UNIQUE INDEX IF NOT EXISTS {name} ON {target} ({column})' + (f' WHERE {where}' if where else '')
        try:
            if _is_postgres_connection(conn):
                with conn.cursor() as cur:
                    cur.execute(sql)
            else:
                conn.execute(sql)
            _commit(conn)
        except Exception as exc:            # noqa: BLE001 — reported, not swallowed
            _rollback(conn)
            problems.append({"index": name, "table": table, "column": column,
                             "error": str(exc)})
    return problems


def _rollback(conn: Any) -> None:
    try:
        conn.rollback()
    except Exception:                        # noqa: BLE001
        pass


def init_db(
    conn: Any,
    schema_path: str | Path | None = None,
) -> None:
    """Create all tables, and bring an existing database level with the
    schema file.

    The second half matters as much as the first. CREATE TABLE IF NOT
    EXISTS does nothing to a table that already exists, so without
    reconcile_columns() every schema change after the first deploy would
    need a hand-run ALTER on the live database — and a hand-run ALTER is
    how the deployed database and the repo stop being the same thing."""

    # ci-fix: indexes run AFTER the columns are reconciled. On a database that already has
    # the table, CREATE TABLE IF NOT EXISTS does nothing, so an index on a column added in
    # this release (e.g. BillingPurchase.idempotency_key) would fail before reconcile_columns
    # could add the column, and startup would crash on every existing database.
    if _is_postgres_connection(conn):
        path = Path(schema_path) if schema_path else POSTGRES_SCHEMA_PATH
        tables, indexes = split_schema(path.read_text(encoding="utf-8"))

        # psycopg does not provide SQLite's executescript().
        # PostgreSQL can execute these DDL statements sequentially.
        with conn.cursor() as cur:
            cur.execute(tables)

        _commit(conn)
        if schema_reconcile_enabled():
            reconcile_columns(conn, schema_path)
        with conn.cursor() as cur:
            for statement in indexes:
                cur.execute(statement)
        _commit(conn)
        enforce_unique_indexes(conn)
        widen_contact_channels(conn)
        widen_bgv_status(conn)
        return

    path = Path(schema_path) if schema_path else SQLITE_SCHEMA_PATH
    tables, indexes = split_schema(path.read_text(encoding="utf-8"))
    conn.executescript(tables)
    _commit(conn)
    if schema_reconcile_enabled():
        reconcile_columns(conn, schema_path)
    conn.executescript("\n".join(indexes))
    _commit(conn)
    enforce_unique_indexes(conn)
    widen_contact_channels(conn)
    widen_bgv_status(conn)


_INDEX_LINE = re.compile(r"^\s*CREATE\s+(?:UNIQUE\s+)?INDEX\b.*;\s*$", re.IGNORECASE)


def split_schema(sql: str) -> tuple[str, list[str]]:
    """(everything except the CREATE INDEX lines, the CREATE INDEX lines in order).
    Every index statement in the schema files is one line (test_db_reconcile checks it)."""
    tables, indexes = [], []
    for line in sql.splitlines():
        (indexes if _INDEX_LINE.match(line) else tables).append(line)
    return "\n".join(tables), [line.strip() for line in indexes]


# ── schema initialisation off the request path (perf-init) ─────────────────
# init_db() runs the whole schema script plus column reconciliation. Running
# it on every request (the old get_db()) cost a full DDL pass per request.
# The schema cannot change while a process is running (a deploy restarts it),
# so once per process per database is equivalent and far cheaper.
#
# DHASHU_SCHEMA_INIT:
#   once        (default) first use of each database in this process runs
#               init_db(); later requests run no DDL at all.
#   startup     never from requests: the schema was initialised at process
#               start (service_entrypoint.py / dev-local.ps1).
#   per_request legacy behaviour (escape hatch only).

def schema_reconcile_enabled() -> bool:
    """mon-alembic: reconcile_columns() adds missing columns on the fly. It stays on
    (DHASHU_SCHEMA_RECONCILE=1, default) until Alembic migrations are adopted in
    production; then set DHASHU_SCHEMA_RECONCILE=0 so schema changes go only
    through reviewed migrations (docs/MIGRATIONS.md)."""
    return os.environ.get("DHASHU_SCHEMA_RECONCILE", "1").strip() != "0"


SCHEMA_INIT_MODES = ("once", "startup", "per_request")
_SCHEMA_READY: set = set()
_SCHEMA_LOCK = __import__("threading").Lock()


def schema_init_mode() -> str:
    mode = os.environ.get("DHASHU_SCHEMA_INIT", "once").strip().lower()
    return mode if mode in SCHEMA_INIT_MODES else "once"


def _schema_key(conn: Any) -> tuple:
    """Identifies the database a connection points at (never logged)."""
    if _is_postgres_connection(conn):
        info = conn.info
        return ("pg", info.host, info.port, info.dbname,
                info.get_parameters().get("options", ""))
    row = conn.execute("PRAGMA database_list").fetchone()
    return ("sqlite", row[2] if row else "")


def ensure_schema(conn: Any) -> bool:
    """Initialise the schema for this connection's database if this process has
    not done so yet (per DHASHU_SCHEMA_INIT). Returns True when DDL ran."""
    mode = schema_init_mode()
    if mode == "per_request":
        init_db(conn)
        return True
    if mode == "startup":
        return False
    key = _schema_key(conn)
    if key in _SCHEMA_READY:
        return False
    with _SCHEMA_LOCK:
        if key in _SCHEMA_READY:
            return False
        init_db(conn)
        _SCHEMA_READY.add(key)
    return True


# ── keeping an existing database level with the schema file ───────────────
# CREATE TABLE IF NOT EXISTS creates a table that is missing. It does
# NOTHING to a table that already exists — so a column added to the schema
# file ships in the code, deploys cleanly, and then every write to that
# table fails with 'column "x" does not exist'.
#
# That is what made a hand-run ALTER on the deployed database the only way
# forward, and a hand-run ALTER is exactly how the live database and the
# schema file stop being the same thing. This closes it: the schema file
# stays the single source of truth, and both backends reach it by the same
# code path on startup.
#
# ADDITIVE ONLY, deliberately. Adding a column is safe and reversible;
# dropping, renaming or retyping one is not, and silently guessing at
# those is worse than refusing. Anything this cannot do is reported rather
# than attempted — see reconcile_columns()'s return value.

_COLUMN_LINE = re.compile(
    r'^\s*([a-z_][a-z0-9_]*)\s+(TEXT|INTEGER|BIGINT|REAL|BOOLEAN)\b(.*?),?\s*$',
    re.IGNORECASE,
)


def _expected_columns(sql: str) -> dict[str, list[tuple[str, str]]]:
    """Every table's columns and their declarations, read from the schema
    file. Table-level constraints (UNIQUE, CHECK, PRIMARY KEY on their own
    line) are skipped — they are not columns and cannot be added this way."""
    out: dict[str, list[tuple[str, str]]] = {}
    for match in re.finditer(
        r'CREATE TABLE IF NOT EXISTS\s+"?([A-Za-z_]+)"?\s*\((.*?)\n\);', sql, re.S
    ):
        table, body = match.group(1), match.group(2)
        columns: list[tuple[str, str]] = []
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("--"):
                continue
            if stripped.upper().startswith(("UNIQUE", "CHECK", "PRIMARY KEY", "FOREIGN KEY")):
                continue
            found = _COLUMN_LINE.match(stripped)
            if found:
                name, kind, rest = found.group(1), found.group(2), found.group(3)
                columns.append((name, f"{kind}{rest}".rstrip().rstrip(",")))
        out[table] = columns
    return out


def _existing_columns(conn: Any, table: str) -> set[str]:
    if _is_postgres_connection(conn):
        with conn.cursor() as cur:
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = %s",
                (table,),
            )
            rows = cur.fetchall()
        return {row["column_name"] if isinstance(row, dict) else row[0] for row in rows}
    return {row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()}


def _table_exists(conn: Any, table: str) -> bool:
    return bool(_existing_columns(conn, table))


def reconcile_columns(conn: Any, schema_path: str | Path | None = None) -> dict[str, list[str]]:
    """Add any column the schema file declares and the database lacks.

    Returns {"added": [...], "needs_migration": [...]} — the second list is
    the honest half. A NOT NULL column with no DEFAULT cannot be added to a
    table that already has rows, because there is no value to put in them.
    Guessing one would be a data decision disguised as a deploy step, so it
    is reported and left alone.
    """
    if _is_postgres_connection(conn):
        path = Path(schema_path) if schema_path else POSTGRES_SCHEMA_PATH
    else:
        path = Path(schema_path) if schema_path else SQLITE_SCHEMA_PATH

    added: list[str] = []
    needs_migration: list[str] = []

    for table, columns in _expected_columns(path.read_text(encoding="utf-8")).items():
        if not _table_exists(conn, table):
            continue  # CREATE TABLE already handled it, or will
        present = _existing_columns(conn, table)
        for name, declaration in columns:
            if name in present:
                continue
            upper = declaration.upper()
            if "NOT NULL" in upper and "DEFAULT" not in upper:
                needs_migration.append(f"{table}.{name}")
                continue
            _execute(conn, f'ALTER TABLE {_table_name(conn, table)} ADD COLUMN {name} {declaration}')
            added.append(f"{table}.{name}")

    if added:
        _commit(conn)
    return {"added": added, "needs_migration": needs_migration}


def _check_table(table: str) -> None:
    if table not in TABLES:
        raise ValueError(
            f"Unknown table {table!r}; expected one of {sorted(TABLES)}"
        )


def note_write(table: str) -> None:
    """The one write hook (see page_cache.py): every write through the shared helpers clears the
    REACH cache for that table and the current request's page-context values."""
    import reach_cache
    reach_cache.table_written(table)
    try:
        import page_cache
        page_cache.clear()
    except ImportError:   # flask is always installed; this keeps db.py importable on its own
        pass


def insert_row(conn: Any, table: str, row: dict[str, Any]) -> Any:
    """Insert one row or update an existing logical row.

    SQLite keeps the existing INSERT OR REPLACE behavior.
    PostgreSQL uses the table's logical unique key where one exists,
    otherwise the primary-key id.
    """
    _check_table(table)
    note_write(table)   # speed-verify + adithya-merge: clears the REACH cache and this request's page values
    import member_crypto
    row = member_crypto.seal_row(table, row)   # sec-enc: encrypt member fields when enabled

    table_name = _table_name(conn, table)

    columns_list = list(row.keys())
    columns = ", ".join(columns_list)
    # Both schemas store flags as checked integer columns, including PostgreSQL.
    values = tuple(int(value) if isinstance(value, bool) else value for value in row.values())
    placeholder = _placeholder(conn)

    if _is_postgres_connection(conn):
        placeholders = ", ".join(placeholder for _ in row)

        conflict_columns = CONFLICT_COLUMNS.get(table, ("id",))
        conflict_target = ", ".join(conflict_columns)

        update_columns = [
            column
            for column in columns_list
            if column not in conflict_columns
        ]

        if update_columns:
            updates = ", ".join(
                f"{column} = EXCLUDED.{column}"
                for column in update_columns
            )
            sql = (
                f"INSERT INTO {table_name} ({columns}) "
                f"VALUES ({placeholders}) "
                f"ON CONFLICT ({conflict_target}) "
                f"DO UPDATE SET {updates}"
            )
        else:
            sql = (
                f"INSERT INTO {table_name} ({columns}) "
                f"VALUES ({placeholders}) "
                f"ON CONFLICT ({conflict_target}) DO NOTHING"
            )
    elif table in NO_SILENT_REPLACE:
        # 2026-09-09 (evening): INSERT OR REPLACE resolves a UNIQUE
        # conflict by DELETING the row it collides with. Harmless while
        # the only unique key was the primary key; actively dangerous the
        # moment Account.email became unique, because a duplicate sign-up
        # would silently delete somebody's account instead of being
        # refused.
        #
        # Upsert on the id, exactly as the PostgreSQL branch above does.
        # A conflict on any OTHER unique column then raises, which is
        # what a duplicate identifier should do.
        placeholders = ", ".join(placeholder for _ in row)
        updates = ", ".join(f"{c} = excluded.{c}" for c in columns_list if c != "id")
        sql = (
            f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders}) "
            + (f"ON CONFLICT (id) DO UPDATE SET {updates}" if updates
               else "ON CONFLICT (id) DO NOTHING")
        )
    else:
        placeholders = ", ".join(placeholder for _ in row)
        sql = (
            f"INSERT OR REPLACE INTO {table_name} "
            f"({columns}) VALUES ({placeholders})"
        )

    _execute(conn, sql, values)
    _commit(conn)
    return row.get("id")


def fetch_all(
    conn: Any,
    table: str,
    **where: Any,
) -> list[dict[str, Any]]:
    """Fetch every row from `table`, optionally filtered by equality."""
    _check_table(table)

    table_name = _table_name(conn, table)
    sql = f"SELECT * FROM {table_name}"
    values: tuple[Any, ...] = ()

    if where:
        placeholder = _placeholder(conn)
        import member_crypto
        parts, params = [], []
        for column, value in where.items():
            index = member_crypto.blind_index(value) if (table, column) == ("Account", "phone") else None
            if index:
                # sec-enc: an encrypted phone never equals its plain value; match the blind index too.
                parts.append(f"(phone = {placeholder} OR phone_index = {placeholder})")
                params += [value, index]
            else:
                parts.append(f"{column} = {placeholder}")
                params.append(value)
        sql += " WHERE " + " AND ".join(parts)
        values = tuple(params)

    cur = _execute(conn, sql, values)
    import member_crypto
    return [member_crypto.open_row(table, _row_to_dict(row)) for row in cur.fetchall()]  # sec-enc


def fetch_page(
    conn: Any,
    table: str,
    *,
    page: int = 1,
    page_size: int = 50,
    order_by: tuple[str, ...] = ("id",),
    descending: bool = False,
    **where: Any,
) -> dict[str, Any]:
    """Return one stable, bounded page of equality-filtered rows.

    Identifiers are validated before interpolation; all values use parameters.
    The extra row is fetched only to determine whether another page exists.
    """
    import re
    _check_table(table)
    if type(page) is not int or not 1 <= page <= 10000:
        raise ValueError("page must be between 1 and 10000")
    if type(page_size) is not int or not 1 <= page_size <= 100:
        raise ValueError("page_size must be between 1 and 100")
    if not isinstance(order_by, tuple) or not order_by or any(
        type(column) is not str or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", column)
        for column in order_by
    ):
        raise ValueError("invalid order_by columns")
    if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", column) for column in where):
        raise ValueError("invalid filter column")
    placeholder = _placeholder(conn)
    sql = f"SELECT * FROM {_table_name(conn, table)}"
    values: list[Any] = []
    if where:
        import member_crypto
        parts = []
        for column, value in where.items():
            index = member_crypto.blind_index(value) if (table, column) == ("Account", "phone") else None
            if index:
                parts.append(f"(phone = {placeholder} OR phone_index = {placeholder})")
                values.extend((value, index))
            else:
                parts.append(f'"{column}" = {placeholder}')
                values.append(value)
        sql += " WHERE " + " AND ".join(parts)
    direction = " DESC" if descending else " ASC"
    sql += " ORDER BY " + ", ".join(f'"{column}"{direction}' for column in order_by)
    sql += f" LIMIT {placeholder} OFFSET {placeholder}"
    values.extend((page_size + 1, (page - 1) * page_size))
    import member_crypto
    rows = [member_crypto.open_row(table, _row_to_dict(row))
            for row in _execute(conn, sql, tuple(values)).fetchall()]
    return {"rows": rows[:page_size], "page": page,
            "page_size": page_size, "has_more": len(rows) > page_size}


def fetch_one(
    conn: Any,
    table: str,
    **where: Any,
) -> dict[str, Any] | None:
    """Fetch the first row matching `where`, or None."""
    rows = fetch_all(conn, table, **where)
    return rows[0] if rows else None


def delete_row(conn: Any, table: str, row_id: str) -> None:
    """Delete one row from `table` by id. No-op if it doesn't exist."""
    _check_table(table)
    note_write(table)

    table_name = _table_name(conn, table)
    placeholder = _placeholder(conn)
    _execute(
        conn,
        f"DELETE FROM {table_name} WHERE id = {placeholder}",
        (row_id,),
    )
    _commit(conn)


def json_field(value: Any) -> str:
    """Serialize a list/dict value for one of the schema's *_json columns."""
    return json.dumps(value)


def load_json_field(value: str | None, default: Any = None) -> Any:
    """Deserialize a *_json column value read back from a row."""
    if value is None:
        return default
    return json.loads(value)


BGV_STATUSES = ('declared', 'pending', 'verified', 'partially_verified', 'unverifiable', 'skipped')


def widen_bgv_status(conn):
    """Let User.bgv_status also hold 'skipped' (launch_controls) on a database made before it existed.
    Once at startup, idempotent; only the CHECK changes, never a row."""
    allowed = '(' + ', '.join("'" + value + "'" for value in BGV_STATUSES) + ')'
    if _is_postgres_connection(conn):
        query = ("SELECT conname, pg_get_constraintdef(oid) AS definition FROM pg_constraint "
                 "WHERE conrelid=to_regclass('\"User\"') AND contype='c'")
        def old_checks():
            return [r for r in conn.execute(query).fetchall()
                    if 'bgv_status' in r['definition'] and "'unverifiable'" in r['definition'] and "'skipped'" not in r['definition']]
        if not old_checks():
            _commit(conn)
            return
        with conn.transaction():
            conn.execute('LOCK TABLE "User" IN ACCESS EXCLUSIVE MODE')
            for row in old_checks():
                name = '"' + row['conname'].replace('"', '""') + '"'
                conn.execute('ALTER TABLE "User" DROP CONSTRAINT ' + name)
                conn.execute('ALTER TABLE "User" ADD CONSTRAINT ' + name + ' CHECK (bgv_status IN ' + allowed + ')')
        _commit(conn)
        return
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='User'").fetchone()
    if not row or "'skipped'" in row['sql'] or "'unverifiable'" not in row['sql']:
        return
    # Nearly every table references User, so it is not rebuilt: SQLite's documented way to relax a
    # CHECK is to edit its stored declaration (no row is read or written).
    sql = re.sub(r"(bgv_status\s+IN\s*)\([^)]*\)", lambda found: found.group(1) + allowed, row['sql'])
    if sql == row['sql']:
        raise RuntimeError('Unrecognised User.bgv_status constraint; no changes made.')
    _commit(conn)
    version = conn.execute('PRAGMA schema_version').fetchone()[0]
    conn.execute('PRAGMA writable_schema=ON')
    try:
        conn.execute("UPDATE sqlite_master SET sql=? WHERE type='table' AND name='User'", (sql,))
        conn.execute(f'PRAGMA schema_version={int(version) + 1}')
        _commit(conn)
    finally:
        conn.execute('PRAGMA writable_schema=OFF')


def widen_contact_channels(conn):
    """Add Facebook/Snapchat to the existing channel check without losing rows.

    Run once at startup, idempotently. This does not approve any request or
    change the mutual agreement/recipient consent requirements.
    """
    if _is_postgres_connection(conn):
        query="SELECT conname, pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE conrelid=to_regclass('\"ContactRequest\"') AND contype='c'"
        def old_checks():
            return [r for r in conn.execute(query).fetchall() if 'channel' in r['definition'] and "'phone'" in r['definition'] and "'facebook'" not in r['definition']]
        # init_db is called per request; already upgraded databases must not
        # acquire an exclusive table lock just to read a screen.
        if not old_checks():
            _commit(conn)
            return
        with conn.transaction():
            conn.execute('LOCK TABLE "ContactRequest" IN ACCESS EXCLUSIVE MODE')
            for row in old_checks():
                name='"'+row['conname'].replace('"','""')+'"'
                conn.execute('ALTER TABLE "ContactRequest" DROP CONSTRAINT '+name)
                conn.execute('ALTER TABLE "ContactRequest" ADD CONSTRAINT '+name+" CHECK (channel IN ('phone','whatsapp','instagram','linkedin','facebook','snapchat'))")
        _commit(conn)
        return
    row=conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='ContactRequest'").fetchone()
    if not row or "'facebook'" in row['sql']:
        return
    import re
    sql=re.sub(r"channel IN \([^)]*\)", "channel IN ('phone','whatsapp','instagram','linkedin','facebook','snapchat')",row['sql'])
    if sql==row['sql']:
        raise RuntimeError('Unrecognised ContactRequest channel constraint; no changes made.')
    sql=sql.replace('"ContactRequest"','"ContactRequest_channels_new"',1)
    if 'ContactRequest_channels_new' not in sql:
        raise RuntimeError('Unrecognised ContactRequest table declaration; no changes made.')
    # No table references ContactRequest; retain all columns, indexes and triggers.
    columns=','.join('"'+c['name'].replace('"','""')+'"' for c in conn.execute('PRAGMA table_info("ContactRequest")'))
    extras=[r['sql'] for r in conn.execute("SELECT sql FROM sqlite_master WHERE tbl_name='ContactRequest' AND type IN ('index','trigger') AND sql IS NOT NULL")]
    with conn:
        conn.execute('SAVEPOINT contact_channels')
        try:
            conn.execute(sql)
            conn.execute(f'INSERT INTO "ContactRequest_channels_new" ({columns}) SELECT {columns} FROM "ContactRequest"')
            conn.execute('DROP TABLE "ContactRequest"')
            conn.execute('ALTER TABLE "ContactRequest_channels_new" RENAME TO "ContactRequest"')
            for statement in extras:
                conn.execute(statement)
            conn.execute('RELEASE contact_channels')
        except Exception:
            conn.execute('ROLLBACK TO contact_channels')
            conn.execute('RELEASE contact_channels')
            raise
