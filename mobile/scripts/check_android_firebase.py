"""Verify Firebase is really inside a packaged Android app (APK or AAB) before it is shipped.

Push crash fix (Dec 2026): a build without google-services.json installed fine and then crashed on the
first push registration ("Default FirebaseApp is not initialized"). Codemagic runs this on every Android
artifact. It checks the final package itself, not the build folders:
  - the google_app_id string resource exists and belongs to Firebase project dhashu-3b19a, and
  - the manifest declares FirebaseInitProvider (which creates the default FirebaseApp at start-up).
Usage: python3 scripts/check_android_firebase.py path/to/app.apk [more.aab ...]
"""
from pathlib import Path
import sys
from zipfile import ZipFile

PROJECT_NUMBER = '127176899202'          # Firebase project dhashu-3b19a (public: it is in every built app)
APP_ID_PREFIX = f'1:{PROJECT_NUMBER}:android:'
PROVIDER = 'com.google.firebase.provider.FirebaseInitProvider'


def _contains(blob, text):
    # Binary XML / resources.arsc may store strings as UTF-8 or UTF-16LE; AAB protobufs use UTF-8.
    return text.encode('utf-8') in blob or text.encode('utf-16-le') in blob


def check(package):
    with ZipFile(package) as archive:
        names = set(archive.namelist())
        if 'base/resources.pb' in names:                         # Android App Bundle
            resources = archive.read('base/resources.pb')
            manifest = archive.read('base/manifest/AndroidManifest.xml')
        elif 'resources.arsc' in names:                          # APK
            resources = archive.read('resources.arsc')
            manifest = archive.read('AndroidManifest.xml')
        else:
            raise ValueError(f'{package}: not an APK or AAB')
    problems = []
    if not _contains(resources, 'google_app_id'):
        problems.append('no google_app_id resource (google-services.json was not applied)')
    elif not _contains(resources, APP_ID_PREFIX):
        problems.append(f'google_app_id is not from Firebase project dhashu-3b19a ({PROJECT_NUMBER})')
    if not _contains(manifest, PROVIDER):
        problems.append('FirebaseInitProvider is missing from the merged manifest')
    if problems:
        raise ValueError(f'{Path(package).name}: ' + '; '.join(problems))
    print(f'{Path(package).name}: google_app_id (dhashu-3b19a) and FirebaseInitProvider present.')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit('Supply an APK or AAB to check.')
    failed = False
    for filename in sys.argv[1:]:
        try:
            check(filename)
        except Exception as error:                               # report every package, then fail
            print(f'FAILED {error}', file=sys.stderr)
            failed = True
    sys.exit(1 if failed else 0)
