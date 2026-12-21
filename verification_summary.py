"""signup-pay (owner, 1 Dec): GET /api/v1/verification/summary, everything the Verification screen
shows in ONE request: background checks, DigiLocker, the background-check plan, liveness, the face
check, the avatar and the verification payment.

Opening Verification made 7 requests. Each was fast on the server (about 5 ms on local
PostgreSQL), but on a phone each is a full mobile round trip and only ~6 run at once, so the
screen waited about 2 s behind a loader. This reads the SAME stored state through the SAME route
handlers (same auth, ownership and shapes), inside one request. No provider is called on screen
open; provider refreshes stay in the worker or on an explicit member action.

A part that fails is returned as {"error": {"code", "message"}} and never fails the whole summary,
so one slow or broken part cannot blank the screen (the app shows that card's own state).
"""
from __future__ import annotations

from flask import current_app, jsonify

from api_contract import ApiError

PARTS = {
    'checks': '/api/v1/verification',
    'digilocker': '/api/v1/verification/digilocker',
    'plan': '/api/v1/verification/plan',
    'liveness': '/api/v1/verification/liveness',
    'face': '/api/v1/profile/liveness',
    'avatar': '/api/v1/profile/avatar',
    'payment': '/api/v1/verification/payment',
    'status': '/api/v1/verification/status',     # quick-fixes bugs 5 + 6: one source of truth for the steps
}
FACE_FALLBACK = '/api/v1/profile/face-match'   # older face check, as the app's faceMatch.load() does


def _read(path):
    from werkzeug.exceptions import HTTPException
    adapter = current_app.url_map.bind('localhost')
    try:
        endpoint, args = adapter.match(path, method='GET')
    except HTTPException as missing:
        raise ApiError('not_found', 'Not available in this build.', missing.code or 404) from None
    response = current_app.make_response(current_app.view_functions[endpoint](**args))
    body = response.get_json(silent=True) or {}
    if response.status_code >= 400:
        error = body.get('error') or {}
        raise ApiError(error.get('code') or 'unavailable', error.get('message') or 'Not available right now.', response.status_code)
    return body.get('data') if isinstance(body, dict) and 'data' in body else body


def register(api, get_db):
    @api.get('/verification/summary')
    def verification_summary():
        out = {}
        for key, path in PARTS.items():
            try:
                out[key] = _read(path)
            except ApiError as error:
                if error.status in (401,) or error.code in ('authentication_required', 'app_session_required'):
                    raise                                   # a refused session is the whole answer
                if key == 'face' and error.status in (404, 503):
                    try:
                        out[key] = _read(FACE_FALLBACK); continue
                    except ApiError as fallback:
                        error = fallback
                out[key] = {'error': {'code': error.code, 'message': error.message}}
        # Fix 1: whether Vision, Stats and Chemistry are saved, so Verification never shows "waiting for our
        # team" to a member who still has a profile step to finish. Read only; never fails the summary.
        try:
            from flask import g
            import self_signup
            out['signup'] = self_signup.progress(get_db(), g.api_user['user_id'])
        except Exception:   # noqa: BLE001 - the screen works without it (the app re-checks before every step)
            out['signup'] = {'error': {'code': 'unavailable', 'message': 'Not available right now.'}}
        return jsonify(out)
