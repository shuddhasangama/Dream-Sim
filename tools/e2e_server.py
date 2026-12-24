"""Local backend for browser end-to-end tests (cq-playwright). LOCAL ONLY.

    python tools/e2e_server.py [--port 5055] [--payments]

--payments (payments-verify): billing in TEST mode with NO bypass, a fake PayU inside this
process (no network) and a test-only /__e2e/payu/pay endpoint that plays the part of PayU's
hosted page (a captured payment and PayU's signed return fields, made with a throwaway local salt).

Starts the real Flask app on 127.0.0.1 with:
- a fresh SQLite database in a temporary folder (deleted on exit), never
  dhashu_local / dhashu_test / anything remote (DATABASE_URL is removed);
- three seeded synthetic members test_owner, test_partner (a compatible pair) and
  test_stranger, each with a complete profile, verified and in Dating;
- the local harness (loopback sign-in as a seeded member, no OTP, no provider);
- the simulated clock (tests move it through POST /api/v1/simulated-clock);
- providers mocked in this process only: the date-day face check always passes
  (a random 5% simulated failure must not make the journey flaky), no SMS,
  payments, Signzy, OpenAI or PayU calls are possible (their settings are
  removed and the app's own off-switches apply).
Refuses to start if any production marker is present.
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PRODUCTION_MARKERS = ('RAILWAY_ENVIRONMENT', 'RAILWAY_PROJECT_ID', 'RAILWAY_SERVICE_ID')
REMOVE = ('DATABASE_URL', 'TEST_DATABASE_URL', 'ADMIN_REPORT_DATABASE_URL', 'TWILIO_ACCOUNT_SID', 'TWILIO_AUTH_TOKEN',
          'TWILIO_VERIFY_SERVICE_SID', 'MSG91_AUTH_KEY', 'OPENAI_API_KEY', 'PAYU_MERCHANT_KEY', 'PAYU_MERCHANT_SALT', 'PAYU_TEST_MERCHANT_KEY', 'PAYU_TEST_MERCHANT_SALT',
          'SIGNZY_API_KEY', 'SIGNZY_TEST_API_KEY', 'SIGNZY_PRODUCTION_API_KEY', 'SIGNZY_ENV', 'SIGNZY_PRODUCTION_ENABLED', 'SENTRY_DSN')   # speed-verify: the real key names too
MEMBERS = {'test_delete_partner': 'male', 'test_owner': 'female', 'test_partner': 'male', 'test_stranger': 'female',
           # A second compatible pair in another city (Ramya tasks journey): it only ever
           # matches itself, so the Bangalore pair still sees exactly one match.
           'test_r_owner': 'female', 'test_r_partner': 'male',
           # e2e-flow: a third pair (Delhi) for the entry-to-exit journey, independent of the others.
           'test_e_owner': 'female', 'test_e_partner': 'male',
           # guru-batch: a fourth pair (Chennai) for the two-member Guru journey.
           'test_g_owner': 'female', 'test_g_partner': 'male'}
PHONES = {'test_delete_partner': '+919876500020', 'test_owner': '+919876500011', 'test_partner': '+919876500012', 'test_stranger': '+919876500013',
          'test_r_owner': '+919876500014', 'test_r_partner': '+919876500015',
          'test_e_owner': '+919876500016', 'test_e_partner': '+919876500017',
          'test_g_owner': '+919876500018', 'test_g_partner': '+919876500019'}
DELETE_CHECK_MEMBER, DELETE_CHECK_PASSWORD = 'test_stranger', 'local only delete check'   # synthetic, test server only
CITIES = {'test_delete_partner': ('Bangalore', 'hsr-layout'), 'test_stranger': ('Bangalore', 'hsr-layout'),
          'test_r_owner': ('Mumbai', 'bandra-west'), 'test_r_partner': ('Mumbai', 'bandra-west'),
          'test_e_owner': ('Delhi', 'hauz-khas'), 'test_e_partner': ('Delhi', 'hauz-khas'),
          'test_g_owner': ('Chennai', 'nungambakkam'), 'test_g_partner': ('Chennai', 'nungambakkam')}


def prepare_environment(tmp):
    for marker in PRODUCTION_MARKERS:
        if os.environ.get(marker):
            raise SystemExit(f'Refusing to start: {marker} is set (this is a local test server).')
    for name in REMOVE:
        os.environ.pop(name, None)
    os.environ.update({
        'DHASHU_LOCAL_HARNESS': '1', 'AUTH_ENABLED': '0', 'DHASHU_SIMULATED_CLOCK': 'true', 'DEMO_MODE': '1',
        'BETA_DATE_SIMULATION_ENABLED': '1', 'DHASHU_PAYMENT_BYPASS': '1', 'DHASHU_GURU_AI_ENABLED': '0',
        'DHASHU_BILLING_MODE': 'sandbox',   # only so /billing renders; its API is stubbed in the browser test
        'SECRET_KEY': 'e2e-local-only-secret-key-not-for-any-deployment-0001',
        'DHASHU_DB_POOL': '0', 'DHASHU_SCHEMA_INIT': 'once',
        # prd-waitlist: throwaway local keys so the invite journey can run (never deployed).
        'DHASHU_WAITLIST_ENABLED': '1', 'WAITLIST_HASH_KEY': 'e2e-local-only-waitlist-hash-key-0001',
        'WAITLIST_ENCRYPTION_KEY': 'ZTJlLWxvY2FsLW9ubHktd2FpdGxpc3Qta2V5LTAwMDE=',
        # guru-batch: Guru on, with a key generated for this run only (never stored); AI stays off.
        'DHASHU_GURU_ENABLED': '1',
    })
    from cryptography.fernet import Fernet
    os.environ['DHASHU_GURU_ENCRYPTION_KEY'] = Fernet.generate_key().decode()
    return Path(tmp) / 'e2e.db'


# payments-verify: throwaway, local-only values (never a real key; the fake gateway below
# answers every PayU call in this process, so nothing can reach PayU).
PAYMENT_ENV = {'DHASHU_BILLING_MODE': 'test', 'DHASHU_PAYMENT_BYPASS': '0', 'DHASHU_PAYMENT_PROVIDER': 'payu',
               'PAYU_TEST_MERCHANT_KEY': 'e2elocalonlykey', 'PAYU_TEST_MERCHANT_SALT': 'e2e-local-only-payu-salt-0001'}


def install_fake_payu(app):
    import uuid
    from flask import jsonify, request
    import billing_payu
    state = {'txns': {}, 'refunds': {}}       # txnid -> payment; mihpayid -> {request_id: refund}

    def call(client, command, *variables):
        if command == 'verify_payment':
            txnid = str(variables[0])
            found = state['txns'].get(txnid)
            return {'transaction_details': {txnid: dict(found) if found else {'status': 'Not Found'}}}
        if command == 'cancel_refund_transaction':
            mihpayid, token, amount = (str(v) for v in variables[:3])
            request_id = uuid.uuid4().hex[:20]
            state['refunds'].setdefault(mihpayid, {})[request_id] = {'action': 'refund', 'status': 'success', 'amt': amount,
                                                                     'token': token, 'request_id': request_id}
            return {'status': 1, 'request_id': request_id}
        if command == 'check_action_status':
            mihpayid = str(variables[0])
            return {'transaction_details': {mihpayid: dict(state['refunds'][mihpayid]) if mihpayid in state['refunds']
                                            else 'No action status found'}}
        raise RuntimeError('fake PayU: unexpected call')
    billing_payu.PayU.call = call

    def pay():
        # Test server only: what PayU's hosted page sends the browser back with after a successful payment.
        import db
        body = request.get_json(force=True)
        conn = db.get_connection()
        try:
            import auth_sessions   # works on SQLite (browser tests) and PostgreSQL (local load runs)
            row = auth_sessions.sql(conn, 'SELECT id, provider_id, amount FROM "BillingPurchase" WHERE id = ?', (body['purchase_id'],)).fetchone()
        finally:
            conn.close()
        txnid, amount = row['provider_id'], billing_payu.rupees(row['amount'])
        mihpayid = str(uuid.uuid4().int)[:15]
        state['txns'][txnid] = {'txnid': txnid, 'status': 'success', 'unmappedstatus': 'captured', 'mihpayid': mihpayid,
                                'transaction_amount': amount, 'error_code': 'E000'}
        fields = {'key': PAYMENT_ENV['PAYU_TEST_MERCHANT_KEY'], 'txnid': txnid, 'amount': amount, 'productinfo': 'DhaShu',
                  'firstname': 'Member', 'email': 'support@example.test', 'status': 'success', 'unmappedstatus': 'captured',
                  'mihpayid': mihpayid, 'udf1': row['id'], 'udf2': '', 'udf3': '', 'udf4': '', 'udf5': ''}
        fields['hash'] = billing_payu.response_hash(fields, PAYMENT_ENV['PAYU_TEST_MERCHANT_SALT'])
        return jsonify(fields=fields)
    app.add_url_rule('/__e2e/payu/pay', 'e2e_payu_pay', pay, methods=['POST'])


def seed(db_path):
    import db
    import onboarding
    from test_enrollment_api import sections
    conn = db.get_connection(db_path)
    db.init_db(conn)
    for uid, gender in MEMBERS.items():
        city, neighbourhood = CITIES.get(uid, ('Bangalore', 'indiranagar'))
        data = sections()
        stats = onboarding.validate_stats(data['stats'])['stats']
        stats.update(age=30, height_cm=170, profession=onboarding.STAT_OPTIONS['profession'][0],
                     education=onboarding.STAT_OPTIONS['education'][0],
                     marital_history=onboarding.STAT_OPTIONS['marital_history'][0],
                     languages=[onboarding.STAT_OPTIONS['languages'][0]],
                     # Client answer 3: date preferences are needed before accepting a match.
                     diet=stats.get('diet') or 'Vegetarian', neighbourhoods=[neighbourhood],
                     cuisine=stats.get('cuisine') or ['South Indian'],
                     budget=stats.get('budget') or [onboarding.STAT_OPTIONS['budget'][1]])
        row = onboarding.build_user_row(uid, city, gender, stats, onboarding.build_visions(**data['vision']),
                                        data['activities'], journey_state='dating', bgv_status='verified')
        reach_km = 30 if uid in CITIES else 5000   # mutual matching: the Mumbai and Delhi pairs never reach other cities
        row['preferences_json'] = db.json_field({'fixed': {'dealbreakers': []}, 'adjustable': {'distance_km': [0, reach_km]}})
        db.insert_row(conn, 'User', row)
        # A sign-in account like a real member's (the date-day face simulation is only
        # offered to members with one). Synthetic numbers; no SMS is ever sent.
        account = {'id': 'acct_' + uid, 'user_id': uid, 'phone': PHONES[uid], 'auth_enabled': 1,
                   'verified_phone': 1, 'verification_required': 1, 'created_at': 'e2e'}
        if uid == DELETE_CHECK_MEMBER:
            # adithya-merge (A-to-Z): account deletion is confirmed with a password or an SMS code.
            # No SMS is ever sent from tests, so this one synthetic member has a local-only password.
            from werkzeug.security import generate_password_hash
            account['password_hash'] = generate_password_hash(DELETE_CHECK_PASSWORD, method='scrypt')
        db.insert_row(conn, 'Account', account)
    conn.commit()
    conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=int, default=5055)
    parser.add_argument('--payments', action='store_true')
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix='dhashu-e2e-') as tmp:
        db_path = prepare_environment(tmp)
        if args.payments:
            os.environ.update(PAYMENT_ENV)
        import db
        db.DEFAULT_DB_PATH = db_path
        real_get_connection = db.get_connection
        db.get_connection = lambda *a, **k: real_get_connection(db_path)
        seed(db_path)
        from unittest import mock
        mock.patch('dateplan.verify_face', return_value=True).start()
        import app as member_app
        member_app.SIM_STATE_PATH = Path(tmp) / 'sim_state.json'
        member_app.set_clock(member_app.clock_module.SimulationClock.at(1, 'Mon', 12))
        import ceremony, chemistry, guru_dating
        from flask import jsonify

        def e2e_constants():
            # Test server only: the values a scripted journey must send (never in the real app).
            return jsonify(acks={k: list(ceremony.ack_keys(k)) for k in (ceremony.DATE_AGREEMENT, ceremony.RELATIONSHIP_ENTRY, ceremony.STAGE_GATE)},
                           kinds={'date': ceremony.DATE_AGREEMENT, 'relationship_entry': ceremony.RELATIONSHIP_ENTRY, 'stage_gate': ceremony.STAGE_GATE},
                           green_flags=list(guru_dating.GREEN_FLAGS[:2]),
                           chemistry_keys=[*chemistry.MANDATORY_KEYS, *chemistry.INTIMACY_MANDATORY_KEYS],
                           delete_check={'member': DELETE_CHECK_MEMBER, 'password': DELETE_CHECK_PASSWORD})
        member_app.app.add_url_rule('/__e2e/constants', 'e2e_constants', e2e_constants)

        def e2e_waitlist_invite():
            # Test server only: one synthetic waitlist entry and its invite code (what the
            # owner's admin view would create). Returns the code once, like the admin view.
            import uuid as _uuid
            import waitlist_invites
            import waitlist_service
            conn = db.get_connection()
            try:
                email = 'e2e-' + _uuid.uuid4().hex[:8] + '@example.invalid'
                waitlist_service.submit(conn, {'email': email, 'market_id': 'IN-BLR', 'gender': 'A woman', 'age_band': '30–34',
                                               'neighbourhoods': [], 'consent': True, 'consent_version': waitlist_service.CONSENT_VERSION})
                entry = conn.execute('SELECT id FROM "WaitlistEntry" WHERE contact_hash = ?', (waitlist_service.digest('email:' + email),)).fetchone()['id']
                return jsonify(waitlist_invites.create(conn, entry, 'e2e-owner'))
            finally:
                conn.close()

        def e2e_signup():
            # Test server only: exactly what an approved sign-up OTP creates (self_signup
            # .create_account) plus a mobile session, since this server has no SMS.
            import random
            import auth_sessions
            import self_signup
            conn = db.get_connection()
            try:
                with auth_sessions.transaction(conn):
                    account = self_signup.create_account(conn, '+9198765%05d' % random.randint(20000, 99999))
                    tokens = auth_sessions.issue_in_transaction(conn, account['user_id'], 'mobile', harness=True)
                # The local harness has no OTP session to submit the secure Stats route.
                from flask import request
                if request.args.get('stats') == '1':
                    self_signup.save_stats(conn, account['user_id'], {
                        'age': 30, 'gender': 'female', 'city': 'Bangalore', 'fields': {},
                        'health': {'disclosure': 'undisclosed', 'categories': [], 'note': '', 'consent': False}})
                return jsonify({**tokens, 'user_id': account['user_id']})
            finally:
                conn.close()
        if args.payments:
            install_fake_payu(member_app.app)
        def e2e_exit_expire():
            # Test server only (feat-exit): put one exit's 72-hour partner window in the past.
            from flask import request as _request
            conn = db.get_connection()
            try:
                conn.execute('UPDATE "Exit" SET partner_deadline = ? WHERE id = ?', ('2000-01-01T00:00:00+00:00', _request.get_json(force=True)['exit_id']))
                conn.commit()
                return jsonify(ok=True)
            finally:
                conn.close()
        member_app.app.add_url_rule('/__e2e/exit/expire', 'e2e_exit_expire', e2e_exit_expire, methods=['POST'])
        member_app.app.add_url_rule('/__e2e/waitlist-invite', 'e2e_waitlist_invite', e2e_waitlist_invite, methods=['POST'])
        member_app.app.add_url_rule('/__e2e/signup', 'e2e_signup', e2e_signup, methods=['POST'])

        def e2e_form_page(name):
            # Test server only (dec3 phone fixes P): this server runs without secure sign-in, so /signin redirects
            # to /signup. The real sign-in template (and sign-up / contact states that need set-up) are rendered
            # here with sample values, to check the shared form layout in a browser. Reads and changes nothing.
            from flask import abort, render_template
            contact = {'satisfied': False, 'can_deliver': True, 'email': 'member@example.invalid', 'phone': '+919876500099',
                       'verified_email': False, 'verified_phone': False}
            pages = {
                'signin': lambda: render_template('signin.html', challenge=None, message=None, error=None),
                'signin-code': lambda: render_template('signin.html', challenge=True, message='We sent a code.',
                                                       error='That code is not right.'),
                'signup': lambda: render_template('signup.html', draft={'email': '', 'phone': ''}, hints=None, error=None, wizard_steps=[]),
                'signup-hints': lambda: render_template('signup.html', draft={'email': 'not-an-email', 'phone': '12'},
                                                        hints={'email_looks_valid': False, 'phone_looks_valid': False},
                                                        error='That phone number is already in use.', wizard_steps=[]),
                'verify-contact': lambda: render_template('verify_contact.html', state=contact, sent=None, channel_sent=None),
            }
            if name not in pages:
                abort(404)
            return pages[name]()
        member_app.app.add_url_rule('/__e2e/form/<name>', 'e2e_form_page', e2e_form_page)
        from waitress import serve
        print(f'E2E backend on http://127.0.0.1:{args.port} (temporary SQLite, seeded {", ".join(MEMBERS)})', flush=True)
        serve(member_app.app, host='127.0.0.1', port=args.port, threads=4, _quiet=True)


if __name__ == '__main__':
    main()
