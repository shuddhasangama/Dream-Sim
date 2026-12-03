"""dec3 batch (Settings): tap the avatar to make a new one.
Own account only, stored selfie only (never a new capture), at most once a day, the current avatar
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

    def a_day_passes(self):
        old = (datetime.now(timezone.utc) - timedelta(days=1, minutes=1)).isoformat()
        with auth_sessions.transaction(self.conn):
            auth_sessions.sql(self.conn, 'UPDATE "AvatarJob" SET consent_at=? WHERE id=?', (old, 'owner'))

    def current(self):
        return service.public(self.conn, 'owner')['photo']

    def test_once_a_day_from_the_last_run(self):
        view = service.view(self.conn, 'owner')
        self.assertFalse(view['can_regenerate']); self.assertTrue(view['regenerate_after'])
        with self.assertRaises(ApiError) as e: service.regenerate(self.conn, 'owner', REGEN)
        self.assertEqual((e.exception.code, e.exception.status), ('avatar_regen_limit', 429))
        self.a_day_passes()
        self.assertTrue(service.view(self.conn, 'owner')['can_regenerate'])
        service.regenerate(self.conn, 'owner', REGEN)
        with self.assertRaises(ApiError): service.regenerate(self.conn, 'owner', REGEN)   # already running
        service.work_one(self.conn, lambda key, selfie: [self.second, self.second]); service.accept(self.conn, 'owner', 1)
        with self.assertRaises(ApiError) as e: service.regenerate(self.conn, 'owner', REGEN)   # used today
        self.assertEqual(e.exception.code, 'avatar_regen_limit')

    def test_consent_is_required(self):
        self.a_day_passes()
        for body in ({}, {'consent': True, 'consent_version': service.VERSION}, {'consent': False, 'consent_version': service.REGEN_VERSION}):
            with self.assertRaises(ApiError): service.regenerate(self.conn, 'owner', body)
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')

    def test_current_avatar_stays_until_save(self):
        self.a_day_passes(); before = self.current()
        service.regenerate(self.conn, 'owner', REGEN)
        self.assertEqual(self.current(), before)
        self.assertTrue(service.view(self.conn, 'owner')['regenerating'])
        calls = []
        service.work_one(self.conn, lambda key, selfie: calls.append(selfie) or [self.second, self.second])
        self.assertEqual(len(calls), 1)                          # the stored selfie, sent once
        view = service.view(self.conn, 'owner')
        self.assertEqual(view['state'], 'ready'); self.assertEqual(len(view['options']), 2)
        self.assertEqual(self.current(), before)                 # preview only, not saved yet
        service.accept(self.conn, 'owner', 0)                    # Save
        self.assertNotEqual(self.current(), before)
        self.assertFalse(service.view(self.conn, 'owner')['regenerating'])

    def test_cancel_keeps_the_old_avatar(self):
        self.a_day_passes(); before = self.current()
        service.regenerate(self.conn, 'owner', REGEN)
        with self.assertRaises(ApiError): service.keep(self.conn, 'owner')                    # still being made
        service.work_one(self.conn, lambda key, selfie: [self.second, self.second])
        service.keep(self.conn, 'owner')
        view = service.view(self.conn, 'owner')
        self.assertEqual((view['state'], view['options']), ('accepted', []))
        self.assertEqual(self.current(), before)
        self.assertFalse(view['can_regenerate'])                 # the daily run was still used

    def test_a_failed_new_avatar_keeps_the_current_one(self):
        self.a_day_passes(); before = self.current()
        service.regenerate(self.conn, 'owner', REGEN)
        def fail(*a): raise TimeoutError()
        service.work_one(self.conn, fail)
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')
        self.assertEqual(self.current(), before)
        self.assertFalse(service.work_one(self.conn, lambda *a: self.fail('paid replay')))

    def test_a_stale_claim_keeps_the_current_one(self):
        self.a_day_passes(); service.regenerate(self.conn, 'owner', REGEN)
        with auth_sessions.transaction(self.conn):
            auth_sessions.sql(self.conn, 'UPDATE "AvatarJob" SET state=?,updated_at=? WHERE id=?', ('submitting', '2000-01-01T00:00:00+00:00', 'owner'))
        service.work_one(self.conn, lambda *a: self.fail('replay'))
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')

    def test_own_account_only_and_never_a_new_capture(self):
        self.a_day_passes()
        with self.assertRaises(ApiError): service.regenerate(self.conn, 'other', REGEN)          # no avatar of their own
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')
        with self.assertRaises(ApiError): service.capture(self.conn, 'owner', self.second)       # the once-only capture rule stays

    def test_routes_need_the_app_sign_in(self):
        # Owner binding is the signed-in session's own user id (uid() in register); no id is accepted from the body.
        for path in ('/api/v1/profile/avatar/regenerate', '/api/v1/profile/avatar/keep'):
            r = self.client.post(path, json=REGEN if path.endswith('regenerate') else {})
            self.assertEqual(r.status_code, 401, path)
        self.assertEqual(service.row(self.conn, 'owner')['state'], 'accepted')

if __name__ == '__main__':
    import unittest; unittest.main()
