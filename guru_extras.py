"""guru-batch extras: date-prep checklist (C) and reply feedback (F). Both are private
to their owner: no route ever returns another member's rows, and a partner can never
read them. Feedback stores a reference to the reply (its timestamp and topic), never
the message text. "Delete all my Guru data" removes both (purge()).

GET/PUT /api/v1/guru/checklist   ticks for the member's current date (active lock-in)
POST    /api/v1/guru/feedback    thumbs up/down (+ optional short reason) on one Guru reply
feedback_summary()               owner-only admin counts per topic, no text
"""
from __future__ import annotations

import json
import time
import uuid

import auth_sessions
import db
from api_contract import ApiError

CHECKLIST = (
    ('arrive', 'Plan to arrive on time'),
    ('venue', 'Check the venue and time'),
    ('friend', 'Tell a friend where you will be'),
    ('boundaries', 'Know your boundaries before you go'),
    ('phone', 'Keep your phone away during the date'),
    ('home', 'Plan how you will get home'),
)
CHECKLIST_KEYS = tuple(k for k, _ in CHECKLIST)
RATINGS = ('up', 'down')
REASON_MAX = 140


def _active_lockin(conn, uid):
    rows = auth_sessions.sql(conn, 'SELECT id FROM "LockIn" WHERE (user_a=? OR user_b=?) AND status=?', (uid, uid, 'active')).fetchall()
    return rows[0]['id'] if len(rows) == 1 else None


def checklist(conn, uid) -> dict:
    scope = _active_lockin(conn, uid)
    if not scope:
        return {'available': False, 'items': []}
    row = db.fetch_one(conn, 'GuruChecklist', id=uid + ':' + scope)
    ticks = db.load_json_field(row['ticks_json'], {}) if row else {}
    return {'available': True, 'items': [{'key': k, 'label': label, 'done': bool(ticks.get(k))} for k, label in CHECKLIST]}


def save_checklist(conn, uid, body) -> dict:
    if not isinstance(body, dict) or set(body) != {'ticks'} or not isinstance(body['ticks'], dict):
        raise ApiError('validation_error', 'Send your checklist ticks.', 400)
    ticks = body['ticks']
    if set(ticks) - set(CHECKLIST_KEYS) or not all(isinstance(v, bool) for v in ticks.values()):
        raise ApiError('validation_error', 'Tick only the listed items.', 400)
    scope = _active_lockin(conn, uid)
    if not scope:
        raise ApiError('unavailable', 'The checklist opens when you have a date planned.', 409)
    rid = uid + ':' + scope
    with auth_sessions.transaction(conn):
        row = db.fetch_one(conn, 'GuruChecklist', id=rid)
        merged = {**(db.load_json_field(row['ticks_json'], {}) if row else {}), **ticks}
        db.insert_row(conn, 'GuruChecklist', {'id': rid, 'user_id': uid, 'scope_id': scope,
                                              'ticks_json': json.dumps(merged, sort_keys=True), 'updated_at': int(time.time())})
    return checklist(conn, uid)


def save_feedback(conn, uid, body, history) -> dict:
    """history: this member's own private Guru history (already decrypted by the caller)."""
    if not isinstance(body, dict) or not {'message_at', 'rating'} <= set(body) or set(body) - {'message_at', 'rating', 'reason'}:
        raise ApiError('validation_error', 'Choose thumbs up or down for a reply.', 400)
    at, rating, reason = body['message_at'], body['rating'], body.get('reason') or ''
    if rating not in RATINGS:
        raise ApiError('validation_error', 'Choose thumbs up or down.', 400)
    if not isinstance(reason, str) or len(reason.strip()) > REASON_MAX:
        raise ApiError('validation_error', f'Keep the reason under {REASON_MAX} characters.', 400)
    reply = next((m for m in history if m.get('role') == 'guru' and m.get('at') == at), None) if isinstance(at, str) else None
    if not reply:
        raise ApiError('not_found', 'That reply is no longer in your conversation.', 404)
    rid = 'gf_' + uuid.uuid5(uuid.NAMESPACE_URL, uid + '|' + at).hex[:24]   # one rating per reply; a second tap updates it
    with auth_sessions.transaction(conn):
        db.insert_row(conn, 'GuruFeedback', {'id': rid, 'user_id': uid, 'topic': str(reply.get('topic') or '')[:40],
                                             'mode': 'ai' if reply.get('mode') == 'ai' else 'guided', 'message_at': at,
                                             'rating': rating, 'reason': reason.strip() or None, 'created_at': int(time.time())})
    return {'saved': True, 'message_at': at, 'rating': rating}


def my_feedback(conn, uid) -> dict:
    """{message_at: rating} for the member's own replies (shown on their bubbles)."""
    return {r['message_at']: r['rating'] for r in db.fetch_all(conn, 'GuruFeedback', user_id=uid)}


def purge(conn, uid):
    for table in ('GuruChecklist', 'GuruFeedback'):
        auth_sessions.sql(conn, f'DELETE FROM "{table}" WHERE user_id = ?', (uid,))


def feedback_summary(conn) -> list[dict]:
    """Owner view: counts per topic and reply mode. No message text, no member ids."""
    rows = auth_sessions.sql(conn, 'SELECT topic, mode, rating, COUNT(*) AS n FROM "GuruFeedback" GROUP BY topic, mode, rating').fetchall()
    summary = {}
    for r in rows:
        item = summary.setdefault((r['topic'], r['mode']), {'topic': r['topic'], 'mode': r['mode'], 'helpful': 0, 'not_helpful': 0})
        item['helpful' if r['rating'] == 'up' else 'not_helpful'] += int(r['n'])
    return sorted(summary.values(), key=lambda x: (x['topic'], x['mode']))
