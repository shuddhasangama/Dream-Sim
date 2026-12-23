"""quick-fixes item 15 (owner, 2 Dec): Verification rules: per check required / optional / off and auto / manual
review, plus final human approval. One module (verification_rules) drives reconcile, scheduling, the admin board,
the member status and match checks. Defaults = the behaviour before rules existed. Mock Signzy only."""
import copy
import itertools
import json
import os
import unittest
from unittest.mock import patch

import bgv_app
import bgv_bundle
import bgv_repair
import db
import verification_rules as vr
from admin_dashboard import security
from api_contract import ApiError
from test_bgv_repair import ENV, REASON, Base, Member


class ValidateTests(unittest.TestCase):
    def test_defaults_are_todays_rule(self):
        self.assertEqual(vr.validate({}), vr.DEFAULTS)
        self.assertEqual(vr.DEFAULTS['court'], {'requirement': 'required', 'review': 'auto'})
        self.assertEqual(vr.DEFAULTS['employment'], {'requirement': 'required', 'review': 'auto', 'scope': 'salaried'})
        self.assertEqual(vr.DEFAULTS['documents']['requirement'], 'optional')
        self.assertFalse(vr.DEFAULTS['final_approval']['enabled'])

    def test_fixed_steps_unknown_keys_and_bad_values_are_refused(self):
        for bad in ({'face': {'requirement': 'off'}}, {'payment': 'off'}, {'identity': {}}, {'phone': None}):
            with self.assertRaises(ApiError) as ctx:
                vr.validate(bad)
            self.assertEqual(ctx.exception.code, 'fixed_step')
        for bad in ({'court': {'requirement': 'sometimes'}}, {'court': {'review': 'maybe'}}, {'court': {'extra': 1}},
                    {'fir': 'off'}, {'employment': {'scope': 'nobody'}}, {'final_approval': {'enabled': 'yes'}}, {'avatar': {}}, [], 'x'):
            with self.assertRaises(ApiError, msg=str(bad)):
                vr.validate(bad)

    def test_every_requirement_and_review_combination(self):
        stats = {'employment_category': 'Salaried'}
        for req, review in itertools.product(vr.REQUIREMENTS, vr.REVIEWS):
            rules = vr.validate({'court': {'requirement': req, 'review': review}})
            for state, reviewed, passes in (('verified', None, review == 'auto'), ('verified', 'reviewed_satisfied', True),
                                            ('needs_review', None, False), ('needs_review', 'reviewed_satisfied', True),
                                            ('outcome_unknown', None, False), ('queued', None, False), ('verified', 'waived', review == 'auto')):
                states = {'court': (state, reviewed), 'fir': ('verified', None), 'employment': ('verified', None), 'documents': (None, None)}
                blocks = 'Court record' in vr.blocking(rules, stats, states)
                self.assertEqual(blocks, req == 'required' and not passes, (req, review, state, reviewed))

    @patch.dict(os.environ, {'DHASHU_EMPLOYMENT_CHECK_ENABLED': '1'})   # employment screening switched on
    def test_employment_salaried_only_or_everyone(self):
        everyone = vr.validate({'employment': {'scope': 'everyone'}})
        self.assertEqual(vr.requirement(vr.DEFAULTS, 'employment', {'employment_category': 'Self-employed'}), 'optional')
        self.assertEqual(vr.requirement(vr.DEFAULTS, 'employment', {'employment_category': 'Salaried'}), 'required')
        self.assertEqual(vr.requirement(everyone, 'employment', {'employment_category': 'Self-employed'}), 'required')

    @patch.dict(os.environ, {'DHASHU_EMPLOYMENT_CHECK_ENABLED': '1'})   # employment screening switched on
    def test_off_operations_never_queue_paid_calls(self):
        rules = vr.validate({'court': {'requirement': 'off'}, 'fir': {'requirement': 'optional'}})
        self.assertEqual(vr.off_operations(rules), {'individual_search', 'individual_result'})

    def test_employment_switch_reads_only_the_listed_values(self):
        import bgv_policy
        for value in ('1', 'true', 'TRUE', 'yes', 'on', ' On '):
            self.assertTrue(bgv_policy.employment_check_enabled({'DHASHU_EMPLOYMENT_CHECK_ENABLED': value}), value)
        for value in ('', '0', 'false', 'no', 'off', 'enabled', '2'):
            self.assertFalse(bgv_policy.employment_check_enabled({'DHASHU_EMPLOYMENT_CHECK_ENABLED': value}), value)
        self.assertFalse(bgv_policy.employment_check_enabled({}))

    @patch.dict(os.environ, {'DHASHU_EMPLOYMENT_CHECK_ENABLED': '0'})
    def test_employment_switched_off_is_off_whatever_the_saved_rule(self):
        for scope in ('salaried', 'everyone'):
            rules = vr.validate({'employment': {'requirement': 'required', 'scope': scope}})
            self.assertEqual(vr.requirement(rules, 'employment', {'employment_category': 'Salaried'}), 'off')
            self.assertNotIn('Employment', vr.blocking(rules, {'employment_category': 'Salaried'}, {'employment': ('not_confirmed', None)}))
            self.assertTrue({'current_employer', 'employment_history'} <= vr.off_operations(rules))
        self.assertNotIn('digilocker_details', vr.off_operations(vr.DEFAULTS))        # the DigiLocker details check still runs
        self.assertIn('digilocker_details', vr.off_operations(vr.validate({'documents': {'requirement': 'off'}})))


class RulesInActionTests(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.m = Member(self.conn); self.m.as_on_production()       # court + FIR not collected, employment not confirmed
        vr._cache.clear(); self.addCleanup(vr._cache.clear)

    def save(self, rules):
        return vr.save(self.conn, rules, 'admin1', 'test change')

    def collect(self, ops=('individual_result', 'fir_result')):
        for op in ops:
            bgv_repair.recheck_result(self.conn, self.m.uid, self.m.row(op)['id'], REASON)
        self.m.worker()

    def status(self):
        return db.fetch_one(self.conn, 'User', id=self.m.uid)['bgv_status']

    def test_defaults_keep_todays_behaviour(self):
        self.collect()
        self.assertEqual(self.status(), 'pending')                     # employment (Salaried) still open
        bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'satisfied', REASON, 'admin1')
        self.assertEqual(self.status(), 'verified')

    def test_employment_switched_off_never_blocks_approval_and_is_hidden_from_review(self):
        # DHASHU_EMPLOYMENT_CHECK_ENABLED off (the default): the Salaried member's earlier employment row (not confirmed)
        # stays stored as it is, is in no review queue, cannot be reviewed, and court + FIR alone verify the member.
        with patch.dict(os.environ, {'DHASHU_EMPLOYMENT_CHECK_ENABLED': '0'}):
            earlier = self.m.row('current_employer')
            board = json.dumps(bgv_repair.board(self.conn, can_act=True))
            self.assertNotIn('"employment"', board); self.assertNotIn('Employment', board)
            self.assertNotIn('employment', [c['check'] for c in bgv_repair.member_checks(self.conn, self.m.uid)['checks']])
            import verification_reset
            self.assertFalse([i for i in verification_reset.candidates(self.conn) if i['step'] == 'current_employer'])
            with self.assertRaises(ApiError):
                bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'satisfied', REASON, 'admin1')
            self.collect()
            self.assertEqual(self.status(), 'verified')
            self.assertNotIn('employment', [c['check'] for c in bgv_repair.member_status(self.conn, self.m.uid)['checks']])
            self.assertEqual(dict(self.m.row('current_employer')), dict(earlier))        # historical row untouched
            self.assertNotIn('current_employer', self.m.calls); self.assertNotIn('employment_history', self.m.calls)

    def test_turning_fir_off_verifies_a_member_waiting_only_on_fir_with_the_impact_count(self):
        self.collect(('individual_result',))                          # court collected, FIR still not collected
        bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'satisfied', REASON, 'admin1')
        self.assertEqual(self.status(), 'pending')
        new = vr.validate({'fir': {'requirement': 'off'}})
        self.assertEqual(vr.impact(self.conn, new)['verify_now'], 1)
        self.save(new)
        self.assertEqual(vr.apply_change(self.conn)['verified'], 1)
        self.assertEqual(self.status(), 'verified')
        status = bgv_repair.member_status(self.conn, self.m.uid)
        self.assertNotIn('fir', [c['check'] for c in status['checks']])   # Off is hidden from the member

    def test_manual_review_makes_a_clean_result_wait_for_satisfied(self):
        self.save(vr.validate({'court': {'review': 'manual'}}))
        self.collect()
        bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'satisfied', REASON, 'admin1')
        self.assertEqual(self.status(), 'pending')                     # court passed but "Always review" is on
        court = next(c for c in bgv_repair.member_checks(self.conn, self.m.uid)['checks'] if c['check'] == 'court')
        self.assertEqual((court['plain'], court['actions']), ('Passed: waiting for your review', ['satisfied', 'not_satisfied']))
        card = next(c for c in bgv_repair.board(self.conn, can_act=True)['needs_action'] if c['user_id'] == self.m.uid)
        self.assertEqual(next(r for r in card['checks'] if r['check'] == 'court')['words'], 'Passed: waiting for your review')
        bgv_repair.review_check(self.conn, self.m.uid, 'court', 'satisfied', REASON, 'admin1')
        self.assertEqual(self.status(), 'verified')
        with self.assertRaises(ApiError):
            bgv_repair.review_check(self.conn, self.m.uid, 'fir', 'waived', REASON, 'admin1')   # never waived

    def test_final_approval_waits_for_the_owner(self):
        self.save(vr.validate({'final_approval': {'enabled': True}}))
        self.collect()
        bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'satisfied', REASON, 'admin1')
        self.assertEqual(self.status(), 'pending')
        card = next(c for c in bgv_repair.board(self.conn, can_act=True)['needs_action'] if c['user_id'] == self.m.uid)
        self.assertEqual(card['final_approval'], {'waiting': True, 'can_approve': True})
        self.assertIn('Final approval waiting', card['blockers'])
        self.assertEqual(bgv_repair.member_status(self.conn, self.m.uid)['final_approval'], {'enabled': True, 'approved': False, 'waiting': True})
        with patch('push_service.notify') as notify:
            out = bgv_repair.approve(self.conn, self.m.uid, '', 'admin1')
        self.assertEqual(out['overall_label'], 'Verified')
        self.assertEqual(notify.call_count, 1)                         # "Your verification is complete", once
        with self.assertRaises(ApiError):
            bgv_repair.approve(self.conn, self.m.uid, '', 'admin1')

    def test_optional_found_record_never_blocks_but_is_listed(self):
        self.save(vr.validate({'employment': {'requirement': 'optional'}}))
        self.m.employment('history_available')
        self.collect()
        import self_signup
        self_signup.reconcile(self.conn, self.m.uid)                   # as when the member next opens the app
        self.assertEqual(self.status(), 'verified')                    # optional: never blocks
        self.save(vr.validate({}))                                     # (back to defaults: verified stays verified)
        self.assertEqual(self.status(), 'verified')

    def test_optional_found_record_shows_in_needs_your_action(self):
        self.save(vr.validate({'court': {'requirement': 'optional'}}))
        board = bgv_repair.board(self.conn, can_act=True)
        card = next(c for c in board['needs_action'] if c['user_id'] == self.m.uid)
        # next-fixes item 3 (owner, 2 Dec; deliberately changed): still listed for the owner, now as information
        # only, never under "Blocked by" (was card['blockers']).
        self.assertIn('Extra check: Court result not collected (not blocking)', card['info'])
        self.assertNotIn('Extra check: Court result not collected (not blocking)', card['blockers'])

    def test_verified_members_are_never_unverified_by_a_rule_change(self):
        self.collect()
        bgv_repair.review_check(self.conn, self.m.uid, 'employment', 'satisfied', REASON, 'admin1')
        self.assertEqual(self.status(), 'verified')
        self.save(vr.validate({'court': {'review': 'manual'}, 'documents': {'requirement': 'required'}, 'final_approval': {'enabled': True}}))
        vr.apply_change(self.conn)
        self.assertEqual(self.status(), 'verified')
        self.assertNotIn(self.m.uid, vr.impact(self.conn, vr.validate({}))['_verify_ids'])   # a verified member is never part of a change


class SchedulingTests(Base):
    """off = never queued (no paid call); turning it back on starts it once (deterministic request ids)."""
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.m = Member(self.conn); vr._cache.clear(); self.addCleanup(vr._cache.clear)

    def test_off_check_is_never_queued_and_required_again_starts_it_once(self):
        vr.save(self.conn, vr.validate({'fir': {'requirement': 'off'}}), 'admin1', 'off for a week')
        with patch('bgv_app.Client.execute', side_effect=self.m.execute):
            for _ in range(3):
                bgv_bundle.schedule(self.conn); bgv_app.work_one(self.conn)
        self.assertEqual(db.fetch_all(self.conn, 'BgvRequest', operation='fir_search'), [])
        self.assertNotIn('fir_search', self.m.calls)                   # no paid call
        vr.save(self.conn, vr.validate({}), 'admin1', 'back on')
        for _ in range(3):
            bgv_bundle.schedule(self.conn)                             # repeated passes / repeated saves
        self.assertEqual(len(db.fetch_all(self.conn, 'BgvRequest', operation='fir_search')), 1)


class RulesRouteTests(Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, ENV); env.start(); self.addCleanup(env.stop)
        self.m = Member(self.conn); self.m.as_on_production()
        vr._cache.clear(); self.addCleanup(vr._cache.clear)
        self.tick = 1

    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def code(self):
        self.tick += 1
        return security.code(self.secret, self.now // 30 + self.tick), self.now + self.tick * 30

    def explicit(self, body):
        # quick-fixes item 19 (owner, 2 Dec; deliberately changed, same intent): a save now sends EVERY setting
        # explicitly plus the list of settings the owner changed. A partial change in these tests is expanded from
        # the current rules, declaring exactly what it changes.
        partial = body.get('rules')
        if not isinstance(partial, dict) or not partial or set(partial) - set(vr.STEPS) - {vr.FINAL} or not all(isinstance(v, dict) for v in partial.values()):
            return body
        full = copy.deepcopy(vr.current(self.conn)['rules'])
        for key, fields in partial.items():
            full[key] = {**full[key], **fields}
        return {**body, 'rules': full, 'changes': [{'key': k, 'field': f} for k, fields in partial.items() for f in fields]}

    def post(self, path, body, fresh=True):
        if path == '/api/verification/rules' and 'changes' not in body:
            body = self.explicit(body)
        if fresh and 'code' not in body:
            code, at = self.code(); body = {**body, 'code': code}
            with patch('time.time', return_value=at):
                return self.client.post(path, json=body, headers=self.headers())
        return self.client.post(path, json=body, headers=self.headers())

    def test_owner_reads_previews_saves_restores_with_totp_and_audit(self):
        self.login()
        page = self.client.get('/api/reports/rules').get_json()
        self.assertEqual((page['version'], page['environment']), (0, 'test'))
        self.assertEqual([f['key'] for f in page['fixed']], ['phone', 'payment', 'identity', 'face'])
        preview = self.client.post('/api/verification/rules/preview', json={'rules': {'fir': {'requirement': 'off'}}}, headers=self.headers()).get_json()
        self.assertEqual(preview['diff'][0]['to'], 'Off')
        self.assertIn('verify_now', preview); self.assertNotIn('_verify_ids', preview)
        r = self.post('/api/verification/rules', {'rules': {'fir': {'requirement': 'off'}}})
        self.assertEqual(r.status_code, 200, r.get_json()); self.assertEqual(r.get_json()['version'], 1)
        history = self.client.get('/api/reports/rules').get_json()['history']
        self.assertEqual((history[0]['version'], history[0]['reason'], history[0]['created_by']), (1, 'Verification rules changed by the owner', 'office@shuddhasangama.org'))
        r = self.post('/api/verification/rules/restore', {'version': 0, 'reason': 'back to the defaults'})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(vr.current(self.conn)['rules'], vr.DEFAULTS)
        self.assertEqual(len(vr.history(self.conn)), 2)                   # never deleted
        actions = [row['action'] for row in self.conn.execute('SELECT action FROM "AdminAudit" WHERE section=?', ('rules',)).fetchall()]
        for expected in ('verification_rules_saved', 'verification_rules_restored', 'report_view'):
            self.assertIn(expected, actions)

    def test_totp_is_required_and_cannot_be_replayed(self):
        self.login()
        for code in (None, '', '000000', '12345a'):
            body = {'rules': {'fir': {'requirement': 'off'}}, **({'code': code} if code is not None else {})}
            r = self.client.post('/api/verification/rules', json=body, headers=self.headers())
            self.assertIn(r.status_code, (400, 403), code)
        code, at = self.code()
        with patch('time.time', return_value=at):
            self.assertEqual(self.client.post('/api/verification/rules', json=self.explicit({'rules': {'fir': {'requirement': 'off'}}, 'code': code}), headers=self.headers()).status_code, 200)
            again = self.client.post('/api/verification/rules', json=self.explicit({'rules': {'fir': {'requirement': 'optional'}}, 'code': code}), headers=self.headers())
        self.assertEqual((again.status_code, again.get_json()['code']), (403, 'totp_required'))
        self.assertEqual(vr.current(self.conn)['version'], 1)

    def test_crafted_requests_are_refused(self):
        self.login()
        for rules in ({'face': {'requirement': 'off'}}, {'court': {'requirement': 'nope'}}, {'unknown': {}}, 'not an object'):
            r = self.post('/api/verification/rules', {'rules': rules})
            self.assertEqual(r.status_code, 400, rules)
        self.assertEqual(self.post('/api/verification/rules', {'rules': {}, 'extra': 1}).status_code, 400)
        self.assertEqual(self.post('/api/verification/rules', {'rules': {'fir': {'requirement': 'off'}}, 'reason': 'x' * 1001}).status_code, 400)
        self.assertEqual(vr.current(self.conn)['version'], 0)
        r = self.client.post('/api/verification/rules', json={'rules': {}, 'code': '123456'}, headers={'Origin': 'http://localhost'})
        self.assertEqual(r.status_code, 403)                              # no CSRF token

    def test_live_mode_needs_typed_confirm_to_weaken_court_or_fir(self):
        self.login()
        with patch('verification_rules.environment', return_value='live'):
            r = self.post('/api/verification/rules', {'rules': {'court': {'requirement': 'optional'}}})
            self.assertEqual((r.status_code, r.get_json()['code']), (400, 'confirm_required'))
            r = self.post('/api/verification/rules', {'rules': {'court': {'requirement': 'optional'}}, 'confirm': 'CONFIRM'})
            self.assertEqual(r.status_code, 200, r.get_json())

    def test_rate_limited(self):
        self.login()
        with patch('auth_sessions.throttle', return_value=False):
            r = self.post('/api/verification/rules', {'rules': {'fir': {'requirement': 'off'}}})
        self.assertEqual(r.status_code, 429)

    def test_non_owners_and_signed_out_callers_get_nothing(self):
        for path in ('/api/reports/rules',):
            self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get('/api/reports/rules', headers={'Authorization': 'Bearer member-token'}).status_code, 401)
        self.login(role='support')
        self.assertEqual(self.client.get('/api/reports/rules').status_code, 403)
        for path, body in (('/api/verification/rules', {'rules': {}}), ('/api/verification/rules/preview', {'rules': {}}),
                           ('/api/verification/rules/restore', {'version': 0}), ('/api/verification/approve', {'user_id': self.m.uid})):
            self.assertEqual(self.post(path, body).status_code, 403, path)
        self.assertEqual(vr.current(self.conn)['version'], 0)

    def test_final_approval_route_owner_only_and_audited(self):
        self.login()
        r = self.client.post('/api/verification/approve', json={'user_id': self.m.uid}, headers=self.headers())
        self.assertEqual(r.status_code, 409)                              # final approval is off
        self.assertIn('final_approval_given_refused', [row['action'] for row in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()])


class RulesItem19Tests(RulesRouteTests):
    """quick-fixes item 19 (owner, 2 Dec): with the DEFAULT rules the page showed "Auto-pass clean results" OFF. The server
    always held review = auto; the switch was bound inverted. A save must be explicit, and can never change a setting the
    owner did not touch."""

    def test_server_holds_auto_pass_on_by_default(self):
        self.login()
        page = self.client.get('/api/reports/rules').get_json()
        self.assertEqual({k: page['rules'][k]['review'] for k in ('court', 'fir', 'employment')}, {'court': 'auto', 'fir': 'auto', 'employment': 'auto'})

    def test_a_save_must_send_every_setting(self):
        self.login()
        code, at = self.code()
        with patch('time.time', return_value=at):
            r = self.client.post('/api/verification/rules', json={'rules': {'fir': {'requirement': 'off'}}, 'code': code, 'changes': [{'key': 'fir', 'field': 'requirement'}]}, headers=self.headers())
        self.assertEqual((r.status_code, r.get_json()['code']), (400, 'incomplete_rules'))
        self.assertEqual(vr.current(self.conn)['version'], 0)

    def test_a_setting_the_owner_did_not_touch_can_never_change(self):
        self.login()
        rules = copy.deepcopy(vr.DEFAULTS)
        rules['fir']['requirement'] = 'off'
        rules['court']['review'] = 'manual'                              # e.g. a wrong default on the page
        r = self.post('/api/verification/rules', {'rules': rules, 'changes': [{'key': 'fir', 'field': 'requirement'}]})
        self.assertEqual((r.status_code, r.get_json()['code']), (409, 'unexpected_change'))
        self.assertIn('Court record', r.get_json()['error'])
        self.assertEqual(vr.current(self.conn)['version'], 0)            # nothing saved
        rules['court']['review'] = 'auto'
        r = self.post('/api/verification/rules', {'rules': rules, 'changes': [{'key': 'fir', 'field': 'requirement'}]})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual([(d['key'], d['field']) for d in r.get_json()['diff']], [('fir', 'requirement')])
        self.assertEqual(vr.current(self.conn)['rules']['court']['review'], 'auto')

    def test_changes_list_is_validated(self):
        self.login()
        for bad in ('fir', [{'key': 'fir'}], [{'key': 'fir', 'field': 'requirement', 'x': 1}], [7]):
            r = self.post('/api/verification/rules', {'rules': copy.deepcopy(vr.DEFAULTS), 'changes': bad})
            self.assertEqual(r.status_code, 400, bad)
