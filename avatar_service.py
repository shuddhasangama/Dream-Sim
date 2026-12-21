"""Owner-bound, one-shot avatar jobs. Original selfie never becomes public."""
import resilience
import base64
import hashlib
import io
import json
import os
import urllib.request
import uuid
from datetime import datetime, timezone, timedelta
from PIL import Image, ImageOps
from flask import g, request, jsonify
import auth_sessions
import brand
import db
import launch_controls
from bgv_app import Protection
from api_contract import ApiError, json_object

VERSION='selfie-avatar-v2'
CONSENT='I consent to sending only my latest captured selfie to OpenAI to generate two fictional avatar options. My Aadhaar/PAN images and identity details will not be sent. I understand there is one generation run at signup, including failed or uncertain requests. Verified members can make two new options in Settings every 30 days. When I accept an avatar it can appear on my profile, to my matches and in comparisons, marked Verification pending. This does not prove liveness, identity or anonymity.'
PROMPT=(
    'Create one lightly stylised adult profile portrait of the same consenting person in the supplied selfie. '
    'Use the selfie as the source of truth for their visible appearance and preserve a recognisable likeness. '
    'Preserve the visible skin tone, complexion depth and undertone across the face, ears, neck and any visible skin. '
    'Do not lighten, whiten, darken, desaturate or standardise the complexion, and do not impose the background colour palette on the skin. '
    'Preserve facial proportions and geometry, age appearance, hair colour and texture, hairline, facial hair and distinctive visible features. '
    'Do not invent facial geometry, reshape or slim the face, smooth away distinctive features, make the person look younger, or apply beauty filters. '
    'Use gentle, neutral lighting without changing the complexion or adding a colour cast. '
    'Keep the illustration styling light enough that these features remain faithful to the reference. '
    'Shoulders-up composition, warm cream background, natural expression consistent with the selfie, tasteful clothing, no text. '
    'Each output may vary subtly in illustration treatment or composition, but must depict the same person with the same skin tone and features. '
    'Do not infer ethnicity, race, nationality, personality or other sensitive traits. '
    'This is a stylised portrait, not identity evidence, and it does not guarantee anonymity.'
)
MODEL='gpt-image-2'
# Monthly replacements use the selected illustration. The private selfie expires within 30 days.
REGEN_VERSION='avatar-regenerate-v2'
REGEN_CONSENT='I agree to send my current avatar to OpenAI for two new options. I can request one set every 30 days, including cancelled or failed attempts. Saving keeps my previous avatar as a private backup and replaces any older backup.'
REGEN_EVERY=timedelta(days=30)
REGEN_MAX=5   # new sets in all; a failed run uses the 30 days but is not counted here


def verified(conn,uid):
    return launch_controls.cleared((db.fetch_one(conn,'User',id=uid) or {}).get('bgv_status'))


def require_verified(conn,uid):
    if not verified(conn,uid):
        raise ApiError('verification_required','Finish verification before managing your avatar.',403)


def model():
    # full-journey: the image model is a setting (DHASHU_AVATAR_MODEL), default gpt-image-2 as before.
    return (os.getenv('DHASHU_AVATAR_MODEL') or MODEL).strip()

def stamp():return datetime.now(timezone.utc).isoformat()
def enabled():return os.getenv('DHASHU_AVATAR_ENABLED')=='1'
def row(conn,uid):return db.fetch_one(conn,'AvatarJob',id=uid)
def normalize(raw):
    if not raw or len(raw)>12_000_000:raise ValueError('Image too large')
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>20_000_000 or min(im.size)<100:raise ValueError('Invalid image')
        im=ImageOps.exif_transpose(im).convert('RGB');im.thumbnail((1024,1024));out=io.BytesIO();im.save(out,'JPEG',quality=85);return out.getvalue()
def data_url(raw):return 'data:image/jpeg;base64,'+base64.b64encode(raw).decode()
def public(conn,uid):
    r=row(conn,uid)
    return {'photo':Protection().open(r['protected_selected'])['photo'],'avatar':True,'avatar_status':'Verification pending'} if r and r.get('protected_selected') else {}
def view(conn,uid):
    r=row(conn,uid) or {};options=[]
    if r.get('state')=='ready' and r.get('protected_options') and r.get('expires_at','')>stamp():
        options=Protection().open(r['protected_options'])['options']
    import liveness_secure_service as hosted
    live_ready=True
    try:require_live_selfie(conn,uid)
    except ApiError:live_ready=False
    verified_selfie=hosted.selfie(conn,uid) if live_ready and hosted.enabled() and (not r or r['state']=='draft') else None
    allowed=bool(r.get('protected_selected')) and verified(conn,uid)
    regen=regen_view(conn,r,allowed)
    if allowed:
        selected=Protection().open(r['protected_selected'])
        regen['backup_photo']=selected.get('backup')
        regen['avatar_revision']=r['updated_at']
    elif r.get('protected_selected'):
        options=[]
    return {**regen,'generation_started_at':r.get('consent_at') if r.get('state') in ('queued','submitting') else None,
        'verified_selfie_preview':verified_selfie,'enabled':enabled(),'state':r.get('state','not_started'),'consent_version':VERSION,'consent_text':CONSENT,
        'options':options,'selected':r.get('selected_index'),'avatar':public(conn,uid),'verification':'pending',
        'can_capture':enabled() and live_ready and r.get('state','draft')=='draft','can_generate':enabled() and live_ready and r.get('state')=='draft' and bool(r.get('protected_selfie')),
        'message':{'queued':'Two avatars are queued. Refresh to check progress.','submitting':'Generating two avatars. No retry is needed.',
          'unknown':'The outcome needs support review. Another paid run is blocked.','deleted':'Images removed. The generation allowance is not reset.',
          'expired':'Private images expired. The generation allowance is not reset.'}.get(r.get('state'),'Choose one avatar after generation. Signzy verification is pending.')}
def regen_after(conn,r):
    """When this account may next make a new avatar (ISO time), from the last run's consent time.
    None when support has released that run's wait (release_wait); the next run starts a new one."""
    try:last=datetime.fromisoformat(r.get('consent_at') or '')
    except ValueError:return None
    if db.fetch_one(conn,'AvatarLockRelease',user_id=r['id'],consent_at=r['consent_at']):return None
    return (last+REGEN_EVERY).isoformat()
def regen_view(conn,r,allowed):
    has=bool(r.get('protected_selected'))
    after=regen_after(conn,r) if has else None
    due=not after or after<=stamp()
    used=r.get('regenerations') or 0
    can=enabled() and allowed and r.get('state')=='accepted'
    return {'can_manage_avatar':allowed,'regenerating':has and r.get('state') in ('queued','submitting','ready'),
        'can_regenerate':can and due and used<REGEN_MAX,
        'regenerations_used':used,'regenerations_left':max(0,REGEN_MAX-used),'regenerations_max':REGEN_MAX,
        'can_request_support':can and not (due and used<REGEN_MAX),'support_email':brand.SUPPORT_EMAIL,
        'regenerate_after':None if due else after,'regenerate_consent_text':REGEN_CONSENT,'regenerate_consent_version':REGEN_VERSION}
def regenerate(conn,uid,body):
    if not enabled():raise ApiError('avatar_disabled','Avatar generation is not enabled yet.',503)
    if body.get('consent') is not True or body.get('consent_version')!=REGEN_VERSION:raise ApiError('consent_required','Confirm avatar consent first.')
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        r=row(conn,uid)
        if not r or not r.get('protected_selected') or r['state']!='accepted':raise ApiError('avatar_not_ready','Your avatar is still being made. Try again in a moment.',409)
        require_verified(conn,uid)
        if (r.get('regenerations') or 0)>=REGEN_MAX:raise ApiError('avatar_regen_used_up',f'You have made all {REGEN_MAX} new avatars. Contact support if you need another one.',409)
        after=regen_after(conn,r)
        if after and after>stamp():raise ApiError('avatar_regen_limit','You can make new options once every 30 days. Contact support if you need them sooner.',429)
        now=datetime.now(timezone.utc)
        changed=auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=?, protected_options=NULL, protected_selfie=NULL, consent_version=?, consent_at=?, updated_at=?, expires_at=? WHERE id=? AND state=?',
            ('queued',REGEN_VERSION,now.isoformat(),now.isoformat(),(now+REGEN_EVERY).isoformat(),uid,'accepted'))
        if changed.rowcount!=1:raise ApiError('avatar_limit','A new avatar is already being made.',409)
def wait_status(conn,uid):
    """Admin member page: the member's wait and allowance. No images."""
    r=row(conn,uid) or {}
    used=r.get('regenerations') or 0
    after=regen_after(conn,r) if r.get('protected_selected') else None
    waiting=bool(after and after>stamp())
    why=('This member has no saved avatar yet.' if not r.get('protected_selected') else
         f'All {REGEN_MAX} new avatars have been made. Releasing the wait would not allow another one.' if used>=REGEN_MAX else
         'New avatar options are being made or chosen now.' if r['state']!='accepted' else
         '' if waiting else 'There is no wait to release. This member can make a new avatar now.')
    return {'used':used,'max':REGEN_MAX,'next_at':after if waiting else None,'can_release':not why,'why_not':why}
def release_wait(conn,uid,admin_id,reason):
    """Support lifts the wait of the member's last run, once. The count of new avatars and the consent record stay."""
    import admin_reason
    reason=admin_reason.clean(reason,'avatar_release')
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        status=wait_status(conn,uid)
        if not status['can_release']:raise ApiError('no_change',status['why_not'],409)
        db.insert_row(conn,'AvatarLockRelease',{'id':uuid.uuid4().hex,'user_id':uid,'consent_at':row(conn,uid)['consent_at'],
            'reason':reason,'admin_id':admin_id,'created_at':auth_sessions.now()})
    return wait_status(conn,uid)
def keep(conn,uid):
    """Cancel in the regenerate sheet: discard the new options and keep the current avatar."""
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        r=row(conn,uid)
        if not r or not r.get('protected_selected'):raise ApiError('not_ready','There is no current avatar to keep.',409)
        require_verified(conn,uid)
        if r['state'] in ('queued','submitting'):raise ApiError('in_progress','The new avatars are still being made. Try again in a moment.',409)
        auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=?, protected_options=NULL, updated_at=? WHERE id=?',('accepted',stamp(),uid))
def require_live_selfie(conn,uid):
    import liveness_secure_service as hosted
    if launch_controls.checks_skipped():return      # no live check exists for anyone
    # Pausing the provider must never turn a required live check into a manual selfie.
    if not hosted.enabled() and os.getenv('DHASHU_LIVENESS_SECURE_ENABLED')!='1':return
    import face_match_service
    current=hosted.row(conn,uid)
    _,source=face_match_service.sources(conn,uid)
    if not current or current['state']!='matched' or not source or current['digilocker_session_id']!=source[0]['id']:
        raise ApiError('liveness_required','Complete live face verification for your current DigiLocker identity first.',409)

def capture(conn,uid,image):
    require_live_selfie(conn,uid)
    if not enabled():raise ApiError('avatar_disabled','Avatar generation is not enabled yet.',503)
    if not isinstance(image,str) or len(image)>2_800_000 or not image.startswith(('data:image/jpeg;base64,','data:image/png;base64,','data:image/webp;base64,')):raise ApiError('invalid_image','Use a selfie under 2 MB.')
    try:
        raw=base64.b64decode(image.split(',',1)[1],validate=True)
        if len(raw)>2_000_000:raise ValueError()
        raw=normalize(raw)
    except Exception:raise ApiError('invalid_image','Use a readable JPEG, PNG or WebP selfie under 2 MB.') from None
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn, uid)  # perf-rowlock (was a table-wide LOCK TABLE)
        r=row(conn,uid)
        if r and r['state']!='draft':raise ApiError('avatar_limit','Your generation run is already reserved. Another capture cannot reset it.',409)
        value={'id':uid,'state':'draft','protected_selfie':Protection().seal({'image':base64.b64encode(raw).decode()}),
            'selfie_sha256':hashlib.sha256(raw).hexdigest(),'created_at':r['created_at'] if r else stamp(),'updated_at':stamp(),
            'expires_at':(datetime.now(timezone.utc)+timedelta(days=30)).isoformat()}
        if r:value={**r,**value}
        db.insert_row(conn,'AvatarJob',value)
def queue(conn,uid,body):
    require_live_selfie(conn,uid)
    if not enabled():raise ApiError('avatar_disabled','Avatar generation is not enabled yet.',503)
    if body.get('consent') is not True or body.get('consent_version')!=VERSION:raise ApiError('consent_required','Confirm avatar consent first.')
    with auth_sessions.transaction(conn):
        r=row(conn,uid)
        if r and r['state']!='draft':raise ApiError('avatar_limit','Only one run of two avatars is allowed. Refresh to see the existing result.',409)
        if not r or not r.get('protected_selfie') or r['expires_at']<=stamp():raise ApiError('selfie_required','Capture your latest selfie first.',409)
        changed=auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=?, consent_version=?, consent_at=?, updated_at=? WHERE id=? AND state=?',('queued',VERSION,stamp(),stamp(),uid,'draft'))
        if changed.rowcount!=1:raise ApiError('avatar_limit','Your run is already reserved.',409)
def accept(conn,uid,index):
    if type(index)is not int or index not in (0,1):raise ApiError('invalid_choice','Choose one of the two avatars.')
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        r=row(conn,uid)
        if not r or r['state']!='ready' or not r.get('protected_options') or r['expires_at']<=stamp():
            raise ApiError('not_ready','Avatar options are not available.',409)
        protection=Protection()
        selected={'photo':protection.open(r['protected_options'])['options'][index]}
        if r.get('protected_selected'):
            require_verified(conn,uid)
            # Exactly one previous photo, never a nested history. Public views only expose photo.
            selected['backup']=protection.open(r['protected_selected'])['photo']
        changed=auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=?, selected_index=?, protected_selected=?, protected_options=NULL, updated_at=? WHERE id=? AND state=?',
            ('accepted',index,protection.seal(selected),stamp(),uid,'ready'))
        if changed.rowcount!=1:raise ApiError('not_ready','Refresh your avatar to see the saved choice.',409)
    # Accepting the avatar is often the last thing a member does in sign-up: submit and reconcile on the server
    # so they are verified even if the app never runs its handoff (screen left, app closed).
    import bgv_app
    bgv_app.settle_member(conn,uid)   # never raises: the choice above is already saved


def manage_backup(conn,uid,action,revision):
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        require_verified(conn,uid)
        r=row(conn,uid)
        if not r or r['state']!='accepted' or not r.get('protected_selected') or r['updated_at']!=revision:
            raise ApiError('avatar_changed','Refresh Settings before changing your backup.',409)
        protection=Protection()
        photos=protection.open(r['protected_selected'])
        if not photos.get('backup'):raise ApiError('no_backup','There is no previous avatar.',409)
        if action=='restore':
            photos={'photo':photos['backup'],'backup':photos['photo']}
        elif action=='delete':
            photos={'photo':photos['photo']}
        else:
            raise ApiError('invalid_action','Choose restore or delete.')
        # The revision must move even when the clock has not (two taps within one clock tick).
        changed=max(stamp(),(datetime.fromisoformat(revision)+timedelta(microseconds=1)).isoformat())
        auth_sessions.sql(conn,'UPDATE "AvatarJob" SET protected_selected=?, updated_at=? WHERE id=?',
                          (protection.seal(photos),changed,uid))


def clear(conn,uid):
    with auth_sessions.transaction(conn):
        db.lock_user_rows(conn,uid)
        r=row(conn,uid)
        if r and r.get('protected_selected'):
            raise ApiError('avatar_required','Save a replacement in Settings before deleting the previous avatar.',409)
        if r and r['state'] in ('queued','submitting'):raise ApiError('in_progress','Wait for generation to finish before deleting.',409)
        if r:auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=?,protected_selfie=NULL,protected_options=NULL,selected_index=NULL,updated_at=? WHERE id=?',('deleted',stamp(),uid))
        import face_match_service
        face_match_service.clear_in_transaction(conn,uid)


def generate(key,selfie):
    payload={'model':model(),'images':[{'image_url':data_url(selfie)}],'prompt':PROMPT,'n':2,'size':'1024x1024','quality':'low','output_format':'png',
             'safety_identifier':hashlib.sha256(selfie).hexdigest()}
    req=urllib.request.Request('https://api.openai.com/v1/images/edits',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},method='POST')
    with resilience.call('openai-images', urllib.request.urlopen, req, timeout=240) as response:body=json.loads(response.read(48_000_000))
    if len(body.get('data',[]))!=2:raise ValueError('Incomplete output')
    return [data_url(normalize(base64.b64decode(item['b64_json'],validate=True))) for item in body['data']]
def work_one(conn,provider=generate):
    # Expiry removes original and unselected images, but never removes the once-only ledger.
    with auth_sessions.transaction(conn):
        auth_sessions.sql(conn,'UPDATE "AvatarJob" SET protected_selfie=NULL,protected_options=NULL,state=CASE WHEN protected_selected IS NULL THEN ? ELSE ? END WHERE expires_at<=? AND state NOT IN (?,?) AND (protected_selfie IS NOT NULL OR protected_options IS NOT NULL OR state=?)',('expired','accepted',stamp(),'queued','submitting','ready'))
        cutoff=(datetime.now(timezone.utc)-timedelta(minutes=10)).isoformat()
        auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=CASE WHEN protected_selected IS NULL THEN ? ELSE ? END,updated_at=? WHERE state=? AND updated_at<?',('unknown','accepted',stamp(),'submitting',cutoff))
    if not enabled() or not os.getenv('OPENAI_API_KEY'):return False
    with auth_sessions.transaction(conn):
        r=auth_sessions.sql(conn,'SELECT * FROM "AvatarJob" WHERE state=? ORDER BY created_at LIMIT 1',('queued',)).fetchone()
        if not r:return False
        r=dict(r)
        if r['expires_at']<=stamp():auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=?,protected_selfie=NULL WHERE id=? AND state=?',('accepted' if r.get('protected_selected') else 'expired',r['id'],'queued'));return True
        if r.get('protected_selected') and not verified(conn,r['id']):
            auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=?,updated_at=? WHERE id=? AND state=?',('accepted',stamp(),r['id'],'queued'))
            return True
        changed=auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=?,updated_at=? WHERE id=? AND state=?',('submitting',stamp(),r['id'],'queued'))
        if changed.rowcount!=1:return False
    # The committed claim prevents a crash or timeout from causing a paid replay.
    try:
        if r.get('protected_selected') and r['consent_version']==REGEN_VERSION:
            selfie=base64.b64decode(Protection().open(r['protected_selected'])['photo'].split(',',1)[1],validate=True)
        else:
            selfie=base64.b64decode(Protection().open(r['protected_selfie'])['image'])
        options=provider(os.environ['OPENAI_API_KEY'],selfie)
        if len(options)!=2:raise ValueError()
        protected=Protection().seal({'options':options});state='ready'
    except Exception:protected=None;state='accepted' if r.get('protected_selected') else 'unknown'   # dec3: a failed NEW avatar keeps the current one
    with auth_sessions.transaction(conn):
        auth_sessions.sql(conn,'UPDATE "AvatarJob" SET state=?,protected_options=?,updated_at=?,regenerations=regenerations+? WHERE id=? AND state=?',
            (state,protected,stamp(),int(state=='ready' and bool(r.get('protected_selected'))),r['id'],'submitting'))
    return True
def register(api,get_db):
    def uid():
        # auth.bearer_session: secure sign-in, or the local harness on a local backend only.
        import auth
        if not auth.bearer_session():raise ApiError(auth.APP_SESSION_REQUIRED,'Sign in through the app.',401)
        return g.api_user['user_id']
    @api.get('/profile/avatar')
    def avatar_read():return jsonify(view(get_db(),uid()))
    @api.post('/profile/avatar/selfie')
    def avatar_capture():
        request.max_content_length=2_900_000;who=uid();capture(get_db(),who,json_object(required={'image'})['image']);return jsonify(view(get_db(),who))
    @api.post('/profile/avatar/generate')
    def avatar_generate():
        who=uid();queue(get_db(),who,json_object(required={'consent','consent_version'}));return jsonify(view(get_db(),who))
    @api.post('/profile/avatar/accept')
    def avatar_accept():
        who=uid();accept(get_db(),who,json_object(required={'index'})['index']);return jsonify(view(get_db(),who))
    @api.post('/profile/avatar/regenerate')
    def avatar_regenerate():
        who=uid();regenerate(get_db(),who,json_object(required={'consent','consent_version'}));return jsonify(view(get_db(),who))
    @api.post('/profile/avatar/keep')
    def avatar_keep():
        who=uid();json_object();keep(get_db(),who);return jsonify(view(get_db(),who))
    @api.post('/profile/avatar/backup')
    def avatar_backup():
        who=uid()
        body=json_object(required={'action','avatar_revision'})
        manage_backup(get_db(),who,body['action'],body['avatar_revision'])
        return jsonify(view(get_db(),who))
    @api.delete('/profile/avatar')
    def avatar_delete():
        who=uid();clear(get_db(),who);return jsonify(view(get_db(),who))
