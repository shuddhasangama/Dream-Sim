"""Check the generated Info.plist and the IPA validation without needing Xcode."""
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


class EncryptionTests(unittest.TestCase):
    def test_generated_plist_and_packaged_boolean(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = root / 'ios/App/App'
            app.mkdir(parents=True)
            (root / 'scripts').mkdir()
            shutil.copy(ROOT / 'capacitor.config.json', root)
            with tarfile.open(ROOT / 'node_modules/@capacitor/cli/assets/ios-spm-template.tar.gz') as template:
                for name in ('Info.plist', 'AppDelegate.swift'):
                    (app / name).write_bytes(template.extractfile('App/App/' + name).read())
            for script in ('configure-ios-privacy.py', 'configure-ios-scenes.py', 'SceneDelegate.swift'):
                shutil.copy(ROOT / 'scripts' / script, root / 'scripts')
            for script in ('configure-ios-privacy.py', 'configure-ios-scenes.py'):
                subprocess.run([sys.executable, str(root / 'scripts' / script)], check=True)
            settings = plistlib.loads((app / 'Info.plist').read_bytes())
            key = 'ITSAppUsesNonExemptEncryption'
            self.assertIs(settings[key], False)
            self.assertIn('NSCameraUsageDescription', settings)
            self.assertNotIn('NSMicrophoneUsageDescription', settings)
            self.assertNotIn('NSSpeechRecognitionUsageDescription', settings)
            ipa = root / 'test.ipa'
            for value in (False, True, 'false', None):
                with self.subTest(value=value):
                    if value is None:
                        del settings[key]
                    else:
                        settings[key] = value
                    with ZipFile(ipa, 'w') as archive:
                        archive.writestr('Payload/App.app/Info.plist', plistlib.dumps(settings, fmt=plistlib.FMT_BINARY))
                        archive.writestr('Payload/App.app/Frameworks/Other.framework/Info.plist', plistlib.dumps({key:False}))
                    run = subprocess.run([sys.executable, str(ROOT / 'scripts/check_ios_encryption.py'), str(ipa)], capture_output=True)
                    self.assertEqual(run.returncode == 0, value is False, run.stderr)


if __name__ == '__main__':
    unittest.main()
