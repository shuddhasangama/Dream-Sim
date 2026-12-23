r"""rel-docs: the environment variable list, generated from the code (never hand-edited).

    python tools/env_inventory.py           rewrite docs/ENVIRONMENT.md
    python tools/env_inventory.py --check   exit 1 if the document is out of date (test_env_inventory.py)

It finds every os.environ / os.getenv read in production code (tests, the load-test kit and
migrations are left out) and lists the name, which service reads it, whether the code needs it
(read as os.environ['X']) or has a fallback (os.environ.get / os.getenv), a short purpose and the
FORMAT of a value. It never prints a value: secret-looking names show "(secret)" and no default.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / 'docs' / 'ENVIRONMENT.md'
SKIP_PARTS = {'.venv', 'node_modules', 'Claude outputs', 'dev-reports', 'mobile', 'migrations', '__pycache__', 'load_test'}
READ = re.compile(r"""(?P<how>os\.environ\.get|os\.environ\.setdefault|os\.getenv|environ\.get|getenv|env\.get|_setting\(\s*env\s*,|os\.environ\[|environ\[)\(?\s*['"](?P<name>[A-Z][A-Z0-9_]{2,})['"]\s*(?P<rest>[,)\]])""")
SECRET = re.compile(r'(KEY|SALT|SECRET|TOKEN|PASSWORD|PASSWD|DSN|PRIVATE|CREDENTIAL|SERVICE_ACCOUNT)')

# The settings people actually set, in plain words. Anything not listed falls back to its group.
PURPOSE = {
    'DHASHU_MANUAL_CLOCK_START': 'Internal dating clock start in IST (YYYY-MM-DDTHH:00). Held in PostgreSQL until an operator advances it. Forbidden in production.',
    'DHASHU_AGREEMENT_SIGNZY_LIVE': 'Opt in to Signzy production date photo matching only with production DigiLocker evidence and Signzy production enabled.',
    'DATABASE_URL': 'The PostgreSQL database (Railway sets it).',
    'SECRET_KEY': 'Signs web sessions and peppers codes. 32+ characters. Required in production.',
    'AUTH_ENABLED': 'Real sign-in. On unless set to 0, which only works with the local harness.',
    'AUTH_PUBLIC_ORIGIN': 'The public https origin of the web service (cross-site write check).',
    'DHASHU_PROCESS_ROLE': 'web, worker or admin: what service_entrypoint starts.',
    'DHASHU_BGV_APP_ENABLED': 'The one BGV switch. 1 = the configured checks run. 0 = paused: sign-ups are saved, matching stays locked. skip = no checks: members are let in as "skipped". Admin > Payments > Gateways & switches overrides it. Set explicitly on all three services.',
    'DHASHU_PAYMENTS_ENABLED': 'Set 0 to pause new checkouts. Existing billing mode applies at 1 or when unset.',
    'DHASHU_TEST_REPEAT': 'Repeat the shared 30-minute rehearsal, advancing one week each cycle. Off by default.',
    'DHASHU_BILLING_MODE': 'disabled / sandbox / test / live_pilot / live (see docs/PAYMENTS.md).',
    'DHASHU_PAYMENT_BYPASS': 'Development bypass for paid steps; refused with live billing.',
    'DHASHU_BGV_AUTO_RESULT_RECHECKS': 'Automatic court/FIR result look-ups for up to 30 min (default 10; 0 turns them off).',
    'DHASHU_EMPLOYMENT_CHECK_ENABLED': 'Signzy employment screening. Off unless 1 / true / yes / on: no employer checks, PAN prompts or employment review; profession stays self-declared.',
    'DHASHU_PAYMENT_PROVIDER': 'payu: PayU is the only payment gateway. Unset is fine; any other value logs a warning and PayU is used.',
    'DHASHU_BILLING_PRICES_JSON': 'Price overrides in paise, e.g. {"verification":1000} = Rs 10 (minimum 100). One resolver for orders, app, receipts and admin. Unset = catalogue prices.',
    'DHASHU_PAY_PUBLIC_ORIGIN': 'Admin service: the https origin of the web service, used in payment links (falls back to AUTH_PUBLIC_ORIGIN).',
    'DHASHU_GATEWAY_ENCRYPTION_KEY': 'Encrypts gateway keys saved from the admin (Fernet key). The same value on web, worker and admin.',
    'PAYU_MERCHANT_KEY': 'PayU live merchant key. Server only.',
    'PAYU_MERCHANT_SALT': 'PayU live salt: signs and checks every PayU message. Server only, never in the app.',
    'PAYU_MERCHANT_ID': 'PayU merchant id (MID).',
    'PAYU_CLIENT_ID': 'PayU OAuth client id. Server only (kept for PayU APIs that need it; not used by checkout).',
    'PAYU_CLIENT_SECRET': 'PayU OAuth client secret. Server only (kept for PayU APIs that need it; not used by checkout).',
    'PAYU_TEST_MERCHANT_KEY': 'PayU test merchant key, used in test and sandbox modes.',
    'PAYU_TEST_MERCHANT_SALT': 'PayU test salt. Server only.',
    'DHASHU_GURU_TESTERS': 'Test mode only: comma-separated member ids that use Guru without a subscription (ignored in live; startup refused with live billing).',
    'DHASHU_PROVIDER_CHECK_LIMIT': 'Admin › Provider status checks per 10 minutes per admin (1-60, default 20).',
    'DHASHU_GURU_REPLY_COST_INR': 'Admin › Guru: rupees per AI reply for the 30-day OpenAI cost estimate (0-100; unset = no estimate).',
    'MSG91_AUTH_KEY': 'MSG91 OTP sending.',
    'MSG91_TEMPLATE_ID': 'The DLT-approved OTP template.',
    'SIGNZY_ENV': 'preproduction or production.',
    'SIGNZY_PRODUCTION_ENABLED': 'Must be 1 to call Signzy production.',
    'OPENAI_API_KEY': 'OpenAI: Guru replies and avatar images only.',
    'GOOGLE_PLACES_API_KEY': 'Restricted server key for Places API (New). Set on the web service only.',
    'DHASHU_PLACES_TIER': 'Text Search field set and billing tier. Choose pro or enterprise. Unset disables searches.',
    'DHASHU_PLACES_DAILY_LIMIT': 'Maximum Places attempts per IST day across the database, including retries. Default 180, maximum 750, zero pauses calls. Separate calendar month limits of 6,000 searches and 30,000 details apply in IST. Set the same daily limit on Admin for reporting.',
    'DHASHU_PLACES_DETAILS': 'Set to pro for on-demand Place Details lookups. Off by default.',
    'DHASHU_GURU_ENABLED': 'Guru conversations on/off.',
    'DHASHU_GURU_AI_ENABLED': 'Guru AI replies (off = guided answers).',
    'DHASHU_GURU_MODEL': 'OpenAI model for Guru.',
    'DHASHU_GURU_REASONING_EFFORT': 'minimal / low / medium / high (default low).',
    'DHASHU_GURU_ENCRYPTION_KEY': 'Encrypts private Guru conversations (Fernet key).',
    'DHASHU_AVATAR_MODEL': 'OpenAI image model for avatars.',
    'FIREBASE_SERVICE_ACCOUNT_JSON': 'Push notifications (FCM). Missing = push off quietly.',
    'DHASHU_DATA_ENCRYPTION_KEY': 'Encrypts member fields and push tokens (Fernet key).',
    'DHASHU_FIELD_ENCRYPTION': '1 = encrypt member fields on write.',
    'DHASHU_BLIND_INDEX_KEY': 'Keyed hash for phone lookups (32+ characters). Set before field encryption.',
    'SENTRY_DSN': 'Error reporting (Sentry). Set on web, worker and admin.',
    'WAITLIST_ENCRYPTION_KEY': 'Decrypts waitlist contacts (admin needs it too).',
    'ADMIN_PUBLIC_ORIGIN': 'The admin service\'s https origin.',
    'ADMIN_TOTP_ENCRYPTION_KEY': 'Encrypts admin two-factor secrets.',
    'ADMIN_REPORT_DATABASE_URL': 'The read-only reporting role for admin reports.',
    'DHASHU_OWNER_MEMBER_ID': 'The owner\'s own member id (test push from Provider status).',
    'DHASHU_OWNER_FIRST_NAME': 'The greeting in the OpenAI check on Provider status.',
    'DHASHU_LOCAL_HARNESS': 'Local development sign-in without SMS. Refused with any production setting.',
    'DEMO_MODE': 'The simulator / demo panel. Local only; refused in production.',
    'DHASHU_REACH_CACHE_SECONDS': 'How long a REACH pool is reused (default 15, 0 = off).',
    'DHASHU_DB_POOL': '1 = connection pool for PostgreSQL (default).',
    'DHASHU_DB_POOL_MAX': 'Connections per process in the pool.',
    'WEB_CONCURRENCY': 'Gunicorn worker processes.',
    'GUNICORN_THREADS': 'Threads per Gunicorn worker.',
    'PORT': 'The port Railway gives the web process.',
    'RAILWAY_ENVIRONMENT': 'Set by Railway; "production" turns the production guards on.',
}
GROUPS = [  # (prefix, purpose) for names not listed above
    ('SIGNZY_', 'Signzy (identity and background checks).'), ('PAYU_', 'PayU payments.'),
    ('MSG91_', 'MSG91 SMS codes.'), ('TWILIO_', 'Twilio SMS (fallback provider).'),
    ('DHASHU_GURU_', 'Guru.'), ('DHASHU_AVATAR_', 'AI avatar.'), ('DHASHU_PUSH_', 'Push notifications.'),
    ('DHASHU_BILLING_', 'Billing.'), ('DHASHU_PAY', 'Payments.'), ('DHASHU_DIGILOCKER', 'DigiLocker.'),
    ('DHASHU_LIVENESS', 'Live face check.'), ('DHASHU_FACE', 'Face match.'), ('DHASHU_WAITLIST', 'Website waitlist.'),
    ('WAITLIST_', 'Website waitlist.'), ('ADMIN_', 'Admin service.'), ('SENTRY_', 'Sentry error reporting.'),
    ('GUNICORN_', 'Web server tuning.'), ('DHASHU_DB_', 'Database connections.'), ('RAILWAY_', 'Set by Railway.'),
    ('DHASHU_ALERT', 'Alerts (docs/ALERTS.md).'), ('DHASHU_RATE', 'Rate limits.'), ('DHASHU_OTP', 'Sign-in codes.'),
    ('DHASHU_', 'App behaviour switch.'), ('BETA_', 'Beta test switch (refused in production).'),
]


def service_of(path: Path) -> str:
    rel = path.relative_to(ROOT).as_posix()
    if rel == 'places_usage.py':
        return 'admin, web'
    if rel == 'launch_controls.py':
        return 'admin, web + worker'
    if rel.startswith('admin_dashboard/'):
        return 'admin'
    if rel.startswith('tools/'):
        return 'tools (run by hand)'
    if rel in ('places_search.py', 'suggest_restaurants.py'):
        return 'web'
    if rel in ('bgv_worker.py', 'provider_jobs.py'):
        return 'worker'
    return 'web + worker'


def files():
    for path in sorted(ROOT.rglob('*.py')):
        if any(part in SKIP_PARTS for part in path.relative_to(ROOT).parts):
            continue
        if path.name.startswith('test_') or path.name in ('conftest.py', 'env_inventory.py'):
            continue
        yield path


def collect():
    found = {}
    for path in files():
        for m in READ.finditer(path.read_text(encoding='utf-8', errors='replace')):
            name = m.group('name')
            entry = found.setdefault(name, {'services': set(), 'required': False, 'where': set()})
            entry['services'].add(service_of(path))
            entry['where'].add(path.relative_to(ROOT).as_posix())
            if m.group('how').endswith('[') and m.group('rest') == ']':
                entry['required'] = True
    return found


def purpose(name):
    if name in PURPOSE:
        return PURPOSE[name]
    for prefix, text in GROUPS:
        if name.startswith(prefix):
            return text
    return 'Read by the code; see the file named.'


def fmt(name):
    if name == 'DHASHU_TEST_REPEAT':
        return 'true or false'
    if SECRET.search(name):
        return '(secret: set in Railway, never in files)'
    if name.endswith('_URL') or name.endswith('_ORIGIN'):
        return 'https://… (or postgresql://… for databases)'
    if re.search(r'(ENABLED|_ON|_OFF|BYPASS|^DEMO_MODE$|_TEST$|_HARNESS$|FIELD_ENCRYPTION|_GZIP|_POOL$)', name):
        return '0 or 1'
    if re.search(r'(SECONDS|_MAX|_MIN|TIMEOUT|_LIMIT|_DAYS|_HOURS|_MINUTES|CONCURRENCY|THREADS|PORT|_COUNT|_SIZE)$', name):
        return 'a whole number'
    if name.endswith('_ID') or name.endswith('_IDS'):
        return 'an identifier'
    if name.endswith('_MODE') or name.endswith('_ENV') or name.endswith('_ROLE') or name.endswith('_ENVIRONMENT'):
        return 'one of the documented words'
    return 'text'


def render():
    rows = collect()
    lines = ['# Environment variables', '',
             'Generated by `python tools/env_inventory.py` from the code; checked by `test_env_inventory.py`. '
             'Do not edit by hand. **No values are ever written here.**', '',
             '- **Service:** "web + worker" means the Dream-Sim web service and the bgv-worker '
             '(they run the same code base); "admin" is dhashu-admin.',
             '- **Needed:** "yes" means the code reads it with no fallback. Production refuses to start '
             'without the secure ones (SECRET_KEY, AUTH_PUBLIC_ORIGIN, and so on).',
             '- **What to set on Railway:** see docs/HANDOVER.md, "Settings per service".', '',
             f'{len(rows)} variables.', '',
             '| Name | Service | Needed | Purpose | Format | Read in |', '|---|---|---|---|---|---|']
    for name in sorted(rows):
        r = rows[name]
        where = sorted(r['where'])
        lines.append(f"| `{name}` | {', '.join(sorted(r['services']))} | {'yes' if r['required'] else 'optional'} | "
                     f"{purpose(name)} | {fmt(name)} | {', '.join(f'`{w}`' for w in where[:3])}{' …' if len(where) > 3 else ''} |")
    return '\n'.join(lines) + '\n'


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    text = render()
    if '--check' in argv:
        if not DOC.exists() or DOC.read_text(encoding='utf-8') != text:
            print('docs/ENVIRONMENT.md is out of date: run python tools/env_inventory.py')
            return 1
        print('Environment variable list is up to date.')
        return 0
    DOC.write_text(text, encoding='utf-8')
    print(f'Wrote {DOC.relative_to(ROOT)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
