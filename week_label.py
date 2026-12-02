"""quick-fixes item 11 (owner, 2 Dec): members see real dates, never "Week 48".

The same rule as the app's formatWeek (mobile/src/dates.js):
  the current week -> "This week · 30 Nov – 6 Dec"; next -> "Next week · 7 – 13 Dec";
  previous -> "Last week · 23 – 29 Nov"; any other -> "14 – 20 Dec";
  a year only when it differs from the current one; a range crossing a year in full:
  "28 Dec 2026 – 3 Jan 2027".
The week start comes from clock.WEEK_ONE_MONDAY (the single source). Display only: week numbers,
API fields, clocks and matching rules are unchanged. Admin keeps the number (admin_label()).
"""
from datetime import date, timedelta

import clock as clock_module

SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def week_days(week):
    start = clock_module.WEEK_ONE_MONDAY + timedelta(weeks=int(week) - 1)
    return start, start + timedelta(days=6)


def week_range(week, this_year=None):
    try:
        start, end = week_days(week)
    except (TypeError, ValueError):
        return ''
    this_year = this_year or date.today().year

    def day(d, with_year):
        return f'{d.day} {SHORT[d.month - 1]}' + (f' {d.year}' if with_year else '')
    if start.year != end.year:
        return f'{day(start, True)} – {day(end, True)}'
    other = start.year != this_year
    if start.month != end.month:
        return f'{day(start, False)} – {day(end, other)}'
    return f'{start.day} – {day(end, other)}'


def week_label(week, current, this_year=None):
    """Member text for a week, relative to the journey clock's current week."""
    text = week_range(week, this_year or _year_of(current))
    if not text:
        return ''
    try:
        offset = int(week) - int(current)
    except (TypeError, ValueError):
        return text
    name = {0: 'This week', 1: 'Next week', -1: 'Last week'}.get(offset)
    return f'{name} · {text}' if name else text


def admin_label(week, current=None):
    """Admin keeps the number: "Week 48 · 30 Nov – 6 Dec"."""
    text = week_range(week, _year_of(current if current is not None else week))
    return f'Week {week} · {text}' if text else f'Week {week}'


def _year_of(week):
    try:
        return week_days(week)[0].year
    except (TypeError, ValueError):
        return date.today().year
