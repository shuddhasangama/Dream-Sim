"""quick-fixes item 11 (owner, 2 Dec): members see real dates in IST instead of "Week 48"; admin keeps the
week number. Display only: the week numbers, the clock and the API are unchanged."""
import re
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import clock as clock_module
import week_label
from test_segment_efg_routes import app_module


class WeekLabelTests(unittest.TestCase):
    def test_this_next_last_and_other_weeks(self):
        self.assertEqual(week_label.week_label(48, 48), 'This week · 30 Nov – 6 Dec')
        self.assertEqual(week_label.week_label(49, 48), 'Next week · 7 – 13 Dec')
        self.assertEqual(week_label.week_label(47, 48), 'Last week · 23 – 29 Nov')
        self.assertEqual(week_label.week_label(50, 48), '14 – 20 Dec')

    def test_month_and_year_crossings(self):
        self.assertEqual(week_label.week_range(48, 2026), '30 Nov – 6 Dec')                 # crosses a month
        self.assertEqual(week_label.week_range(52, 2026), '28 Dec 2026 – 3 Jan 2027')       # crosses a year: in full
        self.assertEqual(week_label.week_range(53, 2026), '4 – 10 Jan 2027')                # another year: the year once
        self.assertEqual(week_label.week_range(1, 2026), '5 – 11 Jan')

    def test_the_week_start_comes_from_the_clock_only(self):
        self.assertEqual(week_label.week_days(1)[0], clock_module.WEEK_ONE_MONDAY)
        self.assertEqual(week_label.week_days(48), (date(2026, 11, 30), date(2026, 12, 6)))

    def test_the_app_constant_matches_the_server_clock(self):
        source = Path(__file__).with_name('mobile').joinpath('src', 'dates.js').read_text(encoding='utf-8')
        found = re.search(r"export const WEEK_ONE_MONDAY = '(\d{4}-\d{2}-\d{2})'", source)
        self.assertIsNotNone(found)
        self.assertEqual(found.group(1), clock_module.WEEK_ONE_MONDAY.isoformat())

    def test_bad_input_never_shows_a_raw_value(self):
        self.assertEqual(week_label.week_label(None, 48), '')
        self.assertEqual(week_label.week_label('x', 48), '')


class TemplateTests(unittest.TestCase):
    def clock(self, week=48):
        return patch.object(app_module, 'get_clock', return_value=SimpleNamespace(week=week, day='Wed', hour=10))

    def test_member_pages_render_dates_not_the_week_number(self):
        env = app_module.app.jinja_env
        with self.clock():
            self.assertEqual(env.from_string('{{ week_label(48) }}').render(), 'This week · 30 Nov – 6 Dec')
            self.assertEqual(env.from_string('{{ week_label(49) }}').render(), 'Next week · 7 – 13 Dec')
        for name in ('week.html', 'dashboard.html'):
            text = Path(__file__).with_name('templates').joinpath(name).read_text(encoding='utf-8')
            self.assertNotRegex(text, r'Week \{\{', name)                                   # no member-visible "Week N"

    def test_admin_still_shows_the_week_number(self):
        clock = SimpleNamespace(week=48, day='Wed', hour=10, day_index=2)
        with self.clock(), app_module.app.test_request_context('/admin/reset-week'):
            from flask import render_template
            with patch.object(clock_module, 'phase', return_value='match_1_open'):
                html = render_template('admin.html', clock=clock, phase='match_1_open', checkpoints=[])
        self.assertIn('Week 48 · 30 Nov – 6 Dec', html)


if __name__ == '__main__':
    unittest.main()
