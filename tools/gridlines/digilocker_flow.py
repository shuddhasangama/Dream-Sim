"""Isolated DigiLocker Init -> browser consent -> GET E-Aadhaar.

Use start --send, then fetch --send. No app imports, callbacks, jobs or DB changes.
Without --send commands validate locally and make no network requests.
"""
import argparse
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import urllib.error
import uuid
import webbrowser

# Also support running the standalone script from inside tools/gridlines.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gridlines import digilocker as init
from gridlines.digilocker import AADHAAR_ENDPOINT, fetch_summary, get_aadhaar_once, valid_transaction
from tools.gridlines.local import RESULTS, local_path, redact_key, secret

LATEST = RESULTS / 'latest-session.json'


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    local_path(RESULTS, path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('x', encoding='utf-8') as output:
        json.dump(value, output, indent=2)
    temporary.replace(path)


def load_session(file=None):
    if file:
        path = Path(file).resolve()
    else:
        local_path(RESULTS, LATEST)
        if not LATEST.exists():
            raise ValueError('No saved session. Run start first, or use --session with an Init receipt.')
        name = json.loads(LATEST.read_text(encoding='utf-8'))['file']
        if Path(name).name != name:
            raise ValueError('Invalid latest-session pointer.')
        path = RESULTS / name
    local_path(RESULTS, path)
    if path.suffix != '.json':
        raise ValueError('Expected a JSON session.')
    record = json.loads(path.read_text(encoding='utf-8'))
    if record.get('environment') != 'api' or record.get('simulated'):
        raise ValueError('Only an API sandbox receipt can be used here.')
    valid_transaction(record.get('transaction_id'))
    return path, record


def start(args):
    if args.send and not args.redirect_uri:
        raise ValueError('Supply the approved sandbox HTTPS callback with --redirect-uri.')
    args.redirect_uri = args.redirect_uri or 'https://example.invalid/return'
    body = init.payload(args.redirect_uri)
    print('POST ' + init.ENDPOINT)
    print('Return page configured. Session links and response files are private.')
    if not args.send:
        print('DRY RUN: Init saves its transaction ID before browser sign-in. No request sent.')
        return 0
    local_path(RESULTS, LATEST)
    if LATEST.exists() and not args.new_session:
        raise ValueError('A session already exists. Use fetch/resume; use --new-session only for an intentional new Init.')
    print('Use your account TEST credential. The API host is labelled Production in docs.')
    print('This requests one session; usage/charges depend on your credential and account.')
    if input('Confirm informed consent and approved sandbox callback. Type START to create one session: ').strip() != 'START':
        print('Cancelled.')
        return 0
    key = secret()
    reference = str(uuid.uuid4())
    path = RESULTS / ('session-' + reference + '.json')
    record = {'created_at': now(), 'environment': 'api', 'endpoint': init.ENDPOINT,
              'redirect_uri': args.redirect_uri, 'reference_id': reference,
              'outcome': 'request_starting', 'identity_verified': False}
    write_json(path, record)
    write_json(LATEST, {'file': path.name})
    try:
        status, response = init.post_once(body, key, reference, environment='api')
        # Preserve the Init response privately before parsing it, so a parser fix
        # can recover the session without another provider request. Never save key.
        response_file = RESULTS / ('init-response-' + reference + '.json')
        response = redact_key(response, key)
        write_json(response_file, response)
        record['init_response_file'] = response_file.name
        record.update(init.summarize(status, response))
        if record['outcome'] == 'authorization_link_created':
            try:
                valid_transaction(record['transaction_id'])
            except ValueError:
                record['outcome'] = 'unexpected_response'
                record.setdefault('diagnostics', []).append('unsupported_transaction_id_format')
    except (urllib.error.URLError, TimeoutError, OSError):
        record['outcome'] = 'outcome_unknown'
    write_json(path, record)
    print('Outcome: ' + record['outcome'])
    print('HTTP status: ' + str(record.get('http_status', 'unknown')))
    print('Provider code: ' + str(record.get('provider_code') or 'not supplied'))
    for reason in record.get('diagnostics', []):
        print('Diagnostic: ' + reason)
    print('Private session saved: ' + str(path))
    if record['outcome'] != 'authorization_link_created':
        print('No automatic retry. Keep this receipt to investigate before creating another session.')
        return 1
    print('Transaction ID saved. Browser sign-in cannot erase this local session.')
    try:
        opened = webbrowser.open(record['authorization_url'], new=2)
    except webbrowser.Error:
        opened = False
    if not opened:
        print('Open authorization_url from the private session JSON in your browser.')
    print('Complete OTP and Aadhaar consent yourself. Then run: python -m tools.gridlines.digilocker_flow fetch --send')
    print('A website login page after consent does not itself mean that consent failed.')
    return 0


def fetch(args):
    if (args.save_document or args.save_response) and not args.send:
        raise ValueError('Saving a new response requires --send.')
    path, record = load_session(args.session)
    print('GET ' + AADHAAR_ENDPOINT)
    print('Using saved session: ' + str(path))
    if not args.send:
        print('DRY RUN: saved transaction validated; no request sent.')
        return 0
    print('Use the SAME TEST credential that created this session.')
    if input('After completing Aadhaar consent, type FETCH for one retrieval request: ').strip() != 'FETCH':
        print('Cancelled.')
        return 0
    key = secret()
    reference = str(uuid.uuid4())
    attempt = {'created_at': now(), 'reference_id': reference, 'outcome': 'request_starting',
               'endpoint': AADHAAR_ENDPOINT, 'method': 'GET',
               'identity_verified': False}
    record.setdefault('fetch_attempts', []).append(attempt)
    write_json(path, record)
    document = None
    try:
        status, response = get_aadhaar_once(key, record['transaction_id'], reference)
        response = redact_key(response, key)
        if args.save_response:
            response_file = path.parent / ('fetch-response-' + reference + '.json')
            write_json(response_file, response)
            attempt['response_file'] = response_file.name
        summary, document = fetch_summary(status, response, record['transaction_id'])
        attempt.update(summary)
    except (urllib.error.URLError, TimeoutError, OSError):
        attempt['outcome'] = 'outcome_unknown'
    write_json(path, record)
    if document is not None and args.save_document:
        output = path.parent / ('aadhaar-' + reference + '.json')
        write_json(output, document)
        attempt['document_file'] = output.name
        write_json(path, record)
        print('Sensitive document saved locally: ' + str(output))
    print('Outcome: ' + attempt['outcome'])
    print('HTTP status: ' + str(attempt.get('http_status', 'unknown')))
    print('Provider code: ' + str(attempt.get('provider_code') or 'not supplied'))
    for reason in attempt.get('diagnostics', []):
        print('Diagnostic: ' + reason)
    print('Response field types (no values): ' + json.dumps(attempt.get('response_shape', {})))
    if attempt.get('response_file'):
        print('Private response saved: ' + str(path.parent / attempt['response_file']))
    if document is not None:
        print('Aadhaar JSON received. Personal values are not printed.')
        if not args.save_document and not args.save_response:
            print('Document content was not saved; only the result receipt was retained.')
        print('This does not update or verify a DhaShu account.')
        return 0
    print('No automatic retry or new Init. Keep this session; check consent/error before retrying.')
    return 1


def resume(args):
    path, record = load_session(args.session)
    response_name = record.get('init_response_file')
    if response_name:
        if Path(response_name).name != response_name:
            raise ValueError('Invalid saved response filename.')
        response = json.loads(local_path(RESULTS, path.parent / response_name).read_text(encoding='utf-8'))
        summary = init.summarize(record.get('http_status'), response)
        if summary.get('transaction_id') != record['transaction_id']:
            raise ValueError('Saved response transaction differs from the saved session.')
        if summary['outcome'] != 'authorization_link_created':
            print('Saved response still cannot provide a usable authorization link.')
            for reason in summary.get('diagnostics', []):
                print('Diagnostic: ' + reason)
            return 1
        record.setdefault('initial_outcome', record.get('outcome'))
        record.update(summary)
    else:
        record['authorization_url'] = init.authorization_url(record.get('authorization_url'))
    record['resumed_at'] = now()
    write_json(path, record)
    print('Saved session recovered locally. No API request sent; transaction ID unchanged.')
    print('Private session: ' + str(path))
    if args.open:
        print('Opening the saved consent URL. Only complete consent if not already completed for this session.')
        try:
            opened = webbrowser.open(record['authorization_url'], new=2)
        except webbrowser.Error:
            opened = False
        if not opened:
            print('Open authorization_url from the private session file yourself.')
    else:
        print('To open consent: python -m tools.gridlines.digilocker_flow resume --open')
    return 0


def personal_details(document):
    certificate = document.get('CertificateData', {})
    kyc = certificate.get('KycRes', {}) if isinstance(certificate, dict) else {}
    uid = kyc.get('UidData', {}) if isinstance(kyc, dict) else {}
    if not isinstance(uid, dict):
        uid = {}
    person = uid.get('Poi', {})
    person = person if isinstance(person, dict) else {}
    address = uid.get('Poa', {})
    address = address if isinstance(address, dict) else {}
    labels = {'co': 'Care of', 'house': 'House', 'street': 'Street', 'lm': 'Landmark',
              'loc': 'Locality', 'vtc': 'Village / town / city', 'subdist': 'Subdistrict',
              'dist': 'District', 'state': 'State', 'pc': 'PIN code', 'po': 'Post office',
              'country': 'Country'}
    return {
        'Name': person.get('name', 'Not supplied'),
        'Date of birth': person.get('dob', 'Not supplied'),
        'Gender': person.get('gender', 'Not supplied'),
        'Aadhaar identifier (exactly as returned)': uid.get('uid', 'Not supplied'),
        'Address': {label: address[field] for field, label in labels.items() if address.get(field)},
        'Local-language details (as returned)': uid.get('LData', {}),
        'Photograph present': bool(uid.get('Pht')),
    }


def export_photo(document, session_path):
    try:
        value = document['CertificateData']['KycRes']['UidData']['Pht']
        if not isinstance(value, str) or len(value) > 15_000_000:
            raise ValueError()
        photo = base64.b64decode(value, validate=True)
    except (KeyError, TypeError, ValueError):
        raise ValueError('No supported base64 photograph found in the saved response.') from None
    if photo.startswith(b'\xff\xd8\xff'):
        extension = '.jpg'
    elif photo.startswith(b'\x89PNG\r\n\x1a\n'):
        extension = '.png'
    else:
        raise ValueError('Saved photograph is not a recognised JPEG or PNG.')
    output = session_path.with_name(session_path.stem + '-photo' + extension)
    local_path(RESULTS, output)
    with output.open('xb') as dest:
        dest.write(photo)
    return output


def inspect_saved(args):
    path, record = load_session(args.session)
    attempts = record.get('fetch_attempts', [])
    attempt = next((item for item in reversed(attempts) if item.get('response_file')), None)
    if attempt is None:
        raise ValueError('No saved fetch response is available for offline inspection.')
    name = attempt['response_file']
    if Path(name).name != name:
        raise ValueError('Invalid saved response filename.')
    response = json.loads(local_path(RESULTS, path.parent / name).read_text(encoding='utf-8'))
    summary, document = fetch_summary(attempt.get('http_status'), response, record['transaction_id'])
    # Preserve the original attempt's reported outcome; record corrected analysis separately.
    attempt['reanalysis'] = {'analysed_at': now(), **summary}
    write_json(path, record)
    print('OFFLINE inspection: no API request, key, OTP or document download.')
    print('Outcome: ' + summary['outcome'])
    print('HTTP status: ' + str(summary['http_status']))
    print('Provider code: ' + str(summary['provider_code']))
    for reason in summary.get('diagnostics', []):
        print('Diagnostic: ' + reason)
    if document is not None:
        if args.show_details:
            print('\nYour saved Aadhaar details (as returned by Gridlines):')
            print(json.dumps(personal_details(document), ensure_ascii=False, indent=2))
        else:
            print('Aadhaar JSON is present. Use inspect --show-details to display your personal values locally.')
        if args.export_photo:
            print('Photograph saved: ' + str(export_photo(document, path)))
        print('DhaShu production is unchanged. This does not mark an app user verified.')
        return 0
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    begin = commands.add_parser('start', help='Create and save a session, then open consent')
    begin.add_argument('--redirect-uri', help='Approved sandbox callback, required with --send')
    begin.add_argument('--send', action='store_true')
    begin.add_argument('--new-session', action='store_true')
    retrieve = commands.add_parser('fetch', help='Retrieve Aadhaar using the saved transaction')
    retrieve.add_argument('--session', help='Specific real Init/session receipt; default is latest saved session')
    retrieve.add_argument('--send', action='store_true')
    retrieve.add_argument('--save-document', action='store_true', help='Explicitly save sensitive Aadhaar JSON locally')
    retrieve.add_argument('--save-response', action='store_true', help='Save full sensitive fetch response locally for offline diagnosis')
    recover = commands.add_parser('resume', help='Recover/reopen saved Init response without a new API call')
    recover.add_argument('--session', help='Specific saved session; default is latest')
    recover.add_argument('--open', action='store_true', help='Open the saved authorization link in the browser')
    inspect = commands.add_parser('inspect', help='Reprocess the latest saved fetch response locally; no API call')
    inspect.add_argument('--session', help='Specific saved session; default is latest')
    inspect.add_argument('--show-details', action='store_true', help='Display personal details from the saved Aadhaar response locally')
    inspect.add_argument('--export-photo', action='store_true', help='Decode the saved photograph to a local JPEG/PNG file')
    args = parser.parse_args()
    return {'start': start, 'fetch': fetch, 'resume': resume, 'inspect': inspect_saved}[args.command](args)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, EOFError, KeyboardInterrupt) as error:
        if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError):
            print(str(error), file=sys.stderr)
        else:
            print('Stopped: input cancelled or local receipt unavailable/invalid. No automatic retry.', file=sys.stderr)
        sys.exit(2)
