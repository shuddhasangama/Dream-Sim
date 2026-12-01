"""rel-docs: the handover entry point and its focused documents link only to documents that exist."""
import re
import unittest
from pathlib import Path

DOCS = Path(__file__).resolve().parent / 'docs'


class HandoverDocsTests(unittest.TestCase):
    def test_every_link_resolves(self):
        for name in ('HANDOVER.md', 'ARCHITECTURE.md', 'RELEASE_RUNBOOK.md', 'PROVIDERS.md', 'INCIDENTS.md', 'BACKUP_RESTORE.md'):
            text = (DOCS / name).read_text(encoding='utf-8')
            for target in re.findall(r'\]\(([A-Za-z0-9_.\-]+\.md)\)', text):
                with self.subTest(doc=name, link=target):
                    self.assertTrue((DOCS / target).exists())

    def test_handover_names_the_required_documents(self):
        text = (DOCS / 'HANDOVER.md').read_text(encoding='utf-8')
        for name in ('PAYMENTS', 'PUSH', 'ALERTS', 'SCALING', 'MIGRATIONS', 'KEY_MANAGEMENT', 'CLIENT_IP', 'CERT_PINNING',
                     'GO_LIVE_RUNBOOK', 'RELEASE_CHECKLIST', 'ENVIRONMENT', 'ARCHITECTURE', 'PROVIDERS', 'INCIDENTS', 'BACKUP_RESTORE'):
            self.assertIn(f'{name}.md', text, name)
        self.assertIn('```mermaid', (DOCS / 'ARCHITECTURE.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
