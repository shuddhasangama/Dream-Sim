"""Full-journey: the owner's Provider status page (admin). One SAFE live check per provider, run only
when the owner presses "Check now". Every check:
- never shows or logs a key (results carry plain words and which Railway setting to fix);
- never sends member data (the OpenAI greeting uses the OWNER's first name, the test push goes to
  the OWNER's own phone, the avatar test uses a built-in sample picture, never a member's photo);
- costs nothing except where the owner explicitly presses a "Test" button (OpenAI greeting / avatar).

Each check returns {provider, status: ok|waiting_client|restricted|problem|not_configured,
level, level_label, tone, summary, note, items: [{label, ok, detail, fix}], latency_ms}. `fix` names the
Railway setting (or account switch) to change.

provider-levels (owner, 2 Dec 12:16): four honest levels, always words + icon, never colour alone:
  ok              OK                    green  - nothing to do
  waiting_client  Waiting for client    blue   - the client must switch something on (e.g. Razorpay
                                                 Subscriptions); what works today keeps working
  restricted      Restricted, expected  amber  - the provider limits THIS check by design (MSG91 answers
                                                 only the main server's IP) while the real use works
  problem         Problem               red    - something we must fix (not_configured counts here)
LEVELS / level_of() / last_known() are shared with the Overview health strip and the Guru page.

The admin route adds the owner-only gate, the DHASHU_PROVIDER_CHECK_LIMIT checks / 10 min limit (default 20)
and the audit row.
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 15


LEVELS = {
    'ok': {'label': 'OK', 'tone': 'green', 'icon': 'success'},
    'waiting_client': {'label': 'Waiting for client', 'tone': 'blue', 'icon': 'clock'},
    'restricted': {'label': 'Restricted, expected', 'tone': 'amber', 'icon': 'warning'},
    'problem': {'label': 'Problem', 'tone': 'red', 'icon': 'no'},
}
NAMES = {'signzy': 'Signzy', 'razorpay': 'Razorpay', 'msg91': 'MSG91', 'openai_text': 'OpenAI · Guru (text)',
         'openai_images': 'OpenAI · Avatar (images)', 'firebase': 'Firebase (push)', 'sentry': 'Sentry'}


def level_of(status):
    """ok / waiting_client / restricted / problem for any check status (not_configured is a problem)."""
    return status if status in LEVELS else 'problem'


def with_level(result):
    level = level_of(result.get('status'))
    return {**result, 'level': level, 'level_label': LEVELS[level]['label'], 'tone': LEVELS[level]['tone'],
            'summary': result.get('summary') or '', 'note': result.get('note') or ''}


def _item(label, ok, detail='', fix='', kind=''):
    item = {'label': label, 'ok': bool(ok), 'detail': detail, 'fix': fix if not ok else ''}
    if kind and not ok:
        item['kind'] = kind
    return item


def _result(provider, items, started, configured=True, status=None, summary='', note=''):
    if status is None:
        status = 'not_configured' if not configured else ('ok' if all(i['ok'] for i in items) else 'problem')
    return with_level({'provider': provider, 'status': status, 'items': items, 'summary': summary, 'note': note,
                       'latency_ms': int((time.monotonic() - started) * 1000)})


def ist(epoch):
    """'2 Dec 2026, 11:35 am IST' (the admin's shared wording)."""
    from datetime import datetime, timedelta, timezone
    moment = datetime.fromtimestamp(int(epoch), timezone(timedelta(hours=5, minutes=30)))
    return f"{moment.day} {moment:%b %Y}, {moment.hour % 12 or 12}:{moment:%M} {'am' if moment.hour < 12 else 'pm'} IST"


def last_known(conn, now=None):
    """The last Check now result per provider, from the access audit (provider_check_<p>_<status>):
    no provider is called. {provider: {status, level, level_label, tone, checked_at}}."""
    out = {}
    try:
        rows = conn.execute('SELECT action, created_at FROM "AdminAudit" WHERE action LIKE ? ORDER BY created_at DESC LIMIT 500',
                            ('provider_check_%',)).fetchall()
    except Exception:   # noqa: BLE001
        return out
    for row in rows:
        action = row['action'] if hasattr(row, 'keys') else row[0]
        at = row['created_at'] if hasattr(row, 'keys') else row[1]
        rest = action[len('provider_check_'):]
        for provider in sorted(CHECKS, key=len, reverse=True):
            if rest.startswith(provider + '_') and provider not in out:
                status = rest[len(provider) + 1:]
                level = level_of(status)
                out[provider] = {'status': status, 'level': level, 'level_label': LEVELS[level]['label'],
                                 'tone': LEVELS[level]['tone'], 'checked_at': int(at)}
                break
    return out


def _http(method, url, headers=None, body=None, timeout=TIMEOUT):
    data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    request = urllib.request.Request(url, data=data, method=method, headers={'User-Agent': 'DhaShuProviderStatus/1.0', **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:      # nosec B310
            raw = response.read(512_000)
            try:
                return response.status, json.loads(raw or b'{}')
            except ValueError:
                return response.status, {'_text': raw[:2000].decode('utf-8', 'replace')}
    except urllib.error.HTTPError as error:
        raw = error.read(64_000) if hasattr(error, 'read') else b''
        try:
            return error.code, json.loads(raw or b'{}')
        except ValueError:
            return error.code, {}
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, {}


# ── Signzy ──────────────────────────────────────────────────────────────────
def signzy(conn):
    started = time.monotonic()
    from signzy.client import Config
    import signzy_guard
    try:
        cfg = Config.from_env()
    except ValueError:
        return _result('signzy', [_item('Environment', False, 'SIGNZY_ENV is not preproduction or production.', 'SIGNZY_ENV')], started)
    prefix = 'SIGNZY_TEST_' if cfg.environment == 'preproduction' else 'SIGNZY_PRODUCTION_'
    items = [_item('Environment', True, cfg.environment)]
    try:
        cfg.validate()
    except ValueError as error:
        items.append(_item('API key', False, str(error), prefix + 'API_KEY' + (' and SIGNZY_PRODUCTION_ENABLED=1' if cfg.environment == 'production' else '')))
        return _result('signzy', items, started, configured=False)
    probe = signzy_guard.PROBE(cfg)                 # one request that runs no check and uses no credit (empty body)
    if conn is not None:
        signzy_guard.count_call(conn, cfg, 'probe')   # dec3 (A2): every request that left for Signzy is counted
    items.append(_item('API key accepted', probe == 'ok', {'ok': 'Signzy accepted the key.', 'auth': 'Signzy refused the key (401).',
                                                          'unreachable': 'Signzy could not be reached.',
                                                          'credits': signzy_guard.CREDITS_LABEL + ': credits are used up (no check ran).'}.get(probe, 'Signzy could not be reached.'),
                       prefix + 'API_KEY' if probe == 'auth' else 'Ask Signzy to add credits' if probe == 'credits' else 'Check the server network, then try again'))
    # 4 Dec: a pause on ANY Signzy operation shows here (it used to look at DigiLocker's create-URL only, so a
    # face-match, court, FIR or employment pause left the card clear). Each one is named with its exact code.
    pauses = signzy_guard.active_pauses(conn, cfg) if conn is not None else []
    detail = 'No active pause.' if not pauses else 'Paused: ' + ', '.join(
        f"{'all checks' if p['operation'] == '*' else p['operation']} ({p['error_code']})" for p in pauses)
    if probe != 'credits' and any(signzy_guard.is_credits(p['error_code']) for p in pauses):
        detail = signzy_guard.CREDITS_LABEL + '. ' + detail          # said once: not again when the key line already says it
    items.append(_item('Pause', not pauses, detail, 'Resolve the cause, then resume on the Signzy pauses page'))
    return _result('signzy', items, started)


# ── Razorpay ────────────────────────────────────────────────────────────────
def razorpay():
    started = time.monotonic()
    import billing_catalog
    key, secret = os.getenv('RAZORPAY_KEY_ID', ''), os.getenv('RAZORPAY_KEY_SECRET', '')
    mode = billing_catalog.mode() if hasattr(billing_catalog, 'mode') else os.getenv('DHASHU_BILLING_MODE', 'disabled')
    if not key or not secret:
        return _result('razorpay', [_item('Keys', False, 'RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET are not set.', 'RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET')], started, configured=False)
    auth = {'Authorization': 'Basic ' + base64.b64encode(f'{key}:{secret}'.encode()).decode()}
    items = []
    prefix = billing_catalog.key_prefix() if hasattr(billing_catalog, 'key_prefix') else ('rzp_live_' if mode == 'live_pilot' else 'rzp_test_')
    items.append(_item('Mode matches the key', key.startswith(prefix), f'Billing mode {mode}; key is a {"test" if key.startswith("rzp_test_") else "live" if key.startswith("rzp_live_") else "unknown"} key.',
                       'Use an rzp_test_ key in test mode and an rzp_live_ key in live mode (RAZORPAY_KEY_ID)'))
    code, _ = _http('GET', 'https://api.razorpay.com/v1/orders?count=1', auth)
    items.append(_item('Keys valid', code == 200, 'Razorpay accepted the keys.' if code == 200 else f'Razorpay answered {code or "nothing"}.',
                       'RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET'))
    code, _ = _http('GET', 'https://api.razorpay.com/v1/plans?count=1', auth)
    subs = code == 200
    items.append(_item('Subscriptions enabled', subs, 'Subscriptions is on.' if subs else
                       ('Subscriptions is off in the Razorpay account (the plans API answered 401).' if code == 401 else f'The plans API answered {code or "nothing"}.'),
                       'Razorpay dashboard: ask Razorpay to enable Subscriptions on this account'))
    plan_id = os.getenv('RAZORPAY_GURU_PLAN_ID') or os.getenv('RAZORPAY_GURU_TEST_PLAN_ID', '')
    if not plan_id:
        items.append(_item('Guru plan', False, 'RAZORPAY_GURU_PLAN_ID is not set.', 'RAZORPAY_GURU_PLAN_ID'))
    elif subs:
        code, plan = _http('GET', 'https://api.razorpay.com/v1/plans/' + urllib.parse.quote(plan_id, safe='_'), auth)
        item = plan.get('item', {}) if isinstance(plan, dict) else {}
        right = code == 200 and plan.get('period') == 'monthly' and plan.get('interval') == 1 and item.get('amount') == billing_catalog.amount('guru') and item.get('currency') == 'INR'
        items.append(_item('Guru plan is ₹199 monthly INR', right,
                           'The plan matches.' if right else ('Plan not found.' if code == 404 else f"Plan is {plan.get('period')} / {item.get('amount')} {item.get('currency')}." if code == 200 else f'Razorpay answered {code or "nothing"}.'),
                           'Create a monthly ₹199 INR plan in Razorpay and put its id in RAZORPAY_GURU_PLAN_ID'))
    else:
        items.append(_item('Guru plan', False, 'Cannot be checked until Subscriptions is on.', 'Razorpay: enable Subscriptions first'))
    secret_ok = len(os.getenv('RAZORPAY_WEBHOOK_SECRET', '')) >= 16
    items.append(_item('Webhook secret set', secret_ok, 'Set (16+ characters).' if secret_ok else 'Missing or shorter than 16 characters.', 'RAZORPAY_WEBHOOK_SECRET'))
    # provider-levels: keys valid and only the client's Subscriptions switch / Guru plan missing ->
    # "Waiting for client": one-time payments work; Guru subscriptions wait. Anything else stays a Problem.
    failing = [i for i in items if not i['ok']]
    client_side = {'Subscriptions enabled', 'Guru plan'}
    if failing and all(i['label'] in client_side for i in failing):
        for i in failing:
            i['kind'] = 'client'
        summary = ("Razorpay Subscriptions is off on the client's account; one-time payments work; Guru subscriptions wait." if not subs
                   else 'The Guru plan is not set yet (RAZORPAY_GURU_PLAN_ID); one-time payments work; Guru subscriptions wait.')
        return _result('razorpay', items, started, status='waiting_client', summary=summary)
    return _result('razorpay', items, started)


# ── MSG91 (runs from the server, whose IP is whitelisted) ───────────────────
WHITELIST_WORDS = ('whitelist', 'white list', 'whitelisted', 'ip address', 'not allowed', 'ip not', 'unauthorized ip', 'authorised ip', 'authorized ip')
WHITELIST_ITEM = 'MSG91 only answers the main server (IP whitelist). This check from admin cannot read it.'


def _whitelist_text(data):
    text = json.dumps(data).lower() if isinstance(data, (dict, list)) else str(data or '').lower()
    return any(word in text for word in WHITELIST_WORDS)


def msg91(conn=None):
    started = time.monotonic()
    key, template = os.getenv('MSG91_AUTH_KEY', ''), os.getenv('MSG91_TEMPLATE_ID', '')
    if not key:
        return _result('msg91', [_item('Auth key', False, 'MSG91_AUTH_KEY is not set.', 'MSG91_AUTH_KEY')], started, configured=False)
    items = []
    for route, name in (('106', 'OTP route (106)'), ('4', 'Transactional route (4)')):
        code, data = _http('GET', 'https://control.msg91.com/api/balance.php?' + urllib.parse.urlencode({'authkey': key, 'type': route}))
        if code == 418:
            items.append(_item(name, False, 'MSG91 refused this server: IP not whitelisted (error 418).', 'MSG91 dashboard › API security: whitelist the Railway outbound IP', 'whitelist'))
            continue
        text = str(data.get('_text', data.get('balance', ''))).strip() if isinstance(data, dict) else ''
        try:
            credits = float(text)
        except ValueError:
            # 200 with an error body naming the IP is the whitelist answer; an unreadable 200 is a
            # possible one (decided below together with the template answer).
            kind = 'whitelist' if _whitelist_text(data) else 'whitelist_maybe' if code == 200 else ''
            items.append(_item(name, False, f'Balance unavailable (MSG91 answered {code or "nothing"}).', 'MSG91_AUTH_KEY', kind))
            continue
        items.append(_item(name, credits >= 500, f'{credits:g} credits' + ('' if credits >= 500 else ' (below 500: top up soon)'), 'MSG91 dashboard: top up credits'))
    if not template:
        items.append(_item('OTP template', False, 'MSG91_TEMPLATE_ID is not set.', 'MSG91_TEMPLATE_ID'))
    else:
        code, data = _http('POST', 'https://control.msg91.com/api/v5/sms/getTemplateVersions', {'authkey': key, 'Content-Type': 'application/json', 'accept': 'application/json'},
                           {'template_id': template})
        if code == 418:
            items.append(_item('OTP template', False, 'MSG91 refused this server: IP not whitelisted (error 418).', 'MSG91 dashboard › API security: whitelist the Railway outbound IP', 'whitelist'))
        elif code == 401:
            items.append(_item('OTP template', False, 'Template not readable (MSG91 answered 401).', 'MSG91_TEMPLATE_ID', 'whitelist'))
        else:
            versions = data.get('data') if isinstance(data, dict) else None
            version = versions[0] if isinstance(versions, list) and versions else (versions if isinstance(versions, dict) else {})
            text = version.get('template_data') or version.get('template') or version.get('text') or ''
            sender = version.get('sender_id') or version.get('sender') or ''
            dlt = version.get('DLT_TE_ID') or version.get('dlt_template_id') or version.get('dlt_te_id') or ''
            ok = code == 200 and bool(text)
            items.append(_item('OTP template', ok, (f'Text: "{str(text)[:200]}" · Sender ID: {sender or "—"} · DLT template ID: {dlt or "—"}') if ok
                               else f'Template not readable (MSG91 answered {code or "nothing"}).', 'MSG91_TEMPLATE_ID'))
    items.append(_item('No SMS sent', True, 'This check never sends an SMS.'))
    return _msg91_level(conn, items, started)


def _msg91_level(conn, items, started):
    """provider-levels: the whitelist pattern (418 anywhere, 401 on the template, or a 200 whose body
    names the IP) is "Restricted, expected" ONLY when the web service's own OTP sends work. Sends failing
    after the last success -> Problem. No success in 24 h -> still amber, with that note."""
    import delivery_signal
    signal = delivery_signal.last(conn, 'msg91') if conn is not None else {'last_success': None, 'last_failure': None, 'failing': False, 'recent_success': False}
    seen = 'Last OTP SMS sent successfully: ' + ist(signal['last_success']) if signal['last_success'] else 'No successful OTP SMS recorded yet.'
    failing = [i for i in items if not i['ok']]
    strong = any(i.get('kind') == 'whitelist' for i in failing)
    pattern = failing and strong and all(i.get('kind') in ('whitelist', 'whitelist_maybe') for i in failing)
    if signal['failing']:
        items.append(_item('Sending from the app', False, 'OTP SMS sends are failing: last failure ' + ist(signal['last_failure']) + '.', 'Check MSG91 credits, the template and the Dream-Sim logs'))
        return _result('msg91', items, started, status='problem', summary='OTP SMS sends from the app are failing.', note=seen)
    if pattern:
        for i in failing:
            i['kind'] = 'whitelist'
            i['detail'] = WHITELIST_ITEM + ' (' + i['detail'] + ')'
            i['fix'] = ''
        items.append(_item('Sending from the app', True, seen if signal['recent_success'] else seen + ' None in the last 24 h.'))
        summary = 'MSG91 only answers the main server (IP whitelist). SMS sending works from the app; this check from admin cannot read the balance.'
        if not signal['recent_success']:
            summary = 'MSG91 only answers the main server (IP whitelist). No OTP SMS was sent successfully in the last 24 h, so sending cannot be confirmed.'
        return _result('msg91', items, started, status='restricted', summary=summary, note=seen)
    return _result('msg91', items, started, note=seen if signal['last_success'] else '')


# ── OpenAI: Guru (text) and Avatar (images); the only two uses ──────────────
def openai_text(owner_first_name: str = '') -> dict:
    started = time.monotonic()
    import guru_provider
    enabled = os.environ.get('DHASHU_GURU_AI_ENABLED', '0').lower() in ('1', 'true')
    key, model = os.environ.get('OPENAI_API_KEY', ''), os.environ.get('DHASHU_GURU_MODEL', '')
    missing = [n for n, v in (('DHASHU_GURU_AI_ENABLED', enabled), ('OPENAI_API_KEY', key), ('DHASHU_GURU_MODEL', model)) if not v]
    if missing:
        return _result('openai_text', [_item('Guru settings', False, 'Missing: ' + ', '.join(missing), ', '.join(missing))], started, configured=False)
    name = (owner_first_name or 'there').strip().split()[0][:30]
    payload = {'model': model, 'store': False, 'max_output_tokens': 300, 'reasoning': {'effort': 'low'},
               'input': f'Write one warm sentence welcoming {name} to DhaShu. Reply with that sentence only.'}
    code, data = _http('POST', 'https://api.openai.com/v1/responses', {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}, payload, timeout=20)
    answer = guru_provider._text(data) if code == 200 and isinstance(data, dict) else ''
    detail = {401: 'The key is invalid (401).', 404: f'Model "{model}" not found (404).', 429: 'No quota or rate-limited (429).', 0: 'Timed out or unreachable.'}.get(code)
    fix = {401: 'OPENAI_API_KEY', 404: 'DHASHU_GURU_MODEL', 429: 'OpenAI billing: add credit or raise limits'}.get(code, 'Try again; if it persists check OPENAI_API_KEY')
    ok = code == 200 and bool(answer)
    items = [_item('Greeting', ok, answer[:300] if ok else (detail or (f'Empty answer (status {data.get("status")}).' if code == 200 else f'OpenAI answered {code}.')), fix),
             _item('Model', True, f'{model} · reasoning effort low (Guru uses {guru_provider.effort()})')]
    return _result('openai_text', items, started)


def openai_images() -> dict:
    """Reachability only: the image model setting is present and the key can reach the images API
    (a free model lookup). Nothing is generated here."""
    started = time.monotonic()
    import avatar_service
    key, model = os.environ.get('OPENAI_API_KEY', ''), avatar_service.model()
    enabled = os.getenv('DHASHU_AVATAR_ENABLED') == '1'
    items = [_item('Avatar enabled', enabled, 'DHASHU_AVATAR_ENABLED=1' if enabled else 'Avatar generation is off.', 'DHASHU_AVATAR_ENABLED=1'),
             _item('Image model setting', bool(model), model or 'not set', 'DHASHU_AVATAR_MODEL')]
    if not key:
        items.append(_item('Key', False, 'OPENAI_API_KEY is not set.', 'OPENAI_API_KEY'))
        return _result('openai_images', items, started, configured=False)
    code, _ = _http('GET', 'https://api.openai.com/v1/models/' + urllib.parse.quote(model, safe='-._'), {'Authorization': 'Bearer ' + key})
    items.append(_item('Images API reachable with this key', code == 200,
                       f'{model} is available to this key.' if code == 200 else {401: 'The key is invalid (401).', 404: f'Model "{model}" not available to this key (404).'}.get(code, f'OpenAI answered {code or "nothing"}.'),
                       {401: 'OPENAI_API_KEY', 404: 'DHASHU_AVATAR_MODEL (or the OpenAI organisation verification for image models)'}.get(code, 'Try again')))
    return _result('openai_images', items, started)


# ── Firebase ────────────────────────────────────────────────────────────────
def firebase() -> dict:
    started = time.monotonic()
    import push_service
    state = push_service.status()
    if state['reason'] in ('not_configured', 'invalid_settings'):
        return _result('firebase', [_item('Service account', False, state['message'], 'FIREBASE_SERVICE_ACCOUNT_JSON')], started, configured=False)
    items = [_item('Service account', True, f"Project {state.get('project') or push_service.service_account()['project_id']}"),
             _item('Token encryption key', state['reason'] != 'no_encryption_key', 'Set.' if state['reason'] != 'no_encryption_key' else state['message'], 'DHASHU_DATA_ENCRYPTION_KEY')]
    try:
        push_service.access_token(force=True)          # an OAuth token only; nothing is sent
        items.append(_item('Google accepted the service account', True, 'An access token was issued.'))
    except Exception as error:
        items.append(_item('Google accepted the service account', False, f'Token refused ({error}).', 'FIREBASE_SERVICE_ACCOUNT_JSON (download a fresh key in Firebase › Service accounts)'))
    return _result('firebase', items, started)


# ── Sentry ──────────────────────────────────────────────────────────────────
def sentry() -> dict:
    started = time.monotonic()
    dsn = bool(os.environ.get('SENTRY_DSN', '').strip())
    items = [_item('DSN set on this service (admin)', dsn, 'Set.' if dsn else 'Not set.', 'SENTRY_DSN on dhashu-admin'),
             _item('Web and worker', True, 'Set SENTRY_DSN on Dream-Sim and bgv-worker too; each service reports its own startup and errors.')]
    return _result('sentry', items, started, configured=dsn)


CHECKS = {'signzy': signzy, 'razorpay': razorpay, 'msg91': msg91, 'openai_text': openai_text, 'openai_images': openai_images, 'firebase': firebase, 'sentry': sentry}
NEEDS_CONN = {'signzy', 'msg91'}


def run(provider: str, conn=None, owner_first_name: str = '') -> dict:
    if provider not in CHECKS:
        raise KeyError(provider)
    try:
        if provider in NEEDS_CONN:
            return CHECKS[provider](conn)
        if provider == 'openai_text':
            return openai_text(owner_first_name)
        return CHECKS[provider]()
    except Exception as error:                      # a check never breaks the page; the code only
        return with_level({'provider': provider, 'status': 'problem', 'latency_ms': 0,
                           'items': [_item('Check', False, f'The check could not run ({type(error).__name__}).', 'Try again')]})


def sentry_test() -> dict:
    """A harmless test error tagged sentry_test, with no personal data; returns the event id."""
    import observability
    if not observability.init_sentry():
        return {'sent': False, 'detail': 'SENTRY_DSN is not set on this service.', 'fix': 'SENTRY_DSN'}
    import sentry_sdk
    with sentry_sdk.new_scope() if hasattr(sentry_sdk, 'new_scope') else sentry_sdk.push_scope() as scope:
        scope.set_tag('sentry_test', 'true')
        try:
            raise RuntimeError('DhaShu Sentry test (harmless, no personal data)')
        except RuntimeError as error:
            event_id = sentry_sdk.capture_exception(error)
    sentry_sdk.flush(5)
    return {'sent': bool(event_id), 'event_id': event_id, 'detail': 'Look for the sentry_test tag in Sentry.'}


def sample_picture() -> bytes:
    """A built-in 256 px sample picture (brand colours, no person), never a member's photo."""
    import struct, zlib
    size = 256
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            d = ((x - 128) ** 2 + (y - 110) ** 2) ** 0.5
            row += bytes((237, 118, 88) if d < 70 else (251, 248, 245) if y < 190 else (235, 211, 198))
        rows.append(bytes(row))
    raw = zlib.compress(b''.join(rows), 9)
    chunk = lambda kind, data: struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 2, 0, 0, 0)) + chunk(b'IDAT', raw) + chunk(b'IEND', b'')


def avatar_test() -> dict:
    """Owner presses "Test avatar": ONE low-quality image from the built-in sample picture through the
    same images/edits endpoint the member avatar uses. Costs a little; never a member's photo."""
    started = time.monotonic()
    import avatar_service
    key = os.environ.get('OPENAI_API_KEY', '')
    if not key:
        return {'result': 'not_configured', 'detail': 'OPENAI_API_KEY is not set.', 'fix': 'OPENAI_API_KEY'}
    picture = 'data:image/png;base64,' + base64.b64encode(sample_picture()).decode()
    payload = {'model': avatar_service.model(), 'images': [{'image_url': picture}], 'n': 1, 'size': '1024x1024', 'quality': 'low', 'output_format': 'png',
               'prompt': 'A friendly flat illustrated avatar of a warm coral sun on a cream background. No text.'}
    code, data = _http('POST', 'https://api.openai.com/v1/images/edits', {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}, payload, timeout=180)
    images = data.get('data') if isinstance(data, dict) else None
    ok = code == 200 and isinstance(images, list) and images and images[0].get('b64_json')
    out = {'result': 'ok' if ok else 'failed', 'latency_ms': int((time.monotonic() - started) * 1000), 'model': avatar_service.model()}
    if ok:
        out.update(detail='One sample avatar was generated.', image='data:image/png;base64,' + images[0]['b64_json'])
    else:
        out.update(detail={401: 'The key is invalid (401).', 403: 'This organisation is not allowed to use the image model (403): verify the organisation in OpenAI.',
                           404: 'Image model not found (404).', 429: 'No quota (429).', 0: 'Timed out.'}.get(code, f'OpenAI answered {code}.'),
                   fix={401: 'OPENAI_API_KEY', 404: 'DHASHU_AVATAR_MODEL'}.get(code, ''))
    return out
