"""Sandbox boundary checks using synthetic inputs and no outbound requests."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from gridlines import digilocker
from tools.gridlines import digilocker_flow as flow, digilocker_init, local, profile_flow


class SandboxTests(unittest.TestCase):
    def test_private_artifacts_are_ignored(self):
        root = Path(__file__).resolve().parents[2]
        if not (root / '.git').exists() or not shutil.which('git'):
            self.skipTest('Requires a Git checkout')
        samples = [
            'tools/gridlines/results/any-file',
            'tools/gridlines/results/nested/photo.jpg',
            'tools/gridlines/.env.test',
            'tools/gridlines/renamed-receipt.json',
            'latest-session.json', 'session-example.json.tmp', 'init-example.json',
            'init-response-example.json', 'fetch-response-example.json',
            'aadhaar-example.json', 'profile-example.json', 'session-example-photo.png',
            'copies/profile-example.json', 'copies/init-example-photo.jpg',
        ]
        ignored = subprocess.run(
            ['git', 'check-ignore', '--no-index', '--', *samples], cwd=root, check=True,
            text=True, capture_output=True, env=os.environ.copy(),
        )
        self.assertEqual(set(samples), set(ignored.stdout.splitlines()))
        for filename in ('.railwayignore', '.dockerignore'):
            rules = (root / filename).read_text(encoding='utf-8').splitlines()
            self.assertIn('tools/gridlines/', rules)
            self.assertIn('tools/gridlines/results/', rules)

    def test_runners_share_one_local_results_directory(self):
        expected = Path(__file__).resolve().parents[2] / 'tools' / 'gridlines' / 'results'
        for runner in (flow, digilocker_init, profile_flow):
            self.assertEqual(runner.RESULTS, expected)

    def test_reject_external_session_before_credentials_or_request(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(flow, 'secret') as key, \
                patch.object(flow, 'get_aadhaar_once') as get:
            outside = Path(tmp) / 'session-outside.json'
            outside.write_text(json.dumps({'environment': 'api', 'transaction_id': 'synthetic-123'}))
            with patch('sys.argv', ['flow', 'fetch', '--send', '--session', str(outside)]):
                with self.assertRaisesRegex(ValueError, 'local files'):
                    flow.main()
            key.assert_not_called()
            get.assert_not_called()

    def test_no_production_mode_or_production_receipts(self):
        with patch('urllib.request.build_opener') as opener:
            with self.assertRaises(ValueError):
                digilocker.post_once({}, 'fake', 'ref', environment='production')
            opener.assert_not_called()
        with tempfile.TemporaryDirectory() as tmp, patch.object(flow, 'RESULTS', Path(tmp)):
            path = Path(tmp) / 'session-fake.json'
            path.write_text(json.dumps({'environment': 'production', 'transaction_id': 'synthetic-123'}))
            with self.assertRaises(ValueError):
                flow.load_session(path)

    def test_start_requires_explicit_callback_before_sending(self):
        with patch('sys.argv', ['flow', 'start', '--send']), patch.object(flow, 'secret') as key, \
                patch.object(digilocker, 'post_once') as post:
            with self.assertRaisesRegex(ValueError, 'callback'):
                flow.main()
            key.assert_not_called()
            post.assert_not_called()

    def test_private_prompt_ignores_inherited_credentials(self):
        with patch('os.environ', {'ONGRID_API_KEY': 'inherited-placeholder'}), \
                patch.object(local, 'hidden', return_value='synthetic-test-key') as prompt:
            self.assertEqual(local.secret(), 'synthetic-test-key')
            prompt.assert_called_once()

    def test_auth_and_saved_documents_redact_escaped_keys(self):
        key = 'fake"key\\with-escapes'
        result = local.redact_key({'nested': [key, 'ordinary']}, key)
        self.assertEqual(result, {'nested': ['[REDACTED_API_KEY]', 'ordinary']})

    def test_dry_run_never_creates_evidence(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()), \
                patch('urllib.request.build_opener') as opener, patch('getpass.getpass') as prompt:
            root = Path(tmp) / 'results'
            with patch.object(flow, 'RESULTS', root), patch.object(profile_flow, 'RESULTS', root), \
                    patch('sys.argv', ['flow', 'start']):
                self.assertEqual(flow.main(), 0)
                self.assertEqual(profile_flow.run(['both']), 0)
            prompt.assert_not_called()
            opener.assert_not_called()
            self.assertFalse(root.exists())

    def test_output_target_cannot_escape_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with self.assertRaises(ValueError):
                local.local_path(root, root / '..' / 'escape.json')
            with patch.object(profile_flow, 'RESULTS', root):
                with self.assertRaises(ValueError):
                    profile_flow.save_response({'receipt_id': '/../../escape'})
