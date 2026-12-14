"""Single-request Gridlines client. No UI, database, environment reads or retries."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import http.client
import json
import re
import urllib.error
import urllib.request
import uuid

from . import digital_footprint, name_match

BASE = 'https://api.gridlines.io'
OPERATIONS = {'digital_footprint': digital_footprint, 'name_match': name_match}
LIMIT = 2_000_000


@dataclass(frozen=True)
class Config:
    token: str = field(repr=False)

    def __post_init__(self):
        if not isinstance(self.token, str) or not re.fullmatch(r'[!-~]+', self.token):
            raise ValueError('Provide a valid Gridlines test key.')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def now():
    return datetime.now(timezone.utc).isoformat()


def summarize(operation, status, document):
    adapter = OPERATIONS[operation]
    if type(status) is not int or not 100 <= status <= 599:
        status = None
    summary = {'operation': operation, 'service_code': adapter.CODE, 'http_status': status,
               'automatic_verification': False, 'retry_automatically': False,
               'outcome': 'unexpected_response'}
    if status != 200:
        summary['outcome'] = {400: 'invalid_request', 401: 'authentication_failed',
                              403: 'access_denied', 429: 'rate_limited'}.get(status, 'http_error')
        if status in (400, 422) and isinstance(document, dict):
            # Report only known field names from validation errors, never messages or values.
            fields = ('phone', 'phone_number', 'mobile', 'mobile_number', 'email',
                      'name', 'string_1', 'string_2', 'consent', 'thresholds')
            error = str({k: document[k] for k in ('message', 'error', 'errors', 'detail')
                         if k in document})[:4096].lower()
            summary['fields_mentioned'] = [k for k in fields if re.search(r'\b' + k + r'\b', error)]
        return summary
    if not isinstance(document, dict) or not isinstance(document.get('data'), dict):
        return summary
    data = document['data']
    code = str(data.get('code', ''))
    if re.fullmatch('[0-9]{4}', code):
        summary['provider_code'] = code
    if (document.get('status') not in (200, '200') or document.get('path', adapter.PATH) != adapter.PATH
            or any(source.get(k) for source in (document, data) for k in ('error', 'errors', 'error_code'))):
        return summary
    try:
        summary.update(adapter.summarize(code, data))
    except (ValueError, OverflowError):
        summary['outcome'] = 'invalid_payload'
    return summary


class Client:
    def __init__(self, config, *, timeout=45):
        self.config = config
        self.timeout = timeout

    def execute(self, operation, values, *, consent_confirmed=False, evidence_sink=None):
        if consent_confirmed is not True:
            raise ValueError('Confirm informed consent for this particular check first.')
        if operation not in OPERATIONS:
            raise ValueError('Unknown Gridlines operation.')
        if evidence_sink is not None and not callable(evidence_sink):
            raise ValueError('Invalid evidence sink.')
        adapter = OPERATIONS[operation]
        body = {**adapter.payload(values), 'consent': 'Y'}
        reference = str(uuid.uuid4())
        endpoint = BASE + adapter.PATH
        req = urllib.request.Request(endpoint, method='POST', data=json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Accept': 'application/json',
                     'X-Auth-Type': 'API-Key', 'X-API-Key': self.config.token,
                     'X-Reference-ID': reference})
        started = now()
        status = document = None
        failure = None
        try:
            try:
                response = urllib.request.build_opener(NoRedirect()).open(req, timeout=self.timeout)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                status = response.code
                raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT:
                failure = 'oversized_response'
            else:
                document = json.loads(raw)
                if json.dumps(self.config.token)[1:-1] in json.dumps(document):
                    document = None
                    failure = 'unsafe_response'
        except (OSError, http.client.HTTPException):
            failure = 'transport_error_outcome_unknown'
        except (ValueError, RecursionError):
            document = None
            failure = 'invalid_response'
        receipt = summarize(operation, status, document)
        if failure and (status in (None, 200) or failure == 'transport_error_outcome_unknown'):
            receipt['outcome'] = failure
        receipt.update(receipt_id=reference, provider='gridlines', endpoint=endpoint)
        if evidence_sink is not None:
            evidence = {'schema_version': 1, 'receipt_id': reference, 'operation': operation,
                        'provider': 'gridlines', 'started_at_utc': started, 'finished_at_utc': now(),
                        'request': {'method': 'POST', 'endpoint': endpoint, 'fields': sorted(body)},
                        'provider_response': {'http_status': status, 'json': document},
                        'comparison': {'status': 'not_evaluated'}, 'consent_confirmed_by_operator': True,
                        'wrapper_summary': dict(receipt)}
            try:
                evidence_sink(evidence)
            except Exception:
                raise RuntimeError(f'Attempted {reference}. Evidence save failed. Check Gridlines before repeating.') from None
        return receipt
