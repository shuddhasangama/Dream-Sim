"""Verify the main app's export declaration in the packaged IPA before upload."""
from pathlib import Path
import plistlib
import re
import sys
from zipfile import ZipFile


def check(ipa):
    with ZipFile(ipa) as archive:
        paths = [p for p in archive.namelist() if re.fullmatch(r'Payload/[^/]+[.]app/Info[.]plist', p)]
        if len(paths) != 1:
            raise ValueError('Expected one main app Info.plist in the IPA')
        settings = plistlib.loads(archive.read(paths[0]))
    if settings.get('ITSAppUsesNonExemptEncryption') is not False:
        raise ValueError('Expected Boolean false for ITSAppUsesNonExemptEncryption. Review export compliance.')
    print(f'{Path(ipa).name} has the expected export declaration.')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit('Supply an IPA to check.')
    for filename in sys.argv[1:]:
        check(filename)
