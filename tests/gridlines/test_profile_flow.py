"""Entirely offline. No local production receipts or credentials are needed."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
import urllib.error
import urllib.request

from tools.gridlines import profile_flow
from gridlines import Config, Client, digital_footprint as footprint, name_match as names
from gridlines.client import NoRedirect, LIMIT, summarize

NAMES = {'string_1': 'Example First', 'string_2': 'Example Second'}
PHONE = {'mobile_number': '9000000000'}
TOKEN = 'offline-test-credential'


def sample(op='name_match', code=None):
    if op == 'name_match':
        data = {'code': code or '1034', 'string_compare_data': {'match_score_1': '93.33',
                'match_score_2': '33.33', 'match_score_3': 85.71, 'max_score': 93.33,
                'is_match': True, 'match_status': 'STRINGS MATCHED'}}
        path = names.PATH
    else:
        path = footprint.PATH
        data = {'code': code or '1030', 'digital_profile_data': [
            {'data_type': 'phone_data', 'primary_data': {'key': PHONE['mobile_number'],
             'account_details': [{'platform': 'example', 'user_exist': True}]}},
            {'data_type': 'intelligence_data', 'scores': [{'score_type': 'sample'}]}]}
    return {'status': 200, 'data': data, 'transaction_id': 'test-transaction',
            'request_id': 'test-request', 'path': path}


class Profiles(unittest.TestCase):
    def setUp(self):
        patcher = patch('gridlines.client.urllib.request.build_opener')
        self.open = patcher.start().return_value.open
        self.addCleanup(patcher.stop)
        self.client = Client(Config(TOKEN))
        self.reply(sample())

    def reply(self, obj, status=200):
        res = self.open.return_value
        res.code = status
        res.read.return_value = obj if isinstance(obj, bytes) else json.dumps(obj).encode()

    def execute(self, **kwargs):
        return self.client.execute('name_match', NAMES, consent_confirmed=True, **kwargs)

    def test_strict_consent_and_operation(self):
        for consent in (None, False, 1, 'Y'):
            with self.assertRaises(ValueError):
                self.client.execute('name_match', NAMES, consent_confirmed=consent)
        with self.assertRaises(ValueError):
            self.client.execute('unregistered', {}, consent_confirmed=True)
        self.open.assert_not_called()

    def test_invalid_key_and_headers(self):
        self.assertNotIn(TOKEN, repr(Config(TOKEN)))
        for key in ('', 'a b', 'bad\nheader', None):
            with self.assertRaises(ValueError):
                Config(key)

    def test_invalid_inputs_do_not_send(self):
        for bad in ({}, {'mobile_number': '123'}, dict(PHONE, consent='Y'),
                    dict(PHONE, email='bad'), dict(PHONE, name='a\nb')):
            with self.assertRaises(ValueError):
                self.client.execute('digital_footprint', bad, consent_confirmed=True)
        for bad in ({}, dict(NAMES, string_1=' '), dict(NAMES, string_2=123),
                    dict(NAMES, thresholds={'match': 10, 'partial_match': 40})):
            with self.assertRaises(ValueError):
                self.client.execute('name_match', bad, consent_confirmed=True)
        self.open.assert_not_called()

    def test_footprint_only_opted_in_fields(self):
        self.assertEqual(footprint.payload({'mobile_number': '+919000000000', 'email': ''}), {'phone': '9000000000'})
        fields = dict(PHONE, email='person@example.org', name='Example')
        self.assertEqual(footprint.payload(fields), {'phone': '9000000000', 'email': 'person@example.org', 'name': 'Example'})

    def test_default_and_custom_thresholds(self):
        self.assertEqual(names.payload(NAMES), NAMES)
        body = names.payload(dict(NAMES, thresholds={'match': 60, 'partial_match': 33}))
        self.assertEqual(body['thresholds'], {'match': '60', 'partial_match': '33'})

    def test_name_contract(self):
        private = []
        result = self.execute(evidence_sink=private.append)
        self.assertEqual(result['scores']['match_score_1'], 93.33)
        self.assertEqual(result['match_status'], 'matched')
        self.assertFalse(result['automatic_verification'])
        self.assertEqual(private[0]['provider_response']['json'], sample())
        self.assertNotIn(TOKEN, str(private))
        self.assertNotIn(NAMES['string_1'], str(private))
        self.open.assert_called_once()
        req = self.open.call_args.args[0]
        self.assertEqual(req.get_method(), 'POST')
        self.assertEqual(req.full_url, 'https://api.gridlines.io/profile-api/utility/string-compare')
        self.assertEqual(req.get_header('X-reference-id'), result['receipt_id'])
        self.assertEqual(req.get_header('X-auth-type'), 'API-Key')
        self.assertEqual(req.get_header('X-api-key'), TOKEN)
        self.assertEqual(json.loads(req.data), dict(NAMES, consent='Y'))

    def test_footprint_contract_and_summary(self):
        self.reply(sample('digital_footprint'))
        result = self.client.execute('digital_footprint', PHONE, consent_confirmed=True)
        self.assertEqual(result['section_count'], 2)
        self.assertEqual(result['outcome'], 'footprint_received')
        req = self.open.call_args.args[0]
        self.assertEqual(req.full_url, 'https://api.gridlines.io/profile-api/mobile/digital-footprint')
        self.assertEqual(json.loads(req.data), {'phone': '9000000000', 'consent': 'Y'})
        for value in ('account_details', PHONE['mobile_number'], TOKEN, 'test-transaction'):
            self.assertNotIn(value, str(result))

    def test_all_match_outcomes(self):
        for code, status in [('1034','matched'), ('1035','not_matched'),
                             ('1036','partial_match'), ('1037','scores_only')]:
            obj = sample(code=code)
            obj['data']['string_compare_data'] = {'max_score': 0}
            self.assertEqual(summarize('name_match', 200, obj)['match_status'], status)

    def test_1037_preserves_explicit_verdict_without_guessing_from_score(self):
        doc = sample(code='1037')
        doc['data']['string_compare_data'] = {'match_status': 'STRINGS NOT MATCHED',
            'max_score': 0, 'is_match': False, 'sanitized_string_1': 'private'}
        result = summarize('name_match', 200, doc)
        self.assertEqual(result['match_status'], 'not_matched')
        self.assertNotIn('private', str(result))
        doc['data']['string_compare_data']['is_match'] = True
        self.assertEqual(summarize('name_match', 200, doc)['outcome'], 'invalid_payload')

    def test_invalid_or_contradictory_response(self):
        for value in (True, 'NaN', 101, -2, None, [], 'Infinity'):
            obj = sample()
            obj['data']['string_compare_data']['match_score_1'] = value
            self.assertEqual(summarize('name_match', 200, obj)['outcome'], 'invalid_payload')
        for value in (sample(code='1035'), sample(code='1111'), sample('digital_footprint'),
                      dict(sample(), status=400), dict(sample(), error='sensitive'), {}, None):
            self.assertNotIn('scores', summarize('name_match', 200, value))

    def test_empty_and_unexpected_footprint(self):
        for value, expected in [([], 'empty_profile'), ({}, 'invalid_payload'),
                                ([{}], 'invalid_payload'), ([None], 'invalid_payload')]:
            obj = sample('digital_footprint')
            obj['data']['digital_profile_data'] = value
            self.assertEqual(summarize('digital_footprint', 200, obj)['outcome'], expected)

    def test_http_failure_even_with_success_body(self):
        for status, reason in [(400, 'invalid_request'), (401,'authentication_failed'),
                               (403,'access_denied'), (429,'rate_limited'), (500,'http_error')]:
            self.open.side_effect = urllib.error.HTTPError('https://api.gridlines.io',status,
                'test',{},io.BytesIO(json.dumps(sample()).encode()))
            result = self.execute()
            self.assertEqual(result['outcome'], reason)
            self.assertNotIn('scores', result)
        self.assertEqual(self.open.call_count, 5)

    def test_validation_output_never_echoes_phone_or_provider_text(self):
        result = summarize('digital_footprint', 400, {'message': 'phone_number invalid 9000000000'})
        self.assertEqual(result['fields_mentioned'], ['phone_number'])
        self.assertNotIn(PHONE['mobile_number'], str(result))
        self.assertNotIn(PHONE['mobile_number'], str(summarize('digital_footprint', PHONE['mobile_number'], {})))

    def test_no_redirect_or_retry(self):
        self.assertIsNone(NoRedirect().redirect_request(None,None,307,None,None,'https://example.org'))
        self.open.side_effect = TimeoutError(TOKEN)
        result = self.execute()
        self.assertEqual(result['outcome'], 'transport_error_outcome_unknown')
        self.assertNotIn(TOKEN, str(result))
        self.open.assert_called_once()

    def test_bad_body_or_reflected_token(self):
        for body in (b'not json', b'X' * (LIMIT+1), dict(sample(), leaked=TOKEN)):
            self.reply(body)
            private = []
            result = self.execute(evidence_sink=private.append)
            self.assertNotIn('scores', result)
            self.assertIsNone(private[0]['provider_response']['json'])

    def test_save_failure_does_not_repeat(self):
        with self.assertRaisesRegex(RuntimeError, 'Evidence save failed'):
            self.execute(evidence_sink=Mock(side_effect=OSError('unavailable')))
        self.open.assert_called_once()

    def test_offline_and_cancel(self):
        with contextlib.redirect_stdout(io.StringIO()), patch('tools.gridlines.profile_flow.hidden', return_value='Example'), \
                patch('builtins.input', return_value='no'):
            for cmd in ('footprint', 'name-match'):
                self.assertEqual(profile_flow.run([cmd]), 0)
            self.assertEqual(profile_flow.run(['name-match','--send']), 1)
        self.open.assert_not_called()

    def test_cli_private_receipt_and_inspect(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(profile_flow, 'RESULTS', Path(tmp)), \
                patch('tools.gridlines.profile_flow.hidden', side_effect=[*NAMES.values(), TOKEN]), \
                patch('builtins.input', return_value='GL10046'), contextlib.redirect_stdout(io.StringIO()) as log:
            self.assertEqual(profile_flow.run(['name-match','--send','--save-response']), 0)
            file, = Path(tmp).glob('profile-*.json')
            self.assertNotIn(TOKEN, file.read_text())
            self.assertEqual(profile_flow.run(['inspect',str(file)]), 0)
            self.open.assert_called_once()
            for value in (*NAMES.values(), TOKEN, 'test-request'):
                self.assertNotIn(value, log.getvalue())


    def test_footprint_status_markers_are_listed_but_not_counted_as_profiles(self):
        doc = sample('digital_footprint')
        doc['data']['digital_profile_data'].extend([{'data_type': 'status_code'}, {'data_type': 'status'}])
        result = summarize('digital_footprint', 200, doc)
        self.assertEqual(result['section_count'], 4)
        self.assertEqual(result['sections'], ['intelligence_data', 'phone_data', 'status', 'status_code'])
        self.assertEqual(result['phone_platform_checks']['found'], 1)

    def test_footprint_separates_errors_from_absences(self):
        doc = sample('digital_footprint')
        info = doc['data']['digital_profile_data'][0]['primary_data']
        info['social_profile_count'] = 11
        info['account_details'] = ([{'user_exist': True}] * 11 + [{'user_exist': False}] * 10
                                   + [{'error': True}] * 5 + [{'platform': 'unknown'}])
        result = summarize('digital_footprint', 200, doc)
        self.assertEqual(result['social_profile_count'], 11)
        self.assertEqual(result['phone_platform_checks'],
                         {'found': 11, 'not_found': 10, 'errors': 5, 'unknown': 1})
        self.assertNotIn('platform":', json.dumps(result))

    def run_pair(self, directory, first=None, confirm='BOTH', last_name='Example Second'):
        replies = []
        for op in ('digital_footprint', 'name_match'):
            reply = io.BytesIO(json.dumps(sample(op)).encode())
            reply.code = 200
            replies.append(reply)
        if first is not None:
            replies[0] = first
        self.open.side_effect = replies
        answers = [PHONE['mobile_number'], '', '', 'Example First', last_name, TOKEN]
        with patch.object(profile_flow, 'RESULTS', Path(directory)), \
                patch('tools.gridlines.profile_flow.hidden', side_effect=answers) as prompts, \
                patch('builtins.input', return_value=confirm) as consent, \
                contextlib.redirect_stdout(io.StringIO()) as log:
            status = profile_flow.run(['both', '--send', '--save-response'])
        consent.assert_called_once()
        self.assertEqual(prompts.call_count, 6 if confirm == 'BOTH' else 5)
        for secret in answers:
            if secret:
                self.assertNotIn(secret, log.getvalue())
        return status, log.getvalue()

    def test_both_sends_distinct_payloads_and_saves_separate_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, output = self.run_pair(tmp)
            self.assertEqual(status, 0)
            self.assertIn('footprint_received', output)
            self.assertIn('comparison_received', output)
            self.assertEqual(self.open.call_count, 2)
            a, b = [item.args[0] for item in self.open.call_args_list]
            self.assertNotEqual(a.get_header('X-reference-id'), b.get_header('X-reference-id'))
            self.assertEqual(json.loads(a.data), {'phone': '9000000000', 'consent': 'Y'})
            self.assertEqual(json.loads(b.data), dict(NAMES, consent='Y'))
            self.assertEqual([r.get_header('X-api-key') for r in (a,b)], [TOKEN, TOKEN])
            files = list(Path(tmp).glob('profile-*.json'))
            self.assertEqual(len(files), 2)
            self.assertEqual({profile_flow.inspect(f)['service_code'] for f in files},
                             {'GL10038', 'GL10046'})

    def test_first_request_timeout_still_runs_second_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, output = self.run_pair(tmp, first=TimeoutError())
            self.assertEqual(status, 2)
            self.assertIn('transport_error_outcome_unknown', output)
            self.assertIn('comparison_received', output)
            self.assertEqual(self.open.call_count, 2)

    def test_bad_mobile_field_still_runs_name_match(self):
        err = urllib.error.HTTPError('https://api.gridlines.io', 400, 'validation', {},
                                     io.BytesIO(b'{"error":{"details":[{"field":"phone","message":"Phone number is required"}]}}'))
        with tempfile.TemporaryDirectory() as tmp:
            status, output = self.run_pair(tmp, first=err)
            self.assertEqual(status, 2)
            self.assertIn('"phone"', output)
            self.assertIn('comparison_received', output)
            self.assertEqual(self.open.call_count, 2)

    def test_invalid_second_input_prevents_both_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                self.run_pair(tmp, last_name=' ')
            self.open.assert_not_called()
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_pair_needs_both_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, _ = self.run_pair(tmp, confirm='GL10038')
            self.assertEqual(status, 1)
            self.open.assert_not_called()
            self.assertFalse(list(Path(tmp).iterdir()))


if __name__ == '__main__':
    unittest.main()
