"""dec3 batch (Settings): tap the avatar to make a new one.
Own account only, current avatar only (never a new capture), at most once every 30 days, the current avatar
stays until Save; Cancel or a failed run keeps it. OpenAI is never called: a fake provider is passed."""
import io
import os
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from PIL import Image
from cryptography.fernet import Fernet
import auth_sessions
import avatar_service as service
from api_contract import ApiError
from test_segment_efg_routes import RouteTestCase

REGEN = {'consent': True, 'consent_version': service.REGEN_VERSION}


class AvatarRegenerateTests(RouteTestCase):
    def setUp(self):
        super().setUp(); self.make_user('owner'); self.make_user('other')
        p = patch.dict(os.environ, {'DHASHU_AVATAR_ENABLED': '1', 'OPENAI_API_KEY': 'synthetic', 'SIGNZY_RECEIPT_ENCRYPTION_KEY': Fernet.generate_key().decode()})
        p.start(); self.addCleanup(p.stop)
        self.first, self.second = self.picture('blue'), self.picture('red')
        service.capture(self.conn, 'owner', self.first)
        service.queue(self.conn, 'owner', {'consent': True, 'consent_version': service.VERSION})
        service.work_one(self.conn, lambda key, selfie: [self.first, self.first])
        service.accept(self.conn, 'owner', 0)

    def picture(self, colour):
        b = io.BytesIO(); Image.new('RGB', (160, 200), colour).save(b, 'JPEG'); return service.data_url(b.getvalue())

    def month_passes(self):
        old = (datetime.now(timezone.utc) - timedelta(days=30, minutes=1)).isoformat()
        with auth_sessions.transaction(self.conn):
            auth_sessions.sql(self.conn, 'UPDATE "AvatarJob" SET consent_at=? WHERE id=?', (old, 'owner'))

    def current(self):
        return service.public(self.conn, 'owner')['photo']

    def test_once_every_30_days_from_the_last_run(self):
        view = service.view(self.conn, 'owner')
        self.assertFalse(view['can_regenerate']); self.assertTrue(view['regenerate_after'])
        with self.assertRaises(ApiError) as e: service.regenerate(self.conn, 'owner', REGEN)
        self.assertEqual((e.exception.code, e.exception.status), ('avatar_regen_limit', 429))
        self.month_passes()
        self.assertTrue(service.view(self.conn, 'owner')['can_regenerate'])
        service.regenerate(self.conn, 'owner', REGEN)
        with self.assertRaises(ApiError): service.regenerate(self.conn, 'owner', REGEN)   # already running
        service.work_one(self.conn, lambda key, selfie: [self.second, self.second]); service.accept(self.conn, 'owner', 1)
        with self.assertRaises(ApiError) as e: service.regenerate(self.conn, 'owner', REGEN)   # used today
        self.assertEqual(e.exception.code, 'avatar_regen_limit')

    def test_backup_is_private_and_restore_and_delete_do_not_reset_clock(self):
        before = self.current()
        self.month_passes()
        with auth_sessions.transaction(self.conn):
            auth_sessions.sql(self.conn, 'UPDATE "AvatarJob" SET expires_at=? WHERE id=?', ('2000', 'owner'))
        service.work_one(self.conn)
        self.assertIsNone(service.row(self.conn, 'owner')['protected_selfie'])
        service.regenerate(self.conn, 'owner', REGEN)
        service.work_one(self.conn, lambda *args: [self.second, self.second])
        service.accept(self.conn, 'owner', 1)
        view = service.view(self.conn, 'owner')
        self.assertEqual(view['backup_photo'], before)
        self.assertNotIn(before, str(service.public(self.conn, 'owner')))
        self.assertFalse(view['options'])
        with self.assertRaises(ApiError): service.accept(self.conn, 'owner', 0)
        service.manage_backup(self.conn, 'owner', 'restore', view['avatar_revision'])
        self.assertEqual(self.current(), before)
        with self.assertRaises(ApiError): service.manage_backup(self.conn, 'owner', 'delete', view['avatar_revision'])
        swapped = service.view(self.conn, 'owner')
        self.assertEqual(swapped['backup_photo'], self.second)
        service.manage_backup(self.conn, 'owner', 'delete', swapped['avatar_revision'])
        self.assertFalse(service.view(self.conn, 'owner')['backup_photo'])
        self.assertEqual(self.current(), before)
        self.assertEqual(service.view(self.conn, 'owner')['regenerate_after'], view['regenerate_after'])

    def test_pending_member_cannot_manage_or_replace(self):
        self.month_passes()
        with auth_sessions.transaction(self.conn):
            auth_sessions.sql(self.conn, 'UPDATE "User" SET bgv_status=? WHERE id=?', ('pending', 'owner'))
        self.assertFalse(service.view(self.conn, 'owner')['can_manage_avatar'])
        with self.assertRaises(ApiError) as err: service.regenerate(self.conn, 'owner', REGEN)
        self.assertEqual(err.exception.status, 403)

    def test_five_sets_in_all_and_only_one_backup(self):
        self.month_passes()
        service.regenerate(self.conn, 'owner', REGEN)
        def fail(*args): raise TimeoutError()
        service.work_one(self.conn, fail)
        self.assertEqual(service.view(self.conn, 'owner')['regenerations_left'], 5)      # a failed run is not counted
        for i in range(5):
            self.month_passes()
            old = self.current()
            service.regenerate(self.conn, 'owner', REGEN)
            service.work_one(self.conn, lambda *args: [self.first, self.second])
            service.accept(self.conn, 'owner', (i+1)%2)
            self.assertEqual(service.view(self.conn, 'owner')['backup_photo'], old)
            with self.assertRaises(ApiError): service.clear(self.conn, 'owner')
        self.month_passes()
        view = service.view(self.conn, 'owner')
        self.assertEqual((view['regenerations_left'], view['can_regenerate'], view['can_request_support']), (0, False, True))
        with self.assertRaises(ApiError) as e: service.regenerate(self.conn, 'owner', REGEN)
        self.assertEqual(e.exception.code, 'avatar_regen_used_up')

    def test_consent_is_required(self):
        self.month_passes()
        for body in ({}, {'consent': True, 'consent_version': service.VERSION}, {'consent': False, 'consent_version': service.REGEN_VERSION}):
            with self.assertRaises(ApiError): service.regenerate(self.conn, 'owner', body)
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')

    def test_current_avatar_stays_until_save(self):
        self.month_passes(); before = self.current()
        service.regenerate(self.conn, 'owner', REGEN)
        self.assertEqual(self.current(), before)
        self.assertTrue(service.view(self.conn, 'owner')['regenerating'])
        calls = []
        service.work_one(self.conn, lambda key, selfie: calls.append(selfie) or [self.second, self.second])
        self.assertEqual(len(calls), 1)                          # the selected avatar, sent once
        view = service.view(self.conn, 'owner')
        self.assertEqual(view['state'], 'ready'); self.assertEqual(len(view['options']), 2)
        self.assertEqual(self.current(), before)                 # preview only, not saved yet
        service.accept(self.conn, 'owner', 0)                    # Save
        self.assertNotEqual(self.current(), before)
        self.assertFalse(service.view(self.conn, 'owner')['regenerating'])

    def test_cancel_keeps_the_old_avatar(self):
        self.month_passes(); before = self.current()
        service.regenerate(self.conn, 'owner', REGEN)
        with self.assertRaises(ApiError): service.keep(self.conn, 'owner')                    # still being made
        service.work_one(self.conn, lambda key, selfie: [self.second, self.second])
        service.keep(self.conn, 'owner')
        view = service.view(self.conn, 'owner')
        self.assertEqual((view['state'], view['options']), ('accepted', []))
        self.assertEqual(self.current(), before)
        self.assertFalse(view['can_regenerate'])                 # the monthly run was still used

    def test_a_failed_new_avatar_keeps_the_current_one(self):
        self.month_passes(); before = self.current()
        service.regenerate(self.conn, 'owner', REGEN)
        def fail(*a): raise TimeoutError()
        service.work_one(self.conn, fail)
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')
        self.assertEqual(self.current(), before)
        self.assertFalse(service.work_one(self.conn, lambda *a: self.fail('paid replay')))

    def test_a_stale_claim_keeps_the_current_one(self):
        self.month_passes(); service.regenerate(self.conn, 'owner', REGEN)
        with auth_sessions.transaction(self.conn):
            auth_sessions.sql(self.conn, 'UPDATE "AvatarJob" SET state=?,updated_at=? WHERE id=?', ('submitting', '2000-01-01T00:00:00+00:00', 'owner'))
        service.work_one(self.conn, lambda *a: self.fail('replay'))
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')

    def test_own_account_only_and_never_a_new_capture(self):
        self.month_passes()
        with self.assertRaises(ApiError): service.regenerate(self.conn, 'other', REGEN)          # no avatar of their own
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')
        with self.assertRaises(ApiError): service.capture(self.conn, 'owner', self.second)       # the once-only capture rule stays

    def test_owner_backup_api(self):
        import db
        from test_segment_efg_routes import app_module
        self.month_passes()
        service.regenerate(self.conn, 'owner', REGEN)
        service.work_one(self.conn, lambda *args: [self.second, self.second])
        service.accept(self.conn, 'owner', 1)
        with patch.dict(app_module.app.config, {'AUTH_ENABLED': True}):
            db.insert_row(self.conn,'Account',{'id':'owner','user_id':'owner','auth_enabled':1,'verified_email':1,'email':'owner@test.example','created_at':'test'})
            headers={'Authorization':'Bearer '+auth_sessions.issue(self.conn,'owner')['access_token']}
            path='/api/v1/profile/avatar'
            self.assertEqual(self.client.delete(path, headers=headers).status_code,409)
            revision=self.client.get(path,headers=headers).json['data']['avatar_revision']
            body={'action':'restore','avatar_revision':revision}
            self.assertIn(self.client.post(path+'/backup',json=body).status_code,(401,403))
            result=self.client.post(path+'/backup',headers=headers,json=body)
            self.assertEqual(result.status_code,200,result.json)
            self.assertEqual(result.json['data']['backup_photo'],self.second)
            self.assertEqual(self.current(),self.first)

    def test_routes_need_the_app_sign_in(self):
        # Owner binding is the signed-in session's own user id (uid() in register); no id is accepted from the body.
        for path in ('/api/v1/profile/avatar/regenerate', '/api/v1/profile/avatar/keep'):
            r = self.client.post(path, json=REGEN if path.endswith('regenerate') else {})
            self.assertEqual(r.status_code, 401, path)
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')

if __name__ == '__main__':
    import unittest; unittest.main()
