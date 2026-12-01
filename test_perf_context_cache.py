"""Request-local page context and SQL-count regressions."""
import json
from unittest import mock

from flask import session, template_rendered

import db
import generate_users
import reach_access
from test_segment_efg_routes import RouteTestCase, app_module


class PageContextCacheTests(RouteTestCase):
    def setUp(self):
        super().setUp()
        generated = generate_users.generate_users(1, seed=11)[0]
        row = app_module.onboarding.build_user_row(
            user_id='owner', city=generated['city'], gender=generated['gender'],
            stats=generated['stats'], visions=generated['visions'], activities={})
        row.update(journey_state='dating', bgv_status='verified',
                   preferences_json=json.dumps(generated['preferences']))
        db.insert_row(self.conn, 'User', row)
        self.login('owner')

    def test_page_renders_keep_output_with_fewer_selects(self):
        # Counts were recorded on the unchanged branch, after a warm request.
        for path, baseline in (('/dashboard', 14), ('/reach', 18)):
            with self.subTest(path=path):
                before = self.client.get(path)
                statements = []
                original = db.get_connection

                def traced(*args, **kwargs):
                    conn = original(*args, **kwargs)
                    conn.set_trace_callback(statements.append)
                    return conn

                with mock.patch.object(db, 'get_connection', side_effect=traced), \
                     mock.patch.object(app_module, 'load_user', wraps=app_module.load_user) as loads, \
                     mock.patch.object(reach_access, 'state', wraps=reach_access.state) as reach:
                    after = self.client.get(path)
                selects = [stmt for stmt in statements if stmt.lstrip().upper().startswith('SELECT')]
                self.assertEqual(after.status_code, 200)
                self.assertEqual(after.get_data(), before.get_data())
                self.assertLess(len(selects), baseline, selects)
                self.assertEqual(loads.call_count, 1)
                self.assertEqual(reach.call_count, 1)

    def test_current_user_caches_a_missing_user_only_within_its_request(self):
        with mock.patch.object(app_module.auth, 'enabled', return_value=False), \
             mock.patch.object(app_module.local_harness, 'bearer_user_id', return_value=(False, None)), \
             mock.patch.object(app_module, 'load_user', return_value=None) as load:
            for expected in (1, 2):
                with app_module.app.test_request_context('/dashboard'):
                    session['user_id'] = 'missing'
                    self.assertIsNone(app_module.current_user())
                    self.assertIsNone(app_module.current_user())
                    self.assertEqual(load.call_count, expected)

    def test_page_context_does_not_leak_between_members_or_to_a_guest(self):
        self.make_user('other')
        contexts = []

        def recorded(_sender, template, context, **_extra):
            contexts.append(context)

        template_rendered.connect(recorded, app_module.app, weak=False)
        try:
            self.assertEqual(self.client.get('/dashboard').status_code, 200)
            self.login('other')
            self.assertEqual(self.client.get('/dashboard').status_code, 200)
        finally:
            template_rendered.disconnect(recorded, app_module.app)
        self.assertEqual([context['session_user']['user_id'] for context in contexts[-2:]],
                         ['owner', 'other'])
        with self.client.session_transaction() as cookie:
            cookie.clear()
        guest = self.client.get('/dashboard')
        self.assertEqual(guest.status_code, 302)
        self.assertTrue(guest.headers['Location'].endswith('/signup'))

    def test_write_request_recomputes_values_after_a_change(self):
        user = {'user_id': 'owner', 'bgv_status': 'verified', 'journey_state': 'dating'}
        with app_module.app.test_request_context('/dashboard', method='POST'):
            self.assertFalse(app_module._page_cacheable())
            with mock.patch.object(app_module.auth, 'enabled', return_value=False), \
                 mock.patch.object(app_module.local_harness, 'bearer_user_id', return_value=(False, None)), \
                 mock.patch.object(app_module, 'load_user', side_effect=[user, {**user, 'journey_state': 'relationship'}]) as load:
                session['user_id'] = 'owner'
                self.assertEqual(app_module.current_user()['journey_state'], 'dating')
                self.assertEqual(app_module.current_user()['journey_state'], 'relationship')
                self.assertEqual(load.call_count, 2)
            with mock.patch.object(app_module, '_my_active_lockin', return_value=None) as active:
                app_module._milestones_for(user)
                app_module._milestones_for(user)
                self.assertEqual(active.call_count, 2)
            with mock.patch.object(reach_access, 'state', side_effect=[{'locked': False}, {'locked': True}]) as reach:
                self.assertFalse(app_module.reach_locked(user))
                self.assertTrue(app_module.reach_locked(user))
                self.assertEqual(reach.call_count, 2)
            with mock.patch('verified_identity.owner_identity',
                            side_effect=[{'name': 'Before'}, {'name': 'After'}]) as identity:
                self.assertEqual(app_module.own_display_name('owner', 'female'), 'Before')
                self.assertEqual(app_module.own_display_name('owner', 'female'), 'After')
                self.assertEqual(identity.call_count, 2)

    def test_milestones_cache_is_scoped_to_the_user_object(self):
        user = {'user_id': 'owner', 'bgv_status': 'verified', 'journey_state': 'dating'}
        other = {**user, 'user_id': 'other'}
        with app_module.app.test_request_context('/dashboard'), \
             mock.patch.object(app_module, '_my_active_lockin', return_value=None) as active:
            first = app_module._milestones_for(user)
            self.assertIs(first, app_module._milestones_for(user))
            self.assertEqual(active.call_count, 1)
            app_module._milestones_for(other)
            self.assertEqual(active.call_count, 2)

    def test_reach_and_display_name_cache_keep_user_boundaries(self):
        user = {'user_id': 'owner', 'journey_state': 'dating'}
        other = {**user, 'user_id': 'other'}
        with app_module.app.test_request_context('/dashboard'), \
             mock.patch.object(reach_access, 'state', return_value={'locked': True}) as reach, \
             mock.patch('verified_identity.owner_identity', return_value={'name': 'Synthetic Name'}) as identity:
            self.assertTrue(app_module.reach_locked(user))
            self.assertTrue(app_module.reach_locked(user))
            self.assertEqual(reach.call_count, 1)
            self.assertTrue(app_module.reach_locked(other))
            self.assertEqual(reach.call_count, 2)
            self.assertEqual(app_module.own_display_name('owner', 'female'), 'Synthetic Name')
            self.assertEqual(app_module.own_display_name('owner', 'female'), 'Synthetic Name')
            self.assertEqual(identity.call_count, 1)
            app_module.own_display_name('other', 'female')
            self.assertEqual(identity.call_count, 2)


class PageCacheWriteRuleTests(PageContextCacheTests):
    """adithya-merge: one rule for the page-context cache and the REACH cache (page_cache.py).
    A write through the shared helpers in the SAME request clears the request's page values,
    so the next read sees the new data; the REACH cache is cleared by the same hook."""

    def test_write_then_read_in_one_get_request_sees_the_new_value(self):
        with mock.patch.object(app_module.auth, 'enabled', return_value=False), \
             mock.patch.object(app_module.local_harness, 'bearer_user_id', return_value=(False, None)):
            with app_module.app.test_request_context('/dashboard'):
                session['user_id'] = 'owner'
                before = app_module.current_user()
                self.assertEqual(before['journey_state'], 'dating')
                self.assertIs(app_module.current_user(), before)            # cached within the request
                row = dict(db.fetch_one(app_module.get_db(), 'User', id='owner'))
                row['journey_state'] = 'relationship'
                db.insert_row(app_module.get_db(), 'User', row)             # a write in the same request
                after = app_module.current_user()
                self.assertEqual(after['journey_state'], 'relationship')
                self.assertTrue(app_module.reach_locked(after))            # REACH closes after Dating, read fresh

    def test_raw_sql_write_clears_page_values_and_reach_cache_together(self):
        import auth_sessions
        import reach_cache
        with mock.patch.object(app_module.auth, 'enabled', return_value=False), \
             mock.patch.object(app_module.local_harness, 'bearer_user_id', return_value=(False, None)), \
             mock.patch.object(reach_cache, 'table_written', wraps=reach_cache.table_written) as reach_hook:
            with app_module.app.test_request_context('/dashboard'):
                session['user_id'] = 'owner'
                app_module.current_user()
                auth_sessions.sql(app_module.get_db(), 'UPDATE "User" SET journey_state=? WHERE id=?', ('relationship', 'owner'))
                self.assertEqual(app_module.current_user()['journey_state'], 'relationship')
                reach_hook.assert_called_with('User')

    def test_post_requests_never_keep_page_values(self):
        with mock.patch.object(app_module.auth, 'enabled', return_value=False), \
             mock.patch.object(app_module.local_harness, 'bearer_user_id', return_value=(False, None)), \
             mock.patch.object(app_module, 'load_user', wraps=app_module.load_user) as load:
            with app_module.app.test_request_context('/dashboard', method='POST'):
                session['user_id'] = 'owner'
                app_module.current_user(); app_module.current_user()
                self.assertEqual(load.call_count, 2)
