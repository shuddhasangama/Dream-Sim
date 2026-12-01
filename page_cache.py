"""perf-pagecache (Adithya) + adithya-merge: the per-request page-context cache, and its one rule.

A page request reads the same things several times (the signed-in member, their display name,
milestones, whether REACH is locked: route guards, then the template's context processor).
app.py keeps each value on flask.g for the rest of that request.

The rule, shared with the REACH cache (reach_cache.py):
- only GET/HEAD requests keep values (a POST always reads fresh);
- EVERY write through the shared helpers (db.insert_row, db.delete_row, auth_sessions.sql) goes
  through db.note_write(), which clears the REACH cache for that table AND this request's page
  values. So a write followed by a read in the same request never sees the old value.
Nothing is shared between requests or members; it lives on flask.g only.
"""
from flask import g, has_request_context, request

KEYS = ('_cached_current_user', '_cached_display_names', '_cached_milestones', '_cached_reach_locked')


def enabled() -> bool:
    return has_request_context() and request.method in ('GET', 'HEAD')


def clear() -> None:
    if has_request_context():
        for key in KEYS:
            g.pop(key, None)
