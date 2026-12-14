"""Standalone Gridlines DigiLocker Init test. No production application imports.

Default is a dry run. --send makes exactly one POST, without automatic retries.
Default environment is OnGrid's Mock Server sandbox, using dummy credentials.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import urllib.error
import uuid

# Also support running the standalone script from inside tools/gridlines.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gridlines.digilocker import ENDPOINT, MOCK_ENDPOINT, payload, post_once, summarize
from tools.gridlines.local import RESULTS, hidden, local_path, redact_key, secret


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--redirect-uri', required=True, help='HTTPS test return URL')
    parser.add_argument('--environment', choices=('mock', 'api'), default='mock')
    parser.add_argument('--mobile', action='store_true', help='Privately prompt for optional mobile number')
    parser.add_argument('--signup-preference', choices=('PIN', 'PINLESS'))
    parser.add_argument('--pinless', action='store_true', help='Use documented ?pinless=true query')
    parser.add_argument('--service-name', default='', help='Only an OnGrid-configured value')
    parser.add_argument('--purpose', default='', help='Only an OnGrid-configured value')
    parser.add_argument('--send', action='store_true', help='Make one potentially chargeable Init request')
    args = parser.parse_args()
    if args.environment == 'mock' and args.mobile:
        raise ValueError('Mock sandbox uses synthetic inputs; omit --mobile.')
    endpoint = MOCK_ENDPOINT if args.environment == 'mock' else ENDPOINT
    mobile = hidden('Consenting tester mobile (10 digits): ') if args.mobile else ''
    body = payload(args.redirect_uri, mobile, args.signup_preference, args.service_name, args.purpose)
    print('Endpoint: ' + endpoint + ('?pinless=true' if args.pinless else ''))
    print('Request fields: ' + ', '.join(body))
    if not args.send:
        print('DRY RUN passed. No API key read, request sent or DigiLocker session created.')
        return 0
    if args.environment == 'mock':
        print('Mock sandbox: dummy key only. This does not verify a real identity or credential.')
        key = '123'
    else:
        print('Gridlines API endpoint (labelled Production in docs); credential permissions determine access.')
        print('Use your test credential for this test. Charges/usage depend on the account.')
        if input('Confirm informed consent and an approved sandbox callback. Type YES to send once: ').strip() != 'YES':
            print('Cancelled. No request sent.')
            return 0
        key = secret()
    reference = str(uuid.uuid4())
    file = local_path(RESULTS, RESULTS / ('init-' + reference + '.json'))
    RESULTS.mkdir(mode=0o700, exist_ok=True)
    record = {'created_at': datetime.now(timezone.utc).isoformat(), 'reference_id': reference,
              'endpoint': endpoint, 'environment': args.environment,
              'outcome': 'request_starting', 'identity_verified': False}
    # Write the reference before the call; a crash must not encourage blind reruns.
    file.write_text(json.dumps(record, indent=2), encoding='utf-8')
    try:
        status, response = post_once(body, key, reference, args.pinless, args.environment)
        if args.environment == 'api':
            response = redact_key(response, key)
        record.update(summarize(status, response, args.environment))
    except (urllib.error.URLError, TimeoutError, OSError):
        record['outcome'] = 'outcome_unknown'
    file.write_text(json.dumps(record, indent=2), encoding='utf-8')
    print('Outcome: ' + record['outcome'])
    print('HTTP status: ' + str(record.get('http_status', 'unknown')))
    print('Provider code: ' + str(record.get('provider_code') or 'not supplied'))
    print('Reference ID: ' + reference)
    print('Private receipt: ' + str(file))
    if args.environment == 'mock':
        print('Simulated response only. No real DigiLocker login or document retrieval confirmed.')
        if record.get('authorization_url_is_placeholder'):
            print('The returned authorization URL is a placeholder, not a link you can open.')
        return 0 if record['outcome'] == 'mock_response_received' else 1
    if record['outcome'] == 'authorization_link_created':
        print('Open the receipt locally and copy authorization_url into your browser once.')
        print('Check the requesting organisation and purpose before approving consent.')
        print('Complete any OTP/PIN only on the provider/DigiLocker page. Do not share the link.')
        print('After return, report only code=1004 (granted) or code=1003 (denied).')
        print('This script does not fetch documents or mark any app user verified.')
        return 0
    print('Do not retry automatically. Check the reference in OnGrid before another paid request.')
    return 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, EOFError, KeyboardInterrupt) as error:
        print(str(error) if isinstance(error, ValueError) else 'Stopped by operator.', file=sys.stderr)
        sys.exit(2)
