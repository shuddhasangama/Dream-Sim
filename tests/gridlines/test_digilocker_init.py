import io
import json
import unittest
from unittest.mock import patch, MagicMock
import urllib.error
from gridlines import digilocker as init
from tools.gridlines import digilocker_init as cli


class InitTests(unittest.TestCase):
    def test_minimal_body_has_no_mobile_or_aadhaar(self):
        self.assertEqual(init.payload('https://example.invalid/return'),
                         {'redirect_uri': 'https://example.invalid/return', 'consent': 'Y'})

    def test_mobile_linkage_uses_documented_string_boolean(self):
        body = init.payload('https://example.invalid/return', '9876543210', 'PINLESS')
        self.assertEqual(body['check_account_linked'], 'true')
        self.assertEqual(body['sign_up_preference'], 'PINLESS')

    def test_reject_unsafe_return_and_invalid_mobile(self):
        for url in ('http://example.invalid', 'https://user:password@example.invalid', 'https://example.invalid/#fragment'):
            with self.assertRaises(ValueError): init.payload(url)
        with self.assertRaises(ValueError): init.payload('https://example.invalid', '+919876543210')

    def test_http_success_alone_is_not_link_or_identity_success(self):
        for code in ('1001', '1003', '1004', '9999'):
            result = init.summarize(200, {'data': {'code': code}})
            self.assertNotEqual(result['outcome'], 'authorization_link_created')
            self.assertFalse(result['identity_verified'])
        self.assertEqual(init.summarize(200, {'data': {'code': '1000'}})['outcome'], 'unexpected_response')

    def test_valid_link_only_returns_init_receipt(self):
        result = init.summarize(200, {'data': {'code': '1000', 'transaction_id': 'test-id',
                                             'authorization_url': 'https://example.invalid/consent'}})
        self.assertEqual(result['outcome'], 'authorization_link_created')
        self.assertFalse(result['identity_verified'])

    def test_documented_root_transaction_id_supported(self):
        result = init.summarize(200, {'transaction_id': 'real-123', 'data': {
            'code': '1000', 'authorization_url': 'https://example.invalid/consent'}})
        self.assertEqual(result['outcome'], 'authorization_link_created')
        self.assertEqual(result['transaction_id'], 'real-123')

    def test_authorization_query_spaces_encoded_without_rewriting_oauth(self):
        url = 'https://example.invalid/authorize?state=a%2Fb%3D&purpose=Know Your Customer&token=x+y'
        normalized = init.authorization_url(url)
        self.assertEqual(normalized, url.replace(' ', '%20'))
        result = init.summarize(200, {'data': {'code': '1000', 'transaction_id': 'real-123',
                                            'authorization_url': url}})
        self.assertEqual(result['outcome'], 'authorization_link_created')
        self.assertEqual(result['authorization_url'], normalized)

    def test_authorization_url_still_rejects_unsafe_forms(self):
        for url in ['http://example.invalid/a?purpose=A B',
                    'https://exa mple.invalid/a?purpose=A B',
                    'https://example.invalid/bad path?purpose=A B',
                    'https://example.invalid/a?purpose=A\tB',
                    'https://example.invalid/a?purpose=A\nB',
                    'https://user:pass@example.invalid/a',
                    'https://example.invalid/a#fragment']:
            with self.assertRaises(ValueError):
                init.authorization_url(url)

    def test_transaction_preserved_when_link_invalid(self):
        result = init.summarize(200, {'request_id': 'request-123', 'data': {
            'code': '1000', 'transaction_id': 'real-123', 'authorization_url': 'XXXXXX'}})
        self.assertEqual(result['transaction_id'], 'real-123')
        self.assertEqual(result['request_id'], 'request-123')
        self.assertIn('placeholder_authorization_url', result['diagnostics'])
        self.assertEqual(result['outcome'], 'unexpected_response')

    def test_placeholder_transaction_and_conflicting_ids_rejected(self):
        for transaction, root_id, expected in [('XXXXXXX', None, 'placeholder_transaction_id'),
                                                ('real-123', 'other-123', 'conflicting_transaction_ids')]:
            result = init.summarize(200, {'transaction_id': root_id, 'data': {
                'code': '1000', 'transaction_id': transaction,
                'authorization_url': 'https://example.invalid/consent'}})
            self.assertEqual(result['outcome'], 'unexpected_response')
            self.assertIn(expected, result['diagnostics'])

    def test_single_call_correct_auth_and_no_redirect_forwarding(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'{"data":{"code":"1000"}}'
        with patch('urllib.request.build_opener') as build:
            build.return_value.open.return_value = response
            init.post_once(init.payload('https://example.invalid/return'), 'test-only-key', 'reference', True)
            build.return_value.open.assert_called_once()
            req = build.return_value.open.call_args.args[0]
            self.assertTrue(req.full_url.startswith(init.MOCK_ENDPOINT))
            self.assertEqual(dict((k.lower(), v) for k,v in req.header_items())['x-api-key'], '123')
            self.assertEqual(dict((k.lower(), v) for k,v in req.header_items())['x-auth-type'], 'API-Key')
            self.assertTrue(req.full_url.endswith('?pinless=true'))
        self.assertIsNone(init.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://example.invalid'))

    def test_mock_placeholders_are_simulated_not_authorization(self):
        result = init.summarize(200, {'data': {'code': '1000', 'transaction_id': 'XXXXXXX',
                                             'authorization_url': 'XXXXXX'}}, 'mock')
        self.assertEqual(result['outcome'], 'mock_response_received')
        self.assertTrue(result['authorization_url_is_placeholder'])
        self.assertFalse(result['identity_verified'])
        self.assertNotIn('authorization_url', result)

    def test_mock_rejects_personal_data_before_network(self):
        with patch('urllib.request.build_opener') as build:
            with self.assertRaises(ValueError):
                init.post_once({'mobile_number': '9876543210'}, 'real-key', 'ref')
            build.assert_not_called()

    def test_authenticated_sandbox_requires_explicit_routing(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.read.return_value = b'{}'
        with patch('urllib.request.build_opener') as build:
            build.return_value.open.return_value = response
            init.post_once(init.payload('https://example.invalid'), 'test-key', 'ref', environment='api')
            req = build.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, init.ENDPOINT)
            self.assertEqual(dict((k.lower(), v) for k,v in req.header_items())['x-api-key'], 'test-key')

    def test_error_body_does_not_leak_raw_provider_message(self):
        result = init.summarize(400, {'error': {'message': 'sensitive provider details'}})
        self.assertNotIn('sensitive', json.dumps(result))

    def test_dry_run_never_calls_provider(self):
        with patch('sys.argv', ['test', '--redirect-uri', 'https://example.invalid/return']), \
                patch.object(cli, 'post_once') as post, patch('sys.stdout', new_callable=io.StringIO):
            self.assertEqual(cli.main(), 0)
            post.assert_not_called()


if __name__ == '__main__':
    unittest.main()
