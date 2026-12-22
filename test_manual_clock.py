import os
from unittest.mock import patch

import clock
import db
import manual_clock as manual
import prod_guard
import test_booking_coordination as booking
from test_segment_efg_routes import RouteTestCase, app_module


class ManualClockTests(RouteTestCase):
    request = booking.BookingTests.request
    align = booking.BookingTests.align
    view = booking.BookingTests.view
    choose = booking.BookingTests.choose

    def setUp(self):
        super().setUp()
        import auth_sessions
        for fixture in (patch.dict(os.environ, DHASHU_MANUAL_CLOCK_START='2026-01-12T10:00',
                DHASHU_SIMULATED_CLOCK='false', DHASHU_ASYNC_TEST='false', DHASHU_TEST_REPEAT='false',
                DHASHU_ACCELERATED_TEST='false', DHASHU_BOOKING_COORDINATION_ENABLED='1'),
                patch.dict(app_module.app.config, AUTH_ENABLED=True)):
            fixture.start()
            self.addCleanup(fixture.stop)
        self.headers = {}
        for uid in ('owner', 'partner'):
            self.make_user(uid)
            db.insert_row(self.conn, 'Account', dict(id=uid,user_id=uid,email=uid+'@test.example',
                auth_enabled=1,verification_required=1,verified_email=1,created_at='test'))
            self.headers[uid]={'Authorization':'Bearer '+auth_sessions.issue(self.conn, uid)['access_token']}
        self.make_lockin('owner','partner')
        self.conn.execute('UPDATE "LockIn" SET week=2')
        self.conn.commit()
        self.base='/lock-ins/lock-1'

    def test_one_snapshot_per_request_and_no_device_control(self):
        with app_module.app.test_request_context('/'):
            self.assertEqual(app_module.get_clock(), clock.SimulationClock.at(2,'Mon',10))
            manual.advance(self.conn)
            self.assertEqual(app_module.get_clock().hour,10)
        for uid in self.headers:
            status=self.request('/journey/status',uid=uid).json['data']
            self.assertEqual(status['clock']['hour'],11)
            self.assertFalse(status['simulated_clock'])
            self.assertTrue(status['clock']['held'])
            self.assertFalse(status.get('accelerated_test'))
            self.assertEqual(self.request('/simulated-clock',uid=uid,method='POST',body={'advance_hours':1}).status_code,403)
        with db.get_connection() as new_conn:
            self.assertEqual(manual.snapshot(new_conn).hour,11)
        new_conn.close()

    def test_week_and_consent_preserved(self):
        manual.advance(self.conn,'2026-01-14T18:00')
        slot=dict(day='Sat',meal_slot='dinner')
        for uid in self.headers:
            self.assertEqual(self.align(uid).status_code,200)
            self.assertEqual(self.choose(uid).status_code,200)
            saved=self.request(self.base+'/availability',uid=uid,method='PUT',
                               body={'slots':[slot], 'week':2,'share_offer':True})
            self.assertEqual(saved.status_code,200,saved.json)
        self.assertEqual(manual.advance(self.conn).hour,12)
        plan=self.request(self.base+'/date-plan',method='POST',body={**slot,'cycle':1,'week':2})
        self.assertEqual(plan.status_code,200,plan.json)
        proposal = plan.json['data']['time_proposal']
        plan=self.request(self.base+'/date-plan',uid='partner',method='POST',body={**slot,'cycle':1,'week':2,'proposal_id':proposal['id']})
        self.assertEqual(plan.json['data']['datetime'],'2026-01-17T19:30')
        self.assertEqual([manual.advance(self.conn).strftime('%a %H') for _ in range(4)],
                         ['Thu 18','Fri 00','Sun 21','Mon 10'])
        self.assertEqual(manual.snapshot(self.conn).week,3)
        self.assertEqual(db.fetch_all(self.conn,'DatePlan')[0]['status'],'cancelled')
        self.assertEqual(db.fetch_all(self.conn,'LockIn')[0]['status'],'released')
        self.assertFalse(db.fetch_all(self.conn,'Signature'))

    def test_different_pair_times_and_no_rewind(self):
        with patch.dict(os.environ,DHASHU_MANUAL_CLOCK_START='2026-01-08T18:00'):
            self.conn.execute('UPDATE "LockIn" SET week=1')
            self.make_plan('lock-1')
            self.make_user('a')
            self.make_user('b')
            self.make_lockin('a','b','second')
            self.make_plan('second','plan-2','confirmed')
            self.conn.execute("""UPDATE "DatePlan" SET datetime='2026-01-09T17:00',meal='coffee' WHERE id='plan-2'""")
            self.conn.commit()
            for bad in ['2026-01-08T16:00','2026-01-09T17:30','2025-01-01T01:00']:
                with self.assertRaises(ValueError):
                    manual.advance(self.conn,bad)
            self.assertEqual([manual.advance(self.conn).strftime('%a %H') for _ in range(4)],
                             ['Fri 00','Fri 17','Fri 18','Sun 21'])
            with self.assertRaises(ValueError):
                manual.advance(self.conn,expected='2026-01-08T18:00')
            self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM "AppSettingHistory"').fetchone()[0],4)

    def test_production_ignores_manual_time_and_mixed_modes_fail(self):
        with patch.dict(os.environ,RAILWAY_ENVIRONMENT='production'):
            self.assertFalse(manual.enabled())
            with self.assertRaises(ValueError):
                manual.advance(self.conn)
            with app_module.app.test_request_context('/'):
                self.assertEqual(app_module.get_clock(),clock.real_time_clock())
        with self.assertRaises(RuntimeError):
            prod_guard.assert_safe_startup({'DHASHU_MANUAL_CLOCK_START':manual.seed(),'DHASHU_ACCELERATED_TEST':'true'})
