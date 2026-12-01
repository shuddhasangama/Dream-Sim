"""Ramya tasks (server side): bug-reach/bug-children (signup clears the children count),
bug-zero (REACH reason codes), bug-vision (Custom stays Custom), bug-chem (labels in words),
perf-static (ETag/304 on public lists only), vis-colours and vis-fonts (static checks)."""
import json
import re
from pathlib import Path
from unittest import mock

import db
import test_self_signup
from test_segment_efg_routes import RouteTestCase, app_module

ROOT = Path(__file__).resolve().parent
_SignupFixture = type('_SignupFixture', (test_self_signup.SelfSignupTests,),
                      {k: None for k in dir(test_self_signup.SelfSignupTests) if k.startswith('test_')})


def _user(uid='me', city='Bangalore', **extra):
    return {'user_id': uid, 'gender': 'female', 'city': city, 'visions': [{'key': 'Kids'}], **extra}


class ZeroReasonTests(RouteTestCase):
    """bug-zero: every zero gets a real reason from the pool, with a one-tap fix."""

    def reason(self, user, pool, filters=(), unverified=False, mutual=0, everyone=()):
        with app_module.app.test_request_context(), \
                mock.patch.object(app_module, '_reach_everyone', return_value=list(everyone)):
            return app_module.zero_reason(user, pool, {'mutual_open': mutual}, unverified, list(filters))

    def test_none_when_there_are_matches(self):
        self.assertIsNone(self.reason(_user(), [_user('a')], mutual=3))

    def test_profile_incomplete_names_what_is_missing(self):
        r = self.reason(_user(city=None, visions=[]), [])
        self.assertEqual(r['code'], 'profile_incomplete')
        self.assertEqual(r['missing'], ['city', 'Vision'])
        self.assertEqual(r['fixes'][0]['action'], 'complete_profile')

    def test_no_one_in_city(self):
        r = self.reason(_user(), [_user('x', city='Chennai')])
        self.assertEqual(r['code'], 'no_one_in_city')
        self.assertIn('Bangalore', r['message'])
        self.assertEqual(r['fixes'][0], {'action': 'open_filters', 'filter': 'distance_km', 'label': 'Widen your distance'})

    def test_others_not_verified_only_for_verified_members(self):
        waiting = [_user('w', bgv_status='pending')]
        r = self.reason(_user(), [], everyone=waiting)
        self.assertEqual(r['code'], 'others_not_verified')
        # Before verification everyone is counted, so the reason is never "not verified".
        r = self.reason(_user(), [], unverified=True, everyone=waiting)
        self.assertEqual(r['code'], 'no_one_in_city')
        self.assertIn({'action': 'finish_verification', 'label': 'Finish verification'}, r['fixes'])

    def test_filters_too_narrow_points_at_the_filter_that_helps_most(self):
        filters = [{'name': 'age', 'label': 'Age', 'ignored': False, 'delta_if_ignored': 2},
                   {'name': 'height_cm', 'label': 'Height', 'ignored': False, 'delta_if_ignored': 5},
                   {'name': 'religion', 'label': 'Religion', 'ignored': True, 'delta_if_ignored': 9}]
        r = self.reason(_user(), [_user('a')], filters)
        self.assertEqual(r['code'], 'filters_too_narrow')
        # signup-pay (owner, 1 Dec; behaviour deliberately changed): the fix names the filter AS a
        # filter ("Change your height filter", was "Loosen height", which read like a profile field
        # to fill), and the reason says it is YOUR filter.
        self.assertEqual(r['fixes'][0], {'action': 'open_filters', 'filter': 'height_cm', 'label': 'Change your height filter', 'adds': 5})
        self.assertEqual(r['side'], 'yours')
        self.assertIn('Your height filter', r['message'])
        self.assertNotRegex(r['message'].lower(), r'(fill|missing|complete your)')
        # No invented numbers: with no filter of yours that adds anyone, no count is promised, and
        # the reason says whose filters block it. Only other members' filters: no fix the member
        # cannot make, just widening distance.
        none_help = [{'name': 'age', 'label': 'Age', 'ignored': False, 'delta_if_ignored': 0}]
        with mock.patch('matching.fits_filters', side_effect=lambda a, b: a['user_id'] == 'me'):
            r = self.reason(_user(), [_user('a')], none_help)
        self.assertEqual(r['side'], 'theirs')
        self.assertIn("Members here have filters that don't include you", r['message'])
        self.assertEqual(r['fixes'], [{'action': 'open_filters', 'filter': 'distance_km', 'label': 'Widen your distance'}])
        with mock.patch('matching.fits_filters', return_value=False):
            r = self.reason(_user(), [_user('a')], none_help)
        self.assertEqual(r['side'], 'both')
        self.assertEqual(r['fixes'][0], {'action': 'open_filters', 'label': 'Review your filters'})
        self.assertNotIn('adds', r['fixes'][0])

    def test_reach_api_and_page_carry_the_reason(self):
        import generate_users
        u = generate_users.generate_users(1, seed=5)[0]
        row = app_module.onboarding.build_user_row(user_id=u['user_id'], city=u['city'], gender=u['gender'],
                                                   stats=u['stats'], visions=u['visions'], activities={})
        row.update(bgv_status='verified', journey_state='dating', preferences_json=json.dumps(u['preferences']))
        db.insert_row(self.conn, 'User', row)
        self.conn.commit()
        self.login(u['user_id'])
        data = self.client.get('/api/v1/reach').json['data']
        self.assertIn('zero_reason', data)
        if data['counts'].get('mutual_open', 0) == 0:
            self.assertIn(data['zero_reason']['code'], {'profile_incomplete', 'others_not_verified', 'no_one_in_city', 'filters_too_narrow'})
            page = self.client.get('/reach').get_data(as_text=True)
            self.assertIn('data-zero-reason="' + data['zero_reason']['code'] + '"', page)

    def test_web_reach_fix_links_land_on_a_real_filter(self):
        # signup-pay (owner, 1 Dec): every filter on the web REACH page has an anchor, so a zero-reason
        # fix (#filter-<name>) always lands on (and app.js highlights) that exact filter.
        import generate_users
        u = generate_users.generate_users(1, seed=5)[0]
        row = app_module.onboarding.build_user_row(user_id=u['user_id'], city=u['city'], gender=u['gender'],
                                                   stats=u['stats'], visions=u['visions'], activities={})
        row.update(bgv_status='verified', journey_state='dating', preferences_json=json.dumps(u['preferences']))
        db.insert_row(self.conn, 'User', row)
        self.conn.commit()
        self.login(u['user_id'])
        data = self.client.get('/api/v1/reach').json['data']
        page = self.client.get('/reach').get_data(as_text=True)
        for f in data['filters']:
            self.assertIn(f'id="filter-{f["name"]}"', page, f['name'])
        self.assertIn('id="filters"', page)
        for fix in (data.get('zero_reason') or {}).get('fixes', []):
            if fix['action'] == 'open_filters' and fix.get('filter'):
                self.assertIn(f'id="filter-{fix["filter"]}"', page)


class SignupChildrenTests(_SignupFixture):
    """bug-children: "No" clears any children count on the server."""

    def test_no_clears_children_count(self):
        uid, h = self.signup()
        body = self.stats()
        body['fields'].update(has_children='Yes')
        r = self.client.put('/api/v1/signup/stats', headers=h, json=body)
        self.assertEqual(r.status_code, 200, r.json)
        # Signup never takes a count; plant one as a later Stats edit would.
        stats = json.loads(db.fetch_one(self.conn, 'User', id=uid)['stats_json'])
        stats['children_count'] = 2
        self.conn.execute('UPDATE "User" SET stats_json = ? WHERE id = ?', (json.dumps(stats), uid))
        self.conn.commit()
        body['fields'].update(has_children='No')
        self.assertEqual(self.client.put('/api/v1/signup/stats', headers=h, json=body).status_code, 200)
        stats = json.loads(db.fetch_one(self.conn, 'User', id=uid)['stats_json'])
        self.assertEqual(stats.get('has_children'), 'No')
        self.assertNotIn('children_count', stats)


class VisionCustomTests(RouteTestCase):
    """bug-vision: a Custom plan stays Custom even when the toggles match a named plan."""

    def setUp(self):
        super().setUp()
        self.login(self.make_user('owner'))

    def test_custom_with_named_plan_pillars_stays_custom(self):
        pillars = {'Intimacy': ['Emotional'], 'Travel together': []}   # the Together pillars
        r = self.client.put('/api/v1/profile/vision/template', json={'schema_version': 2, 'template': 'custom', 'pillars': pillars})
        self.assertEqual(r.status_code, 200, r.json)
        self.assertEqual(r.json['data']['template_key'], 'custom')
        stats = json.loads(db.fetch_one(self.conn, 'User', id='owner')['stats_json'])
        self.assertEqual(stats['vision_template'], 'custom')
        self.assertEqual(stats['kids_intent'], 'undecided')   # never read as "no children"

    def test_named_plans_still_need_their_pillars(self):
        r = self.client.put('/api/v1/profile/vision/template',
                            json={'schema_version': 2, 'template': 'grow', 'pillars': {'Intimacy': ['Emotional'], 'Travel together': []}})
        self.assertEqual(r.status_code, 400)


class CatalogCacheTests(_SignupFixture):
    """perf-static: ETag + Cache-Control + 304 on public lists; member data stays no-store."""

    def test_catalog_lists_revalidate_with_304(self):
        for name in ('signup-options', 'profile-choices', 'booking-markets'):
            r = self.client.get('/api/v1/catalog/' + name)
            self.assertEqual(r.status_code, 200, name)
            self.assertIsNone(r.json['error'])
            etag = r.headers['ETag']
            self.assertRegex(etag, r'^"[0-9a-f]{40}"$')
            self.assertEqual(r.headers['Cache-Control'], 'public, max-age=300, must-revalidate')
            again = self.client.get('/api/v1/catalog/' + name, headers={'If-None-Match': etag})
            self.assertEqual(again.status_code, 304, name)
            self.assertEqual(again.get_data(), b'')
            self.assertEqual(again.headers['ETag'], etag)
            stale = self.client.get('/api/v1/catalog/' + name, headers={'If-None-Match': '"stale"'})
            self.assertEqual(stale.status_code, 200)

    def test_catalog_has_no_member_data_and_unknown_lists_are_404(self):
        self.login(self.make_user('member-zq81'))
        body = json.dumps(self.client.get('/api/v1/catalog/signup-options').json)
        self.assertNotIn('member-zq81', body)
        r = self.client.get('/api/v1/catalog/members')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.headers['Cache-Control'], 'no-store')

    def test_public_lists_read_no_member_rows(self):
        import onboarding
        with mock.patch('db.fetch_all', side_effect=AssertionError('no member table scan')):
            data = self.client.get('/api/v1/catalog/profile-choices').json['data']
        self.assertEqual(data['activity_options'], list(onboarding.ACTIVITIES))

    def test_member_data_is_never_cached(self):
        uid, h = self.signup()
        for path in ('/api/v1/signup/state', '/api/v1/signup/state/lite', '/api/v1/profile/stats'):
            r = self.client.get(path, headers=h)
            self.assertEqual(r.status_code, 200, path)
            self.assertEqual(r.headers.get('Cache-Control'), 'no-store', path)
            self.assertNotIn('ETag', r.headers, path)

    def test_signup_state_lite_drops_only_the_shared_lists(self):
        uid, h = _SignupFixture.signup(self)
        full = self.client.get('/api/v1/signup/state', headers=h).json['data']
        lite = self.client.get('/api/v1/signup/state/lite', headers=h).json['data']
        self.assertIn('options', full)
        self.assertEqual(lite, {k: v for k, v in full.items() if k != 'options'})


class StaticStyleTests(RouteTestCase):
    """vis-colours, vis-fonts and bug-chem: static checks on the shipped styles and pages."""

    def test_brand_colours_are_variables(self):
        style = (ROOT / 'mobile/src/style.css').read_text(encoding='utf-8')
        for name, value in (('warm-white', '#FCFBF9'), ('charcoal', '#25211F'), ('terracotta', '#9E4F35'), ('clay', '#F3DFD5')):
            self.assertIn(f'--brand-{name}:{value}', style)
            self.assertIn(f'--brand-{name}: {value}', (ROOT / 'static/style.css').read_text(encoding='utf-8').replace(f'--brand-{name}:{value}', f'--brand-{name}: {value}'))
        review = (ROOT / 'mobile/src/brand-review.css').read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'#(9E4F35|25211F|FCFBF9|F3DFD5|E7DDD7)\b', review, re.I))

    def test_wcag_aa_contrast_for_brand_text_pairs(self):
        def lum(h):
            r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
            f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
        def ratio(a, b):
            hi, lo = sorted((lum(a), lum(b)), reverse=True)
            return (hi + 0.05) / (lo + 0.05)
        for fg, bg in (('#25211F', '#FCFBF9'), ('#25211F', '#F3DFD5'), ('#9E4F35', '#FCFBF9'), ('#FCFBF9', '#9E4F35'), ('#9E4F35', '#F3DFD5')):
            self.assertGreaterEqual(ratio(fg, bg), 4.5, (fg, bg))

    def test_fonts_are_local_with_swap_and_no_external_requests(self):
        for page in ('templates/base.html', 'templates/error.html'):
            self.assertNotIn('fonts.g', (ROOT / page).read_text(encoding='utf-8'))
        style = (ROOT / 'static/style.css').read_text(encoding='utf-8')
        self.assertIn("font-family:'DM Sans'", style)
        self.assertIn("font-family:'Newsreader'", style)
        self.assertEqual(style.count('font-display:swap'), 3)
        for font in ('dmsans-variable.ttf', 'newsreader-variable.ttf', 'dmsans-OFL.txt', 'newsreader-OFL.txt'):
            self.assertTrue((ROOT / 'static/fonts' / font).is_file(), font)
        csp = self.client.get('/signin').headers.get('Content-Security-Policy', '')
        if csp:
            self.assertIn("font-src 'self'", csp)
            self.assertNotIn('googleapis', csp)
            self.assertNotIn('gstatic', csp)

    def test_a_hidden_children_field_stays_hidden(self):
        # bug-children: .field-cell sets display:flex, which beat the browser's [hidden] rule.
        self.assertIn('.field-cell[hidden],[data-children-count][hidden]{display:none!important}',
                      (ROOT / 'mobile/src/style.css').read_text(encoding='utf-8'))
        self.assertIn('.field-cell[hidden], [data-children-count][hidden] { display: none !important; }',
                      (ROOT / 'static/style.css').read_text(encoding='utf-8'))

    def test_chemistry_answers_have_text_labels(self):
        for page in ('templates/chemistry.html', 'templates/onboard_chemistry.html'):
            text = (ROOT / page).read_text(encoding='utf-8')
            self.assertIn('<span class="bucket-icon" aria-hidden="true">{{ glyph }}</span> {{ label }}', text)
        self.assertIn('activity-answer', (ROOT / 'templates/chemistry.html').read_text(encoding='utf-8'))
