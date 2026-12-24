"""Optional exchanges for one continuing pair. Never add contact data to journey caches."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import json
import hashlib
import hmac
import os
import re
import uuid

from cryptography.fernet import InvalidToken
import after_date_service as agreements
from api_contract import ApiError
import ceremony
from clock import WEEK_ONE_MONDAY, simulated
import manual_clock
import crypto_keys
import db
import escalations
import planning_service as planning

CHANNELS = ('invitation', *escalations.CONTACT_CHANNELS)
NUMBERS = ('phone', 'whatsapp')
ACTIVITIES = ('Walk in the park', 'Coffee at a café', 'Visit a museum')
LOCKED = 'Sharing opens after you both complete Date Debrief and choose to keep dating.'


def safe_pair(conn, pair):
    import member_safety
    a,b = pair['user_a'],pair['user_b']
    if b in member_safety.blocked_ids(conn,a):
        return False
    return not any(db.fetch_one(conn, 'MemberSafetyAction', user_id=u, target_user_id=v)
                   for u,v in ((a,b),(b,a)))


def relationship_pair(conn, couple):
    """Only the original progressed connection can carry consent into a couple."""
    if not couple or couple['stage'] not in ('relationship','engaged','married'):
        return None
    if db.fetch_one(conn,'Exit',couple_id=couple['id']):
        return None
    a,b = couple['partner_a_id'],couple['partner_b_id']
    import launch_controls
    for uid in (a,b):
        user = db.fetch_one(conn,'User',id=uid)
        if not user or user['journey_state'] != couple['stage'] or not launch_controls.cleared(user['bgv_status']):
            return None
    linked = [p for x,y in ((a,b),(b,a))
              for p in db.fetch_all(conn,'LockIn',user_a=x,user_b=y,status='completed')
              if (db.fetch_one(conn,'StageGate',pair_id=p['id']) or {}).get('status')=='progressed']
    return linked[0] if len(linked)==1 and eligible(conn,linked[0]['id']) else None


def sharing_pair(conn, uid, lid):
    pair = db.fetch_one(conn,'LockIn',id=lid)
    if not pair or uid not in (pair['user_a'],pair['user_b']):
        raise ApiError('not_found','Pair not found.',404)
    if pair['status']=='active':
        pair = planning.pair(conn,uid,lid)
        if safe_pair(conn,pair):
            return pair
    elif pair['status']=='completed':
        cid='couple_'+'_'.join(sorted((pair['user_a'],pair['user_b'])))
        current=relationship_pair(conn,db.fetch_one(conn,'Couple',id=cid))
        if current and current['id']==lid:
            return current
    raise ApiError('sharing_locked','Sharing is unavailable for this match.',409)


def eligible(conn, lid):
    pair = db.fetch_one(conn,'LockIn',id=lid)
    if not pair or pair['status'] not in ('active','completed') or not safe_pair(conn,pair):
        return False
    # Includes a mixed decision subsequently resolved by explicitly accepting another date.
    return any(plan['status'] == 'completed' and
               (db.fetch_one(conn, 'DateResolution', dateplan_id=plan['id']) or {}).get('kind') == 'keep_dating'
               for plan in db.fetch_all(conn, 'DatePlan', lockin_id=lid))


def continuing(conn, uid, lid):
    pair = sharing_pair(conn, uid, lid)
    if not eligible(conn, lid):
        raise ApiError('sharing_locked', LOCKED, 409)
    return pair


def number(conn, uid):
    account = db.fetch_one(conn, 'Account', user_id=uid) or {}
    if account.get('verified_phone') and account.get('auth_enabled'):
        return account.get('phone')


def profile(value, channel):
    if not isinstance(value, str) or not re.fullmatch(r'@?[A-Za-z0-9][A-Za-z0-9._-]{0,63}', value.strip()):
        raise ApiError('validation_error', 'Enter a username or profile ID without spaces or a link.')
    return ('@' if channel in ('instagram', 'snapchat') else '') + value.strip().removeprefix('@')


def conflict():
    raise ApiError('sharing_changed', 'This choice changed. Refresh and review it again.', 409)


def exchange(conn, uid, lid, clock, body=None):
    with planning.transition(conn, uid, lid=lid):
        pair = sharing_pair(conn, uid, lid)
        if not eligible(conn, lid):
            if body is not None:
                raise ApiError('sharing_locked', LOCKED, 409)
            return {'available': False}
        users = [pair['user_a'], pair['user_b']]
        i = users.index(uid)
        j = 1-i
        signed = [agreements.complete(conn, u, lid, ceremony.CONTACT_SHARE) for u in users]
        phones = [number(conn, u) for u in users]
        monday = datetime.combine(WEEK_ONE_MONDAY + timedelta(weeks=clock.week-1), datetime.min.time())
        now = monday + timedelta(days=clock.day_index, hours=clock.hour)
        if not simulated() and not manual_clock.enabled():
            now = datetime.now(ZoneInfo('Asia/Kolkata')).replace(tzinfo=None)
        # Use the same clock for both people, including a held simulation.
        weekend = monday + timedelta(days=5 if clock.day != 'Sun' else 6)
        days = [(monday+timedelta(days=k)).date().isoformat() for k in (5,6,12,13)
                if (monday+timedelta(days=k)).date() >= weekend.date()][:2]
        try:
            cipher = crypto_keys.cipher('DHASHU_DATA_ENCRYPTION_KEY')
            rows = {r['channel']: json.loads(cipher.decrypt(r['sealed'].encode()))
                    for r in db.fetch_all(conn, 'GuruExchange', pair_id=lid)}
        except (ValueError, InvalidToken):
            raise ApiError('exchange_unavailable', 'Sharing is temporarily unavailable.', 503) from None

        if body is not None and body['channel'] not in CHANNELS:
            raise ApiError('validation_error', 'Choose a listed channel.')
        result = {}
        for channel in CHANNELS:
            row = rows.get(channel, {'values':[None,None], 'yes':[False,False], 'rev':['new','new']})
            invite = channel == 'invitation'
            phone = channel in NUMBERS
            values, yes = row['values'], row['yes']
            expired = invite and row.get('when') and datetime.fromisoformat(row['when']) <= now
            # Consent is bound to the original verified number. A replacement needs a new request.
            changed = phone and any(yes[k] and values[k] != phones[k] for k in (0,1))
            # Unanswered and declined requests expire identically.
            stale = sum(yes) == 1 and row.get('week') != clock.week and not invite
            if expired or changed or stale:
                yes[:] = [False,False]
                if phone:
                    values[:] = [None,None]
                row.pop('declined', None)
                row.pop('when', None)
                row.pop('activity', None)
            def confirmation():
                # Bind a pending verification to this member, their saved detail and visible choice.
                detail = phones[i] if phone else values[i]
                context = ['guru-v1', uid, lid, channel, clock.week, row['rev'][i], detail,
                           'accept' if yes[j] and not row.get('declined') else 'request']
                return hmac.new(os.environ['DHASHU_DATA_ENCRYPTION_KEY'].encode(),
                                json.dumps(context).encode(), hashlib.sha256).hexdigest()

            if body is not None and channel == body['channel']:
                action = body['action']
                if 'confirmation' in body:
                    token = body['confirmation']
                    if (invite or action not in ('request', 'accept') or not isinstance(token, str)
                            or not hmac.compare_digest(token.encode(), confirmation().encode())
                            or (not phone and body.get('contact_value') != values[i])):
                        conflict()
                if body['reference'] != row['rev'][i]:
                    conflict()
                if action in ('request','accept','save'):
                    if yes[i] or (action != 'save' and (yes[j] != (action == 'accept') or (yes[j] and row.get('declined')))):
                        conflict()
                    if action == 'save' and (phone or invite):
                        raise ApiError('validation_error', 'Only social profiles can be saved privately.')
                    if action != 'save' and not invite and not signed[i]:
                        raise ApiError('agreement_required', 'Complete your contact-sharing agreement first.', 409)
                    if action == 'request' and row.get('week') == clock.week:
                        raise ApiError('request_limit', 'One request per choice each week. Try again next week.', 409)
                    if invite and action == 'request':
                        when = body.get('when')
                        if (body.get('activity') not in ACTIVITIES or not isinstance(when,str)
                                or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]',when)
                                or when[:10] not in days or datetime.fromisoformat(when) <= now):
                            raise ApiError('validation_error', 'Choose a future weekend time and a listed activity.')
                        row.update(activity=body['activity'], when=when)
                    if phone:
                        if not phones[i] or 'contact_value' in body:
                            raise ApiError('verified_phone_required', 'Use your verified account number.', 409)
                        values[i] = phones[i]
                    elif not invite:
                        values[i] = profile(body.get('contact_value'), channel)
                    if action != 'save':
                        yes[i] = True
                        if action == 'request':
                            row.update(week=clock.week, declined=False)
                elif action == 'decline' and not yes[i] and yes[j] and not row.get('declined'):
                    # Keep the sender's view neutral. They may still withdraw.
                    row['declined'] = True
                elif action == 'withdraw' and yes[i]:
                    # Only retracting an unanswered request frees this week's
                    # choice. A decline or ending mutual sharing keeps the limit.
                    if not yes[j] and not row.get('declined'):
                        row.pop('week', None)
                    yes[:] = [False,False]
                    if phone:
                        values[:] = [None,None]
                    for key in ('when','activity','declined'):
                        row.pop(key, None)
                else:
                    conflict()
                # A private edit or decline must not signal any change to the other member.
                row['rev'][i] = uuid.uuid4().hex
                if action not in ('save','decline'):
                    row['rev'][j] = uuid.uuid4().hex
                db.insert_row(conn, 'GuruExchange', {'id':lid+':'+channel, 'pair_id':lid, 'channel':channel,
                    'sealed':cipher.encrypt(json.dumps(row).encode()).decode()})
            shared = all(yes) and (invite or all(signed))
            item = {'mine':yes[i], 'other':yes[j] and not row.get('declined',False),
                    'revision':row['rev'][i], 'shared':shared,
                    'limited':row.get('week') == clock.week and (not any(yes) or (not yes[i] and bool(row.get('declined'))))}
            if invite:
                if item['mine'] or item['other']:
                    item.update(when=row['when'], activity=row['activity'])
            else:
                if not yes[i] and (phones[i] if phone else values[i]):
                    item['confirmation'] = confirmation()
                item['own'] = ('•••• '+phones[i][-4:] if phones[i] else None) if phone else values[i]
                if shared:
                    item['contact'] = values[j]
            result[channel] = item
        return {'available':True, 'signed':signed[i], 'partner_signed':signed[j],
                'activities':ACTIVITIES, 'days':days, 'choices':result}
