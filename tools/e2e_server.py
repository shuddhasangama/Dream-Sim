"""Local backend for browser end-to-end tests (cq-playwright). LOCAL ONLY.

    python tools/e2e_server.py [--port 5055]

Starts the real Flask app on 127.0.0.1 with:
- a fresh SQLite database in a temporary folder (deleted on exit), never
  dhashu_local / dhashu_test / anything remote (DATABASE_URL is removed);
- three seeded synthetic members test_owner, test_partner (a compatible pair) and
  test_stranger, each with a complete profile, verified and in Dating;
- the local harness (loopback sign-in as a seeded member, no OTP, no provider);
- the simulated clock (tests move it through POST /api/v1/simulated-clock);
- providers mocked in this process only: the date-day face check always passes
  (a random 5% simulated failure must not make the journey flaky), no SMS,
  payments, Signzy, OpenAI or Razorpay calls are possible (their settings are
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
          'TWILIO_VERIFY_SERVICE_SID', 'MSG91_AUTH_KEY', 'OPENAI_API_KEY', 'RAZORPAY_KEY_ID', 'RAZORPAY_KEY_SECRET',
          'SIGNZY_API_KEY', 'SIGNZY_TEST_API_KEY', 'SIGNZY_PRODUCTION_API_KEY', 'SIGNZY_ENV', 'SIGNZY_PRODUCTION_ENABLED', 'SENTRY_DSN')   # speed-verify: the real key names too
MEMBERS = {'test_owner': 'female', 'test_partner': 'male', 'test_stranger': 'female',
           # A second compatible pair in another city (Ramya tasks journey): it only ever
           # matches itself, so the Bangalore pair still sees exactly one match.
           'test_r_owner': 'female', 'test_r_partner': 'male',
           # e2e-flow: a third pair (Delhi) for the entry-to-exit journey, independent of the others.
           'test_e_owner': 'female', 'test_e_partner': 'male',
           # guru-batch: a fourth pair (Chennai) for the two-member Guru journey.
           'test_g_owner': 'female', 'test_g_partner': 'male'}
PHONES = {'test_owner': '+919876500011', 'test_partner': '+919876500012', 'test_stranger': '+919876500013',
          'test_r_owner': '+919876500014', 'test_r_partner': '+919876500015',
          'test_e_owner': '+919876500016', 'test_e_partner': '+919876500017',
          'test_g_owner': '+919876500018', 'test_g_partner': '+919876500019'}
CITIES = {'test_r_owner': ('Mumbai', 'bandra-west'), 'test_r_partner': ('Mumbai', 'bandra-west'),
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
        db.insert_row(conn, 'Account', {'id': 'acct_' + uid, 'user_id': uid, 'phone': PHONES[uid], 'auth_enabled': 1,
                                        'verified_phone': 1, 'verification_required': 1, 'created_at': 'e2e'})
    conn.commit()
    conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=int, default=5055)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix='dhashu-e2e-') as tmp:
        db_path = prepare_environment(tmp)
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
                           chemistry_keys=[*chemistry.MANDATORY_KEYS, *chemistry.INTIMACY_MANDATORY_KEYS])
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
                return jsonify({**tokens, 'user_id': account['user_id']})
            finally:
                conn.close()
        member_app.app.add_url_rule('/__e2e/waitlist-invite', 'e2e_waitlist_invite', e2e_waitlist_invite, methods=['POST'])
        member_app.app.add_url_rule('/__e2e/signup', 'e2e_signup', e2e_signup, methods=['POST'])
        from waitress import serve
        print(f'E2E backend on http://127.0.0.1:{args.port} (temporary SQLite, seeded {", ".join(MEMBERS)})', flush=True)
        serve(member_app.app, host='127.0.0.1', port=args.port, threads=4, _quiet=True)


if __name__ == '__main__':
    main()
