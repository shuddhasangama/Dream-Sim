"""next-fixes item 9 (owner, 2 Dec): why a dating member has no match this week, decided on the server.

The Week screen used to tell every member with an empty week "Nobody fit both your REACH and theirs", even a
member who was verified on Wednesday: week_service.reciprocal_offer holds anyone who enters after this week's
matching until next week, so their filters had nothing to do with it. reason() names the real cause, and
next_matches() gives the exact checkpoint (week, day, hour) the client formats in IST (dates.weekMoment).

Codes, most specific first:
  not_verified     verification has not finished (dating needs it)
  city_not_ready   the member's city is not open, or matching there is paused
  joined_late      verified after this week's matching ran (Monday 12:00): first matches come next week
  filters          matching ran for them, and nobody fit both REACH filters
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import clock as clock_module

COPY = {
    'not_verified': 'Your verification is still running. Matches start the week after it is approved.',
    'city_not_ready': 'Matching is not open in your city yet. We will tell you when it starts.',
    'joined_late': "You joined after this week's matching ran on Monday at 12:00. Your first matches arrive next week.",
    'filters': 'Nobody fit both your REACH filters and theirs this week.',
}


def _verified_clock(stats: dict[str, Any]):
    raw = stats.get('verified_at')
    if not isinstance(raw, str) or not raw:
        return None
    try:
        moment = datetime.fromisoformat(raw.replace('Z', '+00:00'))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    from zoneinfo import ZoneInfo
    return clock_module.real_time_clock(moment.astimezone(ZoneInfo('Asia/Kolkata')))


def city_open(conn, city) -> bool:
    import launch_cities
    entry = launch_cities.find(city) if city else None
    if not entry or not entry.get('enabled'):
        return False
    import db
    row = db.fetch_one(conn, 'DiscoveryMarket', id=entry['code'])     # the admin Markets page's pause switch
    return not (row and row.get('paused'))


def reason(conn, user: dict[str, Any], now) -> dict[str, Any]:
    stats = user.get('stats') or {}
    if not __import__('launch_controls').cleared(user.get('bgv_status')):
        why = 'not_verified'
    elif not city_open(conn, user.get('city') or stats.get('city')):   # from_user_row lifts city out of stats
        why = 'city_not_ready'
    else:
        verified = _verified_clock(stats)
        matching_ran = clock_module.checkpoint(now.week, clock_module.MATCH_1_REVEAL)
        why = 'joined_late' if verified is not None and verified >= matching_ran else 'filters'
    # `why`, not `code`: these are reasons, not error codes (tools/error_codes.py reads `code = '…'` as an error code).
    return {'code': why, 'message': COPY[why], 'review_reach': why == 'filters'}


def next_matches(now) -> dict[str, Any]:
    """The next Match 1 reveal: this Monday 12:00 if it has not happened yet, else next Monday's."""
    day, hour = clock_module.MATCH_1_REVEAL
    week = now.week if now < clock_module.checkpoint(now.week, clock_module.MATCH_1_REVEAL) else now.week + 1
    return {'week': week, 'day': day, 'hour': hour}
