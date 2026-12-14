import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import urllib.error
import copy
import base64

from tools.gridlines import digilocker_flow as flow


class FlowTests(unittest.TestCase):
    def synthetic_aadhaar(self):
        return {'CertificateData': {'KycRes': {'ret': 'Y', 'UidData': {
            'Poi': {'name': 'Synthetic Test', 'dob': '01-01-1990'},
            'Poa': {'state': 'Synthetic State'}, 'Pht': 'synthetic-not-real-photo'}}}}

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name, value in [('RESULTS', self.root), ('LATEST', self.root / 'latest-session.json')]:
            p = patch.object(flow, name, value)
            p.start()
            self.addCleanup(p.stop)

    def run_cli(self, *args):
        with patch('sys.argv', ['flow', *args]), patch('sys.stdout', new_callable=io.StringIO):
            return flow.main()

    def saved_session(self):
        path = self.root / 'session-test.json'
        flow.write_json(path, {'environment': 'api', 'transaction_id': 'real-transaction-123'})
        flow.write_json(flow.LATEST, {'file': path.name})
        return path

    def test_start_saves_transaction_before_browser_opens_and_prevents_duplicate(self):
        response = {'data': {'code': '1000', 'transaction_id': 'real-transaction-123',
                            'authorization_url': 'https://example.invalid/consent'}}
        def open_browser(*args, **kwargs):
            _, receipt = flow.load_session()
            self.assertEqual(receipt['transaction_id'], 'real-transaction-123')
            return True
        with patch('builtins.input', return_value='START'), patch.object(flow, 'secret', return_value='secret-only'), \
                patch.object(flow.init, 'post_once', return_value=(200, response)) as post, \
                patch.object(flow.webbrowser, 'open', side_effect=open_browser):
            self.assertEqual(self.run_cli('start', '--send', '--redirect-uri', 'https://example.invalid/test'), 0)
            with self.assertRaises(ValueError):
                self.run_cli('start', '--send', '--redirect-uri', 'https://example.invalid/test')
            post.assert_called_once()
        self.assertNotIn('secret-only', ''.join(f.read_text() for f in self.root.glob('*.json')))

    def test_init_network_uncertainty_retains_reference_and_does_not_retry(self):
        with patch('builtins.input', return_value='START'), patch.object(flow, 'secret', return_value='key'), \
                patch.object(flow.init, 'post_once', side_effect=urllib.error.URLError('private detail')) as post:
            self.assertEqual(self.run_cli('start', '--send', '--redirect-uri', 'https://example.invalid/test'), 1)
            post.assert_called_once()
        receipt_path = self.root / json.loads(flow.LATEST.read_text())['file']
        receipt = json.loads(receipt_path.read_text())
        self.assertEqual(receipt['outcome'], 'outcome_unknown')
        self.assertTrue(receipt['reference_id'])
        self.assertNotIn('private detail', receipt_path.read_text())

    def test_resume_recovers_old_response_without_network_or_key(self):
        path = self.saved_session()
        record = json.loads(path.read_text())
        record.update(http_status=200, outcome='unexpected_response', init_response_file='response.json')
        flow.write_json(path, record)
        flow.write_json(self.root / 'response.json', {'data': {'code': '1000',
            'transaction_id': record['transaction_id'],
            'authorization_url': 'https://example.invalid/authorize?purpose=Know Your Customer'}})
        with patch.object(flow, 'secret') as key, patch.object(flow.init, 'post_once') as post, \
                patch.object(flow, 'get_aadhaar_once') as get, patch.object(flow.webbrowser, 'open') as browser:
            self.assertEqual(self.run_cli('resume'), 0)
            key.assert_not_called()
            post.assert_not_called()
            get.assert_not_called()
            browser.assert_not_called()
        recovered = json.loads(path.read_text())
        self.assertEqual(recovered['transaction_id'], record['transaction_id'])
        self.assertEqual(recovered['initial_outcome'], 'unexpected_response')
        self.assertEqual(recovered['outcome'], 'authorization_link_created')
        self.assertIn('Know%20Your%20Customer', recovered['authorization_url'])

    def test_unexpected_init_response_is_saved_with_key_redacted(self):
        response = {'data': {'code': '1000', 'transaction_id': 'real-123',
                            'authorization_url': 'XXXXXX'}, 'debug': 'secret-only'}
        with patch('builtins.input', return_value='START'), patch.object(flow, 'secret', return_value='secret-only'), \
                patch.object(flow.init, 'post_once', return_value=(200, response)), \
                patch.object(flow.webbrowser, 'open') as browser:
            self.assertEqual(self.run_cli('start', '--send', '--redirect-uri', 'https://example.invalid/test'), 1)
            browser.assert_not_called()
        _, record = flow.load_session()
        response_file = self.root / record['init_response_file']
        self.assertNotIn('secret-only', response_file.read_text())
        self.assertEqual(json.loads(response_file.read_text())['data']['transaction_id'], 'real-123')

    def test_mock_receipts_and_placeholder_ids_cannot_fetch(self):
        path = self.root / 'mock.json'
        for record in ({'environment': 'mock', 'transaction_id': 'real-123'},
                       {'environment': 'api', 'transaction_id': 'XXXXXXX'}):
            flow.write_json(path, record)
            with self.assertRaises(ValueError):
                flow.load_session(path)

    def test_fetch_uses_saved_transaction_and_does_not_create_session(self):
        path = self.saved_session()
        response = {'data': {'code': '1011', 'transaction_id': 'real-transaction-123',
                             'eaadhaar': {'name': 'synthetic-private-person'}}}
        with patch('builtins.input', return_value='FETCH'), patch.object(flow, 'secret', return_value='key'), \
                patch.object(flow, 'get_aadhaar_once', return_value=(200, response)) as get, \
                patch.object(flow.init, 'post_once') as post:
            self.assertEqual(self.run_cli('fetch', '--send'), 0)
            self.assertEqual(get.call_args.args[1], 'real-transaction-123')
            post.assert_not_called()
        record = json.loads(path.read_text())
        self.assertEqual(record['fetch_attempts'][0]['outcome'], 'aadhaar_json_received')
        self.assertNotIn('synthetic-private-person', path.read_text())
        self.assertEqual(len(list(self.root.glob('aadhaar-*.json'))), 0)

    def test_explicit_save_document(self):
        self.saved_session()
        response = {'data': {'code': '1011', 'eaadhaar': {'name': 'synthetic'}}}
        with patch('builtins.input', return_value='FETCH'), patch.object(flow, 'secret', return_value='key'), \
                patch.object(flow, 'get_aadhaar_once', return_value=(200, response)):
            self.assertEqual(self.run_cli('fetch', '--send', '--save-document'), 0)
        files = list(self.root.glob('aadhaar-*.json'))
        self.assertEqual(len(files), 1)
        self.assertEqual(json.loads(files[0].read_text()), {'name': 'synthetic'})

    def test_1008_not_treated_as_aadhaar_success_and_private_response_saved(self):
        path = self.saved_session()
        response = {'data': {'code': '1008', 'transaction_id': 'real-transaction-123',
                             'issued_file_link': 'https://example.invalid/private-link',
                             'message': 'synthetic-sensitive-message'}, 'debug': 'secret-only'}
        with patch('builtins.input', return_value='FETCH'), patch.object(flow, 'secret', return_value='secret-only'), \
                patch.object(flow, 'get_aadhaar_once', return_value=(200, response)) as get, \
                patch.object(flow.init, 'post_once') as post:
            with patch('sys.argv', ['flow', 'fetch', '--send', '--save-response']), \
                    patch('sys.stdout', new_callable=io.StringIO) as output:
                self.assertEqual(flow.main(), 1)
            self.assertNotIn('private-link', output.getvalue())
            self.assertNotIn('synthetic-sensitive-message', output.getvalue())
            self.assertNotIn('secret-only', output.getvalue())
            get.assert_called_once()
            post.assert_not_called()
        attempt = json.loads(path.read_text())['fetch_attempts'][0]
        self.assertEqual(attempt['outcome'], 'unexpected_eaadhaar_response_code')
        self.assertEqual(attempt['response_shape']['issued_file_link'], 'str')
        raw = (self.root / attempt['response_file']).read_text()
        self.assertIn('synthetic-sensitive-message', raw)
        self.assertNotIn('secret-only', raw)

    def test_1008_cannot_hide_conflicting_transaction(self):
        summary, document = flow.fetch_summary(200, {'transaction_id': 'wrong-root',
            'data': {'code': '1008', 'transaction_id': 'right-id'}}, 'right-id')
        self.assertEqual(summary['outcome'], 'transaction_mismatch')
        self.assertIsNone(document)

    def test_observed_1008_aadhaar_structure_is_received_not_identity_verified(self):
        response = {'data': {'code': '1008', 'transaction_id': 'real-transaction-123',
                             'eaadhaar': self.synthetic_aadhaar()}}
        summary, document = flow.fetch_summary(200, response, 'real-transaction-123')
        self.assertEqual(summary['outcome'], 'aadhaar_json_received')
        self.assertEqual(document, response['data']['eaadhaar'])
        self.assertFalse(summary['identity_verified'])
        self.assertFalse(summary['document_signature_verified'])
        self.assertIn('docs_list_1011', summary['diagnostics'][0])

    def test_1008_rejects_incomplete_negative_or_unbound_payload(self):
        base = {'data': {'code': '1008', 'transaction_id': 'real-transaction-123',
                         'eaadhaar': self.synthetic_aadhaar()}}
        for change in ('negative_kyc', 'no_dob', 'no_transaction', 'wrong_transaction', 'generic_object'):
            response = copy.deepcopy(base)
            data = response['data']
            if change == 'negative_kyc': data['eaadhaar']['CertificateData']['KycRes']['ret'] = 'N'
            if change == 'no_dob': del data['eaadhaar']['CertificateData']['KycRes']['UidData']['Poi']['dob']
            if change == 'no_transaction': del data['transaction_id']
            if change == 'wrong_transaction': data['transaction_id'] = 'wrong-id'
            if change == 'generic_object': data['eaadhaar'] = {'name': 'Test'}
            summary, document = flow.fetch_summary(200, response, 'real-transaction-123')
            self.assertNotEqual(summary['outcome'], 'aadhaar_json_received', change)
            self.assertIsNone(document)

    def test_offline_inspection_preserves_original_result_without_network(self):
        path = self.saved_session()
        record = json.loads(path.read_text())
        record['fetch_attempts'] = [{'http_status': 200, 'provider_code': '1008',
            'outcome': 'unexpected_eaadhaar_response_code', 'response_file': 'saved-fetch.json'}]
        flow.write_json(path, record)
        flow.write_json(self.root / 'saved-fetch.json', {'data': {
            'code': '1008', 'transaction_id': record['transaction_id'], 'eaadhaar': self.synthetic_aadhaar()}})
        with patch.object(flow, 'secret') as key, patch.object(flow.init, 'post_once') as post, \
                patch.object(flow, 'get_aadhaar_once') as get:
            self.assertEqual(self.run_cli('inspect'), 0)
            key.assert_not_called()
            post.assert_not_called()
            get.assert_not_called()
        updated = json.loads(path.read_text())['fetch_attempts'][0]
        self.assertEqual(updated['outcome'], 'unexpected_eaadhaar_response_code')
        self.assertEqual(updated['reanalysis']['outcome'], 'aadhaar_json_received')
        self.assertNotIn('Synthetic Test', path.read_text())

    def test_response_shape_does_not_expose_unknown_field_names_or_values(self):
        summary, document = flow.fetch_summary(200, {'data': {
            'code': '1008', 'private-person': 'sensitive value',
            'issued_file': {'name': 'another private-person'}}}, 'real-123')
        self.assertNotIn('private-person', json.dumps(summary))
        self.assertNotIn('sensitive value', json.dumps(summary))
        self.assertEqual(summary['response_shape']['issued_file'], 'dict')

    def test_personal_details_opt_in_offline_and_no_base64_output(self):
        path = self.saved_session()
        record = json.loads(path.read_text())
        record['fetch_attempts'] = [{'http_status': 200, 'response_file': 'personal-test.json'}]
        flow.write_json(path, record)
        document = self.synthetic_aadhaar()
        flow.write_json(self.root / 'personal-test.json', {'data': {
            'code': '1008', 'transaction_id': record['transaction_id'], 'eaadhaar': document}})
        for show in (False, True):
            with patch('sys.argv', ['flow', 'inspect'] + (['--show-details'] if show else [])), \
                    patch('sys.stdout', new_callable=io.StringIO) as output, \
                    patch.object(flow, 'get_aadhaar_once') as get, patch.object(flow, 'secret') as key:
                self.assertEqual(flow.main(), 0)
                self.assertEqual('Synthetic Test' in output.getvalue(), show)
                self.assertNotIn('synthetic-not-real-photo', output.getvalue())
                get.assert_not_called()
                key.assert_not_called()

    def test_photo_exports_only_image_bytes_locally(self):
        document = self.synthetic_aadhaar()
        photo = b'\xff\xd8\xffsynthetic-test-bytes'
        document['CertificateData']['KycRes']['UidData']['Pht'] = base64.b64encode(photo).decode()
        path = flow.export_photo(document, self.root / 'session-test.json')
        self.assertEqual(path.suffix, '.jpg')
        self.assertEqual(path.read_bytes(), photo)
        document['CertificateData']['KycRes']['UidData']['Pht'] = base64.b64encode(b'<script>bad</script>').decode()
        with self.assertRaises(ValueError):
            flow.export_photo(document, self.root / 'other-session.json')

    def test_get_headers_json_query_and_no_redirect_forwarding(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'{"data":{"code":"1001"}}'
        with patch('urllib.request.build_opener') as build:
            build.return_value.open.return_value = response
            flow.get_aadhaar_once('test-key', 'transaction-123', 'reference-123')
            build.return_value.open.assert_called_once()
            request = build.return_value.open.call_args.args[0]
            headers = {k.lower(): v for k, v in request.header_items()}
            self.assertEqual(request.method, 'GET')
            self.assertEqual(request.full_url, flow.AADHAAR_ENDPOINT)
            self.assertEqual(headers['x-transaction-id'], 'transaction-123')
            self.assertEqual(headers['x-api-key'], 'test-key')
            self.assertEqual(headers['x-auth-type'], 'API-Key')
            self.assertIsInstance(build.call_args.args[0], flow.init.NoRedirect)

    def test_expired_missing_consent_and_http_errors_are_not_success(self):
        for status, code in [(200, '1001'), (200, '1009'), (200, '1010'), (200, '1018'),
                             (400, 'DIGILOCKER_AUTHORIZATION_NOT_COMPLETED'), (403, '1011')]:
            summary, document = flow.fetch_summary(status, {'data': {'code': code}}, 'tx1')
            self.assertIsNone(document)
            self.assertNotEqual(summary['outcome'], 'aadhaar_json_received')
            self.assertFalse(summary['identity_verified'])

    def test_wrong_transaction_and_placeholder_document_rejected(self):
        response = {'data': {'code': '1011', 'transaction_id': 'wrong-id', 'eaadhaar': {'name': 'test'}}}
        summary, document = flow.fetch_summary(200, response, 'right-id')
        self.assertEqual(summary['outcome'], 'transaction_mismatch')
        self.assertIsNone(document)
        summary, document = flow.fetch_summary(200, {'data': {'code': '1011', 'eaadhaar_link': 'XXXX'}}, 'tx1')
        self.assertEqual(summary['outcome'], 'unexpected_response')
        self.assertIsNone(document)

    def test_dry_runs_do_not_read_key_or_send(self):
        self.saved_session()
        with patch.object(flow, 'secret') as key, patch.object(flow.init, 'post_once') as post, \
                patch.object(flow, 'get_aadhaar_once') as get:
            self.assertEqual(self.run_cli('start'), 0)
            self.assertEqual(self.run_cli('fetch'), 0)
            key.assert_not_called()
            post.assert_not_called()
            get.assert_not_called()


if __name__ == '__main__':
    unittest.main()
