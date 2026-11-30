"""speed-verify: a short per-member cache of the REACH pool (who REACH counts for a member).

REACH rebuilt the whole pool from every member on every request (docs/SCALING.md: the
slowest endpoint). The pool is now kept for a few seconds per member and process.
- keyed by a fingerprint of the member's own row: their own profile or preference change
  is a different key, so it is never served stale;
- cleared for everyone whenever a table the pool depends on is written through the db
  helpers (members, accounts/deletion, discovery markets/decisions/blocks, matches,
  lock-ins, work checks), and for both members on a discovery decision;
- bounded by DHASHU_REACH_CACHE_SECONDS (default 15, 0 = off, max 120). Raw SQL writes
  elsewhere are covered by that short expiry.
Matching rules are unchanged: the cached value is exactly what reach_pool() computed.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time

WATCHED = {'User', 'Account', 'DeletionRecord', 'DiscoveryMarket', 'DiscoveryDecision', 'DiscoveryBlock',
           'Match', 'LockIn', 'WorkVerification', 'MatchCheck'}
MAX_ENTRIES = 5000
_store: dict[str, tuple[float, str, object]] = {}
_lock = threading.Lock()


def ttl() -> int:
    try:
        return max(0, min(120, int(os.environ.get('DHASHU_REACH_CACHE_SECONDS', '15'))))
    except ValueError:
        return 15


def fingerprint(user: dict) -> str:
    return hashlib.sha256(json.dumps(user, sort_keys=True, default=str).encode('utf-8')).hexdigest()


def get(uid: str, key: str):
    if not ttl():
        return None
    with _lock:
        hit = _store.get(uid)
        if not hit or hit[0] < time.monotonic() or hit[1] != key:
            return None
        return hit[2]


def put(uid: str, key: str, value) -> None:
    seconds = ttl()
    if not seconds:
        return
    with _lock:
        if len(_store) >= MAX_ENTRIES:
            _store.clear()
        _store[uid] = (time.monotonic() + seconds, key, value)


def invalidate(*uids: str) -> None:
    with _lock:
        for uid in uids:
            _store.pop(uid, None)


def clear() -> None:
    with _lock:
        _store.clear()


def table_written(table: str) -> None:
    if table in WATCHED and _store:
        clear()
