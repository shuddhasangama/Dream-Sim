"""prd-waitlist: single-use, expiring invite codes for waitlist entries.

- One code per waitlist entry and city (market). The code is shown once to the owner (and
  optionally sent by SMS); only its keyed hash is stored (WAITLIST_HASH_KEY, same as the
  waitlist contact hashes). A new invite for the same entry retires the older ones.
- Codes expire after DHASHU_WAITLIST_INVITE_DAYS (default 30, 1-365) and can be used once.
- Status for the owner: pending (made, not sent), sent, used, expired, revoked.
- Sending is OFF unless DHASHU_WAITLIST_INVITES_SEND=1 and MSG91 has an invite template
  (MSG91_AUTH_KEY + MSG91_INVITE_TEMPLATE_ID). The phone number is typed by the owner at
  send time and never stored. Otherwise the owner copies the link. (No email provider.)
- Redemption: a signed-in new member redeems the code; the account is linked to the
  waitlist entry (WaitlistEntry.user_id, status accepted). Every failure answers the same
  way, and nothing here ever says whether a contact is on the waitlist. The public check
  and redeem routes are rate limited (abuse_guard + auth_sessions.throttle on hashes).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import auth_sessions
import launch_cities
import db
import waitlist_service as service
from api_contract import ApiError

ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'   # no 0/O, 1/I/L: easy to read out and type
CODE_LENGTH = 10
INVALID = 'This invite code is not valid or has expired.'
DAY = 86400


def invite_days() -> int:
    try:
        value = int(os.getenv('DHASHU_WAITLIST_INVITE_DAYS', '30'))
    except ValueError:
        return 30
    return min(max(value, 1), 365)


def sending_enabled() -> bool:
    return (os.getenv('DHASHU_WAITLIST_INVITES_SEND') == '1'
            and bool(os.getenv('MSG91_AUTH_KEY', '').strip())
            and bool(re.fullmatch(r'[a-fA-F0-9]{24}', os.getenv('MSG91_INVITE_TEMPLATE_ID', ''))))


def normalize(code) -> str | None:
    if not isinstance(code, str):
        return None
    value = re.sub(r'[\s-]', '', code).upper()
    return value if len(value) == CODE_LENGTH and all(c in ALPHABET for c in value) else None


def code_hash(code: str) -> str:
    return service.digest('invite:' + code)


def new_code() -> str:
    return ''.join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def pretty(code: str) -> str:
    return code[:5] + '-' + code[5:]


def link(code: str) -> str:
    origin = os.getenv('AUTH_PUBLIC_ORIGIN', '').rstrip('/') or 'https://localhost'
    return origin + '/invite/' + pretty(code)


LINK_PROBLEM = 'Set AUTH_PUBLIC_ORIGIN on dhashu-admin to the public https address of the app (for example https://app.shuddhasangama.org). Until then no invite link can be made; share the code instead.'


def deployed(env=None) -> bool:
    """admin-fixes: a deployed process (Railway or an explicit production setting), where a
    localhost or plain-http invite link would be wrong for the person receiving it."""
    import prod_guard
    env = os.environ if env is None else env
    return prod_guard.production(env) or any(k.startswith('RAILWAY_') and v for k, v in env.items())


def link_problem(env=None) -> str | None:
    """Why no invite link may be shown here, or None. Locally the old localhost fallback stays."""
    env = os.environ if env is None else env
    if not deployed(env):
        return None
    origin = urllib.parse.urlsplit(env.get('AUTH_PUBLIC_ORIGIN', '').strip())
    host = (origin.hostname or '').lower()
    if origin.scheme != 'https' or not host or host in ('localhost', '127.0.0.1', '::1') or host.endswith('.localhost'):
        return LINK_PROBLEM
    return None


SETTINGS = (('WAITLIST_HASH_KEY', 'the invite-code hash key (32 characters or more)'),
            ('WAITLIST_ENCRYPTION_KEY', 'the waitlist encryption key'))


def missing_settings(env=None) -> list[dict]:
    """admin-fixes: settings the invite page needs that are missing or unusable on this service."""
    env = os.environ if env is None else env
    out = []
    for name, what in SETTINGS:
        value = env.get(name, '')
        if not value or (name == 'WAITLIST_HASH_KEY' and len(value) < 32):
            out.append({'setting': name, 'message': f'Set {name} on dhashu-admin ({what}) to create invites.'})
    return out


def status_of(row, now=None) -> str:
    now = int(time.time()) if now is None else now
    if row['status'] in ('used', 'revoked'):
        return row['status']
    if row['expires_at'] <= now:
        return 'expired'
    return row['status']   # pending | sent


def _audit(conn, target, action, actor):
    auth_sessions.sql(conn, 'INSERT INTO "WaitlistAudit" (id,target_id,action,actor,created_at) VALUES (?,?,?,?,?)',
                      (str(uuid.uuid4()), target, action, actor, service.stamp()))


def masked_contact(entry) -> str:
    """For the owner's list only: "Asha R. · as•••@gmail.com" (first name and last initial, masked
    email). Never the full contact. full-journey (admin fix 4): an entry the admin service cannot
    open says why (the waitlist key is missing on dhashu-admin) instead of a bare "—"."""
    try:
        data = json.loads(service.cipher().decrypt(entry['protected_data'].encode()))
    except Exception:   # noqa: BLE001 - never the raw value; the reason only
        import os
        return ('Contact hidden: set WAITLIST_ENCRYPTION_KEY on dhashu-admin to see it masked'
                if not os.environ.get('WAITLIST_ENCRYPTION_KEY') else 'Contact unreadable with the current key')
    email = str(data.get('email') or '')
    local, _, domain = email.partition('@')
    masked = (local[:2] + '•••@' + domain) if domain else ''
    words = str(data.get('name') or '').split()
    who = (words[0][:30] + (' ' + words[-1][0] + '.' if len(words) > 1 else '')) if words else ''
    return ' · '.join(x for x in (who, masked) if x) or 'No contact given'


def create(conn, entry_id: str, actor: str, *, now=None) -> dict:
    """A new single-use code for one waitlist entry. Returns the code ONCE."""
    now = int(time.time()) if now is None else now
    if not isinstance(actor, str) or not actor.strip():
        raise ValueError('Operator required.')
    with auth_sessions.transaction(conn):
        entry = db.fetch_one(conn, 'WaitlistEntry', id=entry_id)
        if not entry:
            raise LookupError('Waitlist entry not found.')
        if entry['status'] in ('accepted', 'withdrawn') or entry['user_id']:
            raise ValueError('This person has already joined or withdrawn.')
        # Older live codes for this entry stop working.
        old = auth_sessions.sql(conn, '''SELECT id FROM "WaitlistInvite" WHERE entry_id = ? AND status IN ('pending','sent')''',
                                (entry_id,)).fetchall()
        for row in old:
            auth_sessions.sql(conn, '''UPDATE "WaitlistInvite" SET status = 'revoked' WHERE id = ?''', (row['id'],))
            _audit(conn, row['id'], 'invite:revoked', actor)
        replaced = len(old)
        code = new_code()
        invite_id = str(uuid.uuid4())
        expires = now + invite_days() * DAY
        auth_sessions.sql(conn, '''INSERT INTO "WaitlistInvite"
            (id, code_hash, entry_id, market_id, status, created_by, created_at, expires_at)
            VALUES (?, ?, ?, ?, 'pending', ?, ?, ?)''',
                          (invite_id, code_hash(code), entry_id, entry['market_id'], actor, now, expires))
        if entry['status'] != 'invited':
            auth_sessions.sql(conn, '''UPDATE "WaitlistEntry" SET status = 'invited' WHERE id = ?''', (entry_id,))
        _audit(conn, invite_id, 'invite:create', actor)
        problem = link_problem()
        if not problem and good_origin():
            _audit(conn, invite_id, LINK_OK, actor)       # waitlist-polish: the link had a real address
    return {'invite_id': invite_id, 'entry_id': entry_id, 'code': pretty(code), 'link': None if problem else link(code),
            'link_problem': problem, 'expires_at': expires, 'status': 'pending', 'can_send': sending_enabled(),
            'replaced': replaced}


class SettingMissing(RuntimeError):
    """A setting this service needs is not set. The message names it; never a raw key error."""


def send_sms(phone: str, code: str) -> None:
    """MSG91 Flow (transactional template) with the code and link as variables."""
    import resilience
    body = json.dumps({'template_id': os.environ['MSG91_INVITE_TEMPLATE_ID'], 'short_url': '0',
                       'recipients': [{'mobiles': phone, 'code': pretty(code), 'link': link(code)}]}).encode()
    request = urllib.request.Request('https://control.msg91.com/api/v5/flow', data=body, method='POST',
                                     headers={'authkey': os.environ['MSG91_AUTH_KEY'].strip(),
                                              'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with resilience.call('msg91', urllib.request.urlopen, request, timeout=10) as response:
            result = json.loads(response.read(4096) or b'{}')
    except (urllib.error.URLError, OSError, ValueError, resilience.CircuitOpen):
        raise ApiError('invite_send_failed', 'The SMS could not be sent. Copy the link instead.', 502) from None
    if result.get('type') != 'success':
        raise ApiError('invite_send_failed', 'The SMS could not be sent. Copy the link instead.', 502)


def create_and_send(conn, entry_id: str, actor: str, phone: str | None = None, *, now=None) -> dict:
    """Create a code; when a phone is given and sending is on, text it. The phone is
    used for this one send and never stored or logged."""
    if phone is not None:
        mobile = re.sub(r'[\s-]', '', phone)
        if not re.fullmatch(r'\+91[6-9]\d{9}', mobile):
            raise ValueError('Enter an Indian mobile number as +91XXXXXXXXXX.')
        if not sending_enabled():
            raise ValueError('Sending is switched off. Copy the link instead.')
        if link_problem():
            raise ValueError(LINK_PROBLEM)   # never text a localhost / http link to someone
    missing = missing_settings()
    if missing:
        raise SettingMissing(missing[0]['message'])
    result = create(conn, entry_id, actor, now=now)
    if phone is not None:
        send_sms(mobile.lstrip('+'), normalize(result['code']))
        with auth_sessions.transaction(conn):
            auth_sessions.sql(conn, '''UPDATE "WaitlistInvite" SET status = 'sent', sent_at = ? WHERE id = ? AND status = 'pending' ''',
                              (int(time.time()) if now is None else now, result['invite_id']))
            _audit(conn, result['invite_id'], 'invite:sent_sms', actor)
        result['status'] = 'sent'
    return result


def mark_sent(conn, invite_id: str, actor: str) -> None:
    """The owner shared the link themselves (copied it)."""
    with auth_sessions.transaction(conn):
        row = db.fetch_one(conn, 'WaitlistInvite', id=invite_id)
        if not row:
            raise LookupError('Invite not found.')
        if status_of(row) != 'pending':
            raise ValueError('Only a pending invite can be marked as sent.')
        auth_sessions.sql(conn, '''UPDATE "WaitlistInvite" SET status = 'sent', sent_at = ? WHERE id = ?''', (int(time.time()), invite_id))
        _audit(conn, invite_id, 'invite:sent_manual', actor)


def cancel(conn, invite_id: str, actor: str) -> None:
    """waitlist-polish: the owner cancels a live invite (the code stops working). The person goes back
    to waiting when they have no other live invite. Nothing is deleted."""
    with auth_sessions.transaction(conn):
        row = db.fetch_one(conn, 'WaitlistInvite', id=invite_id)
        if not row:
            raise LookupError('Invite not found.')
        if status_of(row) not in ('pending', 'sent'):
            raise ValueError('Only an invite that is not used or expired can be cancelled.')
        auth_sessions.sql(conn, '''UPDATE "WaitlistInvite" SET status = 'revoked' WHERE id = ? AND status IN ('pending','sent')''', (invite_id,))
        _audit(conn, invite_id, 'invite:cancelled', actor)
        live = auth_sessions.sql(conn, '''SELECT 1 FROM "WaitlistInvite" WHERE entry_id = ? AND status IN ('pending','sent') AND expires_at > ?''',
                                 (row['entry_id'], int(time.time()))).fetchone()
        if not live:
            auth_sessions.sql(conn, '''UPDATE "WaitlistEntry" SET status = 'waiting' WHERE id = ? AND status = 'invited' AND user_id IS NULL''',
                              (row['entry_id'],))


# waitlist-polish item 8: invites made before AUTH_PUBLIC_ORIGIN was set got an https://localhost link.
# The code is still valid but the link is wrong. Never the code or the link is stored: a new invite
# made with a real public address gets an audit marker (LINK_OK); the first time the deployed admin
# sees a real address, ORIGIN_OK records when. A live invite made before that, without the marker, is
# flagged. Locally (not deployed) nothing is flagged.
LINK_OK = 'invite:link_ok'
ORIGIN_OK = 'settings:origin_ok'
WRONG_ADDRESS = 'Link was created with a wrong address; create a new link.'


def good_origin(env=None) -> bool:
    env = os.environ if env is None else env
    return deployed(env) and link_problem(env) is None


def origin_ok_since(conn, *, record=False, env=None):
    """Epoch seconds when the deployed admin first had a real public address (recorded on first sight)."""
    row = auth_sessions.sql(conn, 'SELECT MIN(created_at) AS at FROM "WaitlistAudit" WHERE action = ?', (ORIGIN_OK,)).fetchone()
    at = row['at'] if row else None
    if at is None and record and good_origin(env):
        with auth_sessions.transaction(conn):
            _audit(conn, 'settings', ORIGIN_OK, 'system')
        return int(time.time())
    if at is None:
        return None
    from datetime import datetime
    return int(datetime.fromisoformat(str(at).replace('Z', '+00:00')).timestamp())


def _wrong_address(row, status, ok_ids, since, env=None) -> bool:
    if status not in ('pending', 'sent') or not deployed(env) or row['id'] in ok_ids:
        return False
    return since is None or int(row['created_at']) < since


def _link_ok_ids(conn) -> set:
    return {r['target_id'] for r in auth_sessions.sql(conn, 'SELECT target_id FROM "WaitlistAudit" WHERE action = ?', (LINK_OK,)).fetchall()}


def listing(conn, *, now=None) -> list[dict]:
    """Invites, newest first. waitlist-polish: each says whether it belongs to the test entry and whether
    its link was made with a wrong address. Statuses stay codes here; the page shows plain words."""
    rows = auth_sessions.sql(conn, '''SELECT i.*, e.protected_data, e.status AS entry_status FROM "WaitlistInvite" i
        JOIN "WaitlistEntry" e ON e.id = i.entry_id ORDER BY i.created_at DESC LIMIT 500''').fetchall()
    cities = {m['id']: launch_cities.display(m.get('city', m['id'])) for m in service.markets()}
    ok_ids, since = _link_ok_ids(conn), origin_ok_since(conn)
    out = []
    for r in rows:
        status = status_of(r, now)
        out.append({'invite_id': r['id'], 'entry_id': r['entry_id'], 'city': cities.get(r['market_id'], r['market_id']),
                    'contact': masked_contact(r), 'status': status, 'created_at': r['created_at'],
                    'expires_at': r['expires_at'], 'sent_at': r['sent_at'], 'used_at': r['used_at'],
                    'test_entry': is_test_entry(_private(r)), 'wrong_address': _wrong_address(r, status, ok_ids, since)})
    return out


def _private(entry) -> dict:
    try:
        return json.loads(service.cipher().decrypt(entry['protected_data'].encode()))
    except Exception:   # noqa: BLE001 - unreadable: no grouping, never the raw value
        return {}


is_test_entry = service.is_test_entry   # one rule for the invites page and Admin > Marketing


STATUS_ORDER = {'invited': 0, 'invitation_expired': 1, 'waiting': 2}
# waitlist-polish: how far a person got, most advanced first (the card shows this one).
ADVANCE = {'joined': 0, 'invited': 1, 'invitation_expired': 2, 'waiting': 3}


def person_key(data, row_id):
    """Same name + email, case and spacing ignored (also zero-width / non-breaking spaces)."""
    import unicodedata
    clean = lambda v: unicodedata.normalize('NFKC', str(v or '')).replace('\u200b', '').replace('\ufeff', '')
    email = ''.join(clean(data.get('email')).split()).casefold()
    name = ' '.join(clean(data.get('name')).casefold().split())
    return ('person', name, email) if email else ('row', row_id)


def waiting_entries(conn) -> list[dict]:
    """People waiting. admin-fixes: the same person (same name and email) registered twice shows
    once with the number of registrations (no row is deleted; the invite goes to the oldest
    registration, or the one already invited). The deployment smoke-test entry is marked
    test_entry and listed last."""
    # waitlist-polish (owner, 2 Dec 12:14): one card per PERSON whatever each registration's status was
    # ("Waiting" + "Invited" for the same person showed as two cards). People who joined are listed too
    # ("Joined the app on ..."), without invite buttons. Withdrawn registrations stay out.
    rows = auth_sessions.sql(conn, '''SELECT id, market_id, status, protected_data, created_at, user_id FROM "WaitlistEntry"
        WHERE status IN ('waiting','invited','invitation_expired','accepted') ORDER BY created_at, id LIMIT 500''').fetchall()
    cities = {m['id']: launch_cities.display(m.get('city', m['id'])) for m in service.markets()}
    invites = {}
    for r in auth_sessions.sql(conn, 'SELECT * FROM "WaitlistInvite" ORDER BY created_at DESC').fetchall():
        invites.setdefault(r['entry_id'], []).append(r)
    ok_ids, since = _link_ok_ids(conn), origin_ok_since(conn)
    groups, order = {}, []
    for r in rows:
        data = _private(r)
        key = person_key(data, r['id'])
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append((r, data))
    out = []
    for key in order:
        members = groups[key]
        ids = [m[0]['id'] for m in members]
        mine = sorted((i for e in ids for i in invites.get(e, [])), key=lambda i: i['created_at'], reverse=True)
        used = next((i for i in mine if i['status'] == 'used'), None)
        joined = used or next((m[0] for m in members if m[0]['status'] == 'accepted' or m[0]['user_id']), None)
        live = next((i for i in mine if status_of(i) in ('pending', 'sent')), None)
        expired = next((i for i in mine if status_of(i) == 'expired'), None)
        if joined:
            status = 'joined'
        elif live:
            status = 'invited'
        elif expired or any(m[0]['status'] == 'invitation_expired' for m in members):
            status = 'invitation_expired'
        else:
            status = 'waiting'
        open_rows = [m for m in members if not (m[0]['status'] == 'accepted' or m[0]['user_id'])] or members
        lead = (next((m[0] for m in members if live and m[0]['id'] == live['entry_id']), None)
                or min(open_rows, key=lambda m: (STATUS_ORDER.get(m[0]['status'], 3), m[0]['created_at'], m[0]['id']))[0])
        test = any(is_test_entry(d) for _, d in members)
        item = {'entry_id': lead['id'], 'city': cities.get(lead['market_id'], lead['market_id']), 'status': status,
                'contact': masked_contact(lead), 'created_at': lead['created_at'], 'registrations': len(members),
                'entry_ids': ids, 'test_entry': test, 'invite': None, 'joined_at': None}
        if status == 'joined':
            item['joined_at'] = used['used_at'] if used and used['used_at'] else None
        if live:
            state = status_of(live)
            item['invite'] = {'invite_id': live['id'], 'status': state, 'created_at': live['created_at'], 'expires_at': live['expires_at'],
                              'sent_at': live['sent_at'], 'wrong_address': _wrong_address(live, state, ok_ids, since)}
        out.append(item)
    return [e for e in out if not e['test_entry']] + [e for e in out if e['test_entry']]


def _live(conn, code):
    value = normalize(code)
    if not value:
        return None
    row = auth_sessions.sql(conn, 'SELECT * FROM "WaitlistInvite" WHERE code_hash = ?', (code_hash(value),)).fetchone()
    return row if row and status_of(row) in ('pending', 'sent') else None


def check(conn, code) -> dict:
    """Public: is this code usable, and for which city. Says nothing about any contact."""
    row = _live(conn, code)
    if not row:
        raise ApiError('invite_invalid', INVALID, 404)
    city = next((launch_cities.display(m.get('city', m['id'])) for m in service.markets() if m['id'] == row['market_id']), None)
    return {'valid': True, 'city': city, 'expires_at': row['expires_at']}


def redeem(conn, code, user_id: str, *, now=None) -> dict:
    """Link a signed-in member to the waitlist entry; the code is used up."""
    now = int(time.time()) if now is None else now
    with auth_sessions.transaction(conn):
        row = _live(conn, code)
        if not row:
            raise ApiError('invite_invalid', INVALID, 404)
        if auth_sessions.sql(conn, 'SELECT 1 FROM "WaitlistEntry" WHERE user_id = ?', (user_id,)).fetchone():
            raise ApiError('invite_invalid', INVALID, 404)   # one waitlist entry per account
        changed = auth_sessions.sql(conn, '''UPDATE "WaitlistInvite" SET status = 'used', used_at = ?, used_by = ?
            WHERE id = ? AND status IN ('pending','sent')''', (now, user_id, row['id'])).rowcount
        if changed != 1:
            raise ApiError('invite_invalid', INVALID, 404)
        auth_sessions.sql(conn, '''UPDATE "WaitlistEntry" SET user_id = ?, status = 'accepted' WHERE id = ? AND user_id IS NULL''',
                          (user_id, row['entry_id']))
        _audit(conn, row['id'], 'invite:used', 'member')
    city = next((launch_cities.display(m.get('city', m['id'])) for m in service.markets() if m['id'] == row['market_id']), None)
    return {'linked': True, 'city': city}


def register(api, get_db):
    """Member API: POST /api/v1/invites/check (public) and /api/v1/invites/redeem (signed in)."""
    from flask import g, jsonify, request

    import abuse_guard

    def limited(scope, limit, window):
        key = abuse_guard.client_key()
        if not auth_sessions.throttle(get_db(), ['invite:' + scope + ':' + key], limit, window):
            abuse_guard.event('rate_limited', scope='invite_' + scope)
            raise ApiError('rate_limited', 'Too many attempts. Please wait and try again.', 429)

    def body_code():
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != {'code'} or not isinstance(body['code'], str) or len(body['code']) > 40:
            raise ApiError('validation_error', 'Enter your invite code.', 400)
        return body['code']

    @api.post('/invites/check')
    def invite_check():
        limited('check', 10, 600)
        return jsonify(check(get_db(), body_code()))

    @api.post('/invites/redeem')
    def invite_redeem():
        limited('redeem', 10, 600)
        if not auth_sessions.throttle(get_db(), ['invite:redeem-user:' + service.digest('user:' + g.api_user['user_id'])], 5, 3600):
            raise ApiError('rate_limited', 'Too many attempts. Please wait and try again.', 429)
        return jsonify(redeem(get_db(), body_code(), g.api_user['user_id']))
