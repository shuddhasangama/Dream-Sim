"""GL10022 sandbox requests and response parsing. Never persist data or decide identity here."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from .client import NoRedirect

ENDPOINT = 'https://api.gridlines.io/digilocker/init'
MOCK_ENDPOINT = 'https://stoplight.io/mocks/gridlines/gridlines-api-docs/162548323/digilocker/init'
AADHAAR_ENDPOINT = 'https://api.gridlines.io/digilocker/eaadhaar?json=true'


def https_url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or
            parsed.password or parsed.fragment or any(c.isspace() for c in value)):
        raise ValueError('Use an approved HTTPS URL without credentials, spaces or a fragment.')
    return value


def authorization_url(value):
    """Encode literal query spaces without rewriting existing OAuth escapes."""
    if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('Invalid authorization URL.')
    parsed = urllib.parse.urlsplit(value)
    # Only tolerate ASCII spaces inside the query. Host/path/userinfo checks remain strict.
    https_url(parsed._replace(query='').geturl())
    normalized = parsed._replace(query=parsed.query.replace(' ', '%20')).geturl()
    return https_url(normalized)


def payload(redirect_uri, mobile='', preference=None, service_name='', purpose=''):
    body = {'redirect_uri': https_url(redirect_uri), 'consent': 'Y'}
    if mobile:
        if not re.fullmatch(r'[6-9][0-9]{9}', mobile):
            raise ValueError('Use a 10-digit Indian mobile number without +91, or omit it.')
        body.update(mobile_number=mobile, check_account_linked='true')
    if preference:
        if preference not in ('PIN', 'PINLESS'):
            raise ValueError('Signup preference must be PIN or PINLESS.')
        body['sign_up_preference'] = preference
    # Omit these by default: OnGrid applies its account-level configured values.
    # Never copy the unrelated company name in the vendor sample.
    if service_name:
        body['service_name'] = service_name
    if purpose:
        body['purpose'] = purpose
    return body


def post_once(body, api_key, reference_id, pinless=False, environment='mock'):
    if environment not in ('mock', 'api'):
        raise ValueError('Unknown environment.')
    if environment == 'mock':
        if 'mobile_number' in body or 'aadhaar_number' in body:
            raise ValueError('Do not send personal identity data to the mock sandbox.')
        api_key = '123'  # Never forward a real credential to the documentation server.
    endpoint = MOCK_ENDPOINT if environment == 'mock' else ENDPOINT
    if not api_key or any(ord(c) < 33 or ord(c) > 126 for c in api_key):
        raise ValueError('The API key is empty or contains invalid characters.')
    request = urllib.request.Request(
        endpoint + ('?pinless=true' if pinless else ''),
        data=json.dumps(body).encode('utf-8'), method='POST',
        headers={'Accept': 'application/json', 'Content-Type': 'application/json',
                 'X-API-Key': api_key, 'X-Auth-Type': 'API-Key',
                 'X-Reference-ID': reference_id})
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=45) as response:
            status, raw = response.status, response.read(1_000_001)
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read(1_000_001)
    try:
        result = json.loads(raw) if len(raw) <= 1_000_000 else None
    except (ValueError, UnicodeError):
        result = None
    return status, result


def summarize(status, result, environment='api'):
    result = result if isinstance(result, dict) else {}
    data = result.get('data')
    data = data if isinstance(data, dict) else {}
    code = str(data.get('code', ''))
    summary = {'http_status': status,
               'provider_code': code if re.fullmatch(r'[A-Za-z0-9_-]{1,80}', code) else None,
               'outcome': 'not_confirmed', 'identity_verified': False}
    if environment == 'mock':
        summary['simulated'] = True
        summary['outcome'] = 'mock_response_received' if status == 200 and code else 'mock_request_failed'
        summary['authorization_url_is_placeholder'] = data.get('authorization_url') in ('XXXXXX', 'XXXXXXX')
        return summary
    # HTTP 200 can mean expired/denied/completed. Only 1000 creates a link.
    if status == 200 and code == '1000':
        link = data.get('authorization_url')
        # The response schema also documents transaction_id at the root level.
        nested_transaction, root_transaction = data.get('transaction_id'), result.get('transaction_id')
        transaction = nested_transaction or root_transaction
        diagnostics = []
        if nested_transaction and root_transaction and nested_transaction != root_transaction:
            diagnostics.append('conflicting_transaction_ids')
        if isinstance(transaction, str) and transaction:
            summary['transaction_id'] = transaction
            if re.fullmatch(r'[Xx]+', transaction):
                diagnostics.append('placeholder_transaction_id')
        else:
            diagnostics.append('missing_or_non_string_transaction_id')
        if result.get('request_id'):
            summary['request_id'] = result['request_id']
        try:
            if not isinstance(link, str) or not link:
                diagnostics.append('missing_or_non_string_authorization_url')
                raise ValueError()
            if re.fullmatch(r'[Xx]+', link):
                diagnostics.append('placeholder_authorization_url')
                raise ValueError()
            normalized_link = authorization_url(link)
        except ValueError:
            if not any('authorization_url' in reason for reason in diagnostics):
                diagnostics.append('authorization_url_is_not_valid_https')
        else:
            summary['authorization_url'] = normalized_link
            summary['authorization_url_query_spaces_encoded'] = normalized_link != link
        summary['diagnostics'] = diagnostics
        summary['outcome'] = 'unexpected_response' if diagnostics else 'authorization_link_created'
    elif code in ('1001', '1003', '1004'):
        summary['outcome'] = {'1001': 'session_expired', '1003': 'access_denied',
                              '1004': 'authorization_completed_not_identity_verified'}[code]
    return summary


def valid_transaction(value):
    if (not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{3,200}', value)
            or re.fullmatch(r'[Xx]+', value)):
        raise ValueError('A real transaction ID is required, not a mock placeholder.')
    return value


def get_aadhaar_once(key, transaction, reference):
    valid_transaction(transaction)
    request = urllib.request.Request(AADHAAR_ENDPOINT, method='GET', headers={
        'Accept': 'application/json', 'X-API-Key': key, 'X-Auth-Type': 'API-Key',
        'X-Transaction-ID': transaction, 'X-Reference-ID': reference})
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=45) as response:
            status, raw = response.status, response.read(10_000_001)
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read(10_000_001)
    if len(raw) > 10_000_000:
        return status, None
    try:
        return status, json.loads(raw)
    except (ValueError, UnicodeError):
        return status, None


def observed_aadhaar_structure(candidate):
    """Recognise the observed certificate envelope, not cryptographic validity."""
    if not isinstance(candidate, dict):
        return False
    certificate = candidate.get('CertificateData')
    if not isinstance(certificate, dict):
        return False
    kyc = certificate.get('KycRes')
    if not isinstance(kyc, dict) or str(kyc.get('ret', '')).lower() not in ('y', 'yes', 'true'):
        return False
    uid = kyc.get('UidData')
    if not isinstance(uid, dict):
        return False
    person = uid.get('Poi')
    return (isinstance(person, dict)
            and all(isinstance(person.get(field), str) and person[field].strip()
                    for field in ('name', 'dob'))
            and isinstance(uid.get('Poa'), dict) and bool(uid['Poa']))


def fetch_summary(status, result, transaction):
    result = result if isinstance(result, dict) else {}
    data = result.get('data') if isinstance(result.get('data'), dict) else {}
    error = result.get('error') if isinstance(result.get('error'), dict) else {}
    code = str(data.get('code') or error.get('code') or result.get('code') or '')
    safe_code = code if re.fullmatch(r'[A-Za-z0-9_-]{1,100}', code) else None
    summary = {'http_status': status, 'provider_code': safe_code,
               'outcome': 'not_confirmed', 'identity_verified': False}
    # Only documented structural field names/types; never personal values or
    # arbitrary object keys (which can themselves contain personal information).
    fields = ('code', 'message', 'transaction_id', 'eaadhaar', 'eaadhaar_link',
              'issued_file', 'issued_file_link', 'file', 'document')
    summary['response_shape'] = {name: type(data[name]).__name__ for name in fields if name in data}
    document = None
    returned_transactions = [value for value in (data.get('transaction_id'), result.get('transaction_id')) if value]
    if any(value != transaction for value in returned_transactions):
        summary['outcome'] = 'transaction_mismatch'
        return summary, None
    if status == 200 and code == '1011':
        candidate = data.get('eaadhaar')
        if isinstance(candidate, dict) and candidate:
            summary['outcome'] = 'aadhaar_json_received'
            document = candidate
        elif isinstance(data.get('eaadhaar_link'), str):
            try:
                https_url(data['eaadhaar_link'])
            except ValueError:
                summary['outcome'] = 'unexpected_response'
            else:
                summary['outcome'] = 'document_link_returned_not_downloaded'
        else:
            summary['outcome'] = 'unexpected_response'
    elif status == 200 and code == '1008':
        candidate = data.get('eaadhaar')
        if returned_transactions and observed_aadhaar_structure(candidate):
            summary['outcome'] = 'aadhaar_json_received'
            summary['diagnostics'] = ['observed_1008_with_aadhaar_payload_docs_list_1011']
            summary['document_signature_verified'] = False
            document = candidate
        else:
            summary['outcome'] = 'unexpected_eaadhaar_response_code'
            summary['diagnostics'] = ['1008_without_matching_transaction_and_recognised_aadhaar_payload']
    elif code in ('1001', '1009', '1010', '1018', 'DIGILOCKER_AUTHORIZATION_NOT_COMPLETED'):
        summary['outcome'] = {
            '1001': 'session_expired', '1009': 'aadhaar_not_linked',
            '1010': 'aadhaar_not_available', '1018': 'aadhaar_consent_missing',
            'DIGILOCKER_AUTHORIZATION_NOT_COMPLETED': 'authorization_not_completed'}[code]
    elif status in (401, 403):
        summary['outcome'] = 'authentication_or_access_denied'
    elif status == 429:
        summary['outcome'] = 'rate_limited'
    return summary, document
