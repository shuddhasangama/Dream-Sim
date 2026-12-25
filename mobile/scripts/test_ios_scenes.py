"""Check the migration against the exact Capacitor template used by CI."""
import importlib.util
import json
from pathlib import Path
import plistlib
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('scenes', ROOT / 'scripts/configure-ios-scenes.py')
scenes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scenes)


class SceneMigrationTests(unittest.TestCase):
    def test_release_version_matches_package_in_both_configurations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / 'ios/App/App.xcodeproj/project.pbxproj'
            project.parent.mkdir(parents=True)
            with tarfile.open(ROOT / 'node_modules/@capacitor/cli/assets/ios-spm-template.tar.gz') as archive:
                original = archive.extractfile('App/App.xcodeproj/project.pbxproj').read().decode()
                plist = plistlib.loads(archive.extractfile('App/App/Info.plist').read())
            self.assertEqual(plist['CFBundleShortVersionString'], '$(MARKETING_VERSION)')
            project.write_text(original, encoding='utf-8')
            manifest = (ROOT / 'package.json').read_text(encoding='utf-8')
            (root / 'package.json').write_text(manifest, encoding='utf-8')
            version = json.loads(manifest)['version']
            script = root / 'scripts/configure-ios-version.py'
            script.parent.mkdir()
            script.write_bytes((ROOT / 'scripts' / script.name).read_bytes())
            for _ in range(2):
                subprocess.run([sys.executable, str(script)], check=True)
                updated = project.read_text(encoding='utf-8')
                self.assertEqual(updated.count(f'MARKETING_VERSION = {version};'), 2)
                self.assertEqual(updated, original.replace('MARKETING_VERSION = 1.0;', f'MARKETING_VERSION = {version};'))

    def test_generated_template_is_migrated_and_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Path(directory)
            with tarfile.open(ROOT / 'node_modules/@capacitor/cli/assets/ios-spm-template.tar.gz') as archive:
                for name in ('Info.plist', 'AppDelegate.swift'):
                    (app / name).write_bytes(archive.extractfile('App/App/' + name).read())
            original = plistlib.loads((app / 'Info.plist').read_bytes())
            scenes.configure(app)
            first = {name: (app / name).read_bytes() for name in ('Info.plist', 'AppDelegate.swift')}
            scenes.configure(app)
            self.assertEqual(first, {name: (app / name).read_bytes() for name in first})
            settings = plistlib.loads(first['Info.plist'])
            self.assertEqual(sum('dhashu' in t['CFBundleURLSchemes']
                                 for t in settings['CFBundleURLTypes']), 1)
            self.assertNotIn('UIMainStoryboardFile', settings)
            self.assertEqual(settings['UILaunchStoryboardName'], original['UILaunchStoryboardName'])
            manifest = settings['UIApplicationSceneManifest']
            self.assertFalse(manifest['UIApplicationSupportsMultipleScenes'])
            config = manifest['UISceneConfigurations']['UIWindowSceneSessionRoleApplication'][0]
            self.assertEqual(config['UISceneStoryboardFile'], 'Main')
            self.assertEqual(config['UISceneDelegateClassName'], '$(PRODUCT_MODULE_NAME).SceneDelegate')
            source = first['AppDelegate.swift'].decode()
            self.assertEqual(source.count('class SceneDelegate:'), 1)
            for callback in ('connectionOptions.urlContexts', 'connectionOptions.userActivities',
                             'openURLContexts', 'continue userActivity', 'ApplicationDelegateProxy.shared'):
                self.assertIn(callback, source)


if __name__ == '__main__':
    unittest.main()
