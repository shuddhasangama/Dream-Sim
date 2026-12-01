"""full-journey: Sentry starts BEFORE the database setup step for web, admin and worker, so a
startup crash is reported (error code tag, no personal data) and then re-raised."""
import os
import unittest
from unittest import mock

import service_entrypoint


class StartupSentryTests(unittest.TestCase):
    def test_sentry_starts_first_and_a_crash_is_reported_then_raised(self):
        order = []
        with mock.patch.object(service_entrypoint, 'start_sentry', side_effect=lambda: order.append('sentry')), \
             mock.patch.object(service_entrypoint, '_main', side_effect=lambda: (order.append('db'), (_ for _ in ()).throw(RuntimeError('db down')))), \
             mock.patch.object(service_entrypoint, 'report_startup_crash', side_effect=lambda e: order.append('reported:' + type(e).__name__)):
            with self.assertRaises(RuntimeError):
                service_entrypoint.main()
        self.assertEqual(order, ['sentry', 'db', 'reported:RuntimeError'])

    def test_a_refused_start_is_not_double_reported(self):
        with mock.patch.object(service_entrypoint, 'start_sentry'), \
             mock.patch.object(service_entrypoint, '_main', side_effect=SystemExit('Startup refused: x')), \
             mock.patch.object(service_entrypoint, 'report_startup_crash') as report:
            with self.assertRaises(SystemExit):
                service_entrypoint.main()
        report.assert_not_called()

    def test_without_a_dsn_sentry_quietly_stays_off(self):
        with mock.patch.dict(os.environ, {'SENTRY_DSN': ''}):
            self.assertFalse(service_entrypoint.start_sentry())


if __name__ == '__main__':
    unittest.main()
