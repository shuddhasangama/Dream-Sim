"""Suite-wide guards for mistakes that only show up on someone else's machine.

WHY THIS EXISTS
===============
2026-09-04: a test opened a SQLite connection to a temp file and never
closed it. On Linux an open file unlinks fine, so the suite passed. On
Windows the file is locked, TemporaryDirectory.cleanup() raises
PermissionError [WinError 32], and TWELVE tests failed at teardown — none
of them for the reason they were written to check.

That class of bug cannot be caught by reading the diff, because the code
is correct on the machine it was written on. So it is caught here instead:
any test that leaves a file-backed SQLite connection open fails, on every
platform, immediately, naming itself.

An in-memory connection locks nothing and is left alone.
"""

from __future__ import annotations

import sqlite3
import os

import pytest

# The application is imported with secure auth on and no emulator routes
# registered. Legacy route integration tests opt into the local harness in
# their own fixture; startup tests clear these values in child processes.
os.environ.setdefault("SECRET_KEY", "local-test-only-secret-key-at-least-32-characters")
os.environ["AUTH_ENABLED"] = "1"
# speed-verify: the REACH pool cache is per process; every test gets a fresh database with the
# same member ids, so the suite runs uncached (exactly the previous behaviour). test_speed_server.py
# switches it on to test the cache itself.
os.environ.setdefault("DHASHU_REACH_CACHE_SECONDS", "0")
os.environ["AUTH_PUBLIC_ORIGIN"] = "https://localhost"
# MSG91 is the primary OTP provider (auth_delivery.configured); synthetic,
# non-credential placeholders so secure startup passes. Nothing is ever sent:
# tests that exercise delivery patch auth_delivery.
os.environ["MSG91_AUTH_KEY"] = "test-only-not-a-credential"
os.environ["MSG91_TEMPLATE_ID"] = "0" * 24
os.environ.pop("DHASHU_SMS_PROVIDER", None)
os.environ.pop("DHASHU_LOCAL_HARNESS", None)
# dec3 phone fixes (A5): the live face check runs its provider call inline in the member's request. Route tests
# must never reach Signzy, so the suite keeps the worker-only path; test_dec3_signzy_credits.py turns it on with a
# fake client to test the inline run itself.
os.environ["DHASHU_LIVENESS_INLINE"] = "0"
# bgv_switch: background verification is OFF by default this release. The suite describes the behaviour with it on.
os.environ["DHASHU_BGV_ENABLED"] = "1"

_TRACKED: list[tuple[str, sqlite3.Connection]] = []
_REAL_CONNECT = sqlite3.connect


def _tracking_connect(*args, **kwargs):
    conn = _REAL_CONNECT(*args, **kwargs)
    target = str(args[0]) if args else str(kwargs.get("database", "?"))
    _TRACKED.append((target, conn))
    return conn


@pytest.fixture(autouse=True)
def _no_leaked_sqlite_connections():
    """Fail any test that leaves a file-backed SQLite connection open.

    Checked after the test's own cleanups have run, which is exactly when
    Windows would try to delete the file and find it locked.
    """
    start = len(_TRACKED)
    sqlite3.connect = _tracking_connect
    try:
        yield
    finally:
        sqlite3.connect = _REAL_CONNECT

    leaked = []
    for target, conn in _TRACKED[start:]:
        if target in (":memory:", "?") or target.startswith("file::memory:"):
            continue  # nothing on disk to lock
        try:
            conn.execute("SELECT 1")
        except sqlite3.ProgrammingError:
            continue  # closed, as it should be
        except sqlite3.Error:
            continue  # unusable for some other reason; not a lock
        leaked.append(target)
        conn.close()  # so one failure does not cascade into every later test

    del _TRACKED[start:]

    if leaked:
        pytest.fail(
            "SQLite connection left open: " + ", ".join(sorted(set(leaked))) + "\n"
            "On Windows this locks the file and the temp directory cannot be "
            "deleted, failing at teardown rather than on the assertion.\n"
            "Fix: self.addCleanup(conn.close) when you open it."
        )


@pytest.fixture(autouse=True)
def _fresh_circuit_breakers():
    """c-resilience: breakers are per process. Tests that simulate provider
    outages must not leave a breaker open for the next test."""
    import client_ip
    import resilience, alerts
    resilience.reset_all(); alerts.reset(); client_ip.reset()
    yield
    resilience.reset_all(); alerts.reset(); client_ip.reset()


@pytest.fixture(autouse=True)
def _no_otp_response_padding(monkeypatch):
    """sec-session pads OTP-request responses to 600 ms so timing cannot reveal
    accounts. The suite turns the padding off for speed; test_sec_session.py
    turns it back on to test it."""
    monkeypatch.setenv('DHASHU_OTP_MIN_RESPONSE_MS', '0')


@pytest.fixture(autouse=True)
def _fresh_read_budgets():
    """security Part 4: the in-memory read counters (rate_budgets.READS) start empty for every
    test, as they do for every new server process; write counters live in each test's database."""
    try:
        import rate_budgets
        rate_budgets.reset()
    except Exception:   # noqa: BLE001 - a test that never imports the app
        pass
    yield


@pytest.fixture(autouse=True)
def _signzy_probe_never_calls_signzy(monkeypatch):
    """dec3 (P0): signzy_guard.record() now confirms an authentication failure with the guard's own
    probe before it pauses every member. Tests never reach Signzy: by default the stub answers 'auth'
    (Signzy refuses the key), so a 401 still pauses as before. Tests about request-scoped refusals
    patch PROBE to 'ok' / 'unreachable' themselves."""
    try:
        import signzy_guard
    except Exception:   # noqa: BLE001 - a test that never imports the app
        yield
        return
    monkeypatch.setattr(signzy_guard, 'PROBE', lambda cfg: 'auth')
    yield
