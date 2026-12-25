"""Set the marketing version after Capacitor regenerates the Xcode project.

Leave CURRENT_PROJECT_VERSION to Codemagic's agvtool build number step.
"""
import json
from pathlib import Path
import re


def configure(root):
    version = json.loads((root / 'package.json').read_text(encoding='utf-8'))['version']
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError(f'Invalid iOS release version {version!r}')
    project = root / 'ios/App/App.xcodeproj/project.pbxproj'
    source = project.read_text(encoding='utf-8')
    updated, count = re.subn(r'(?m)^(\s*)MARKETING_VERSION = [^;\n]+;',
                             rf'\g<1>MARKETING_VERSION = {version};', source)
    if count != 2:
        raise ValueError('Expected Debug and Release marketing versions in the Capacitor template')
    project.write_text(updated, encoding='utf-8')
    print(f'Configured iOS version {version}')


if __name__ == '__main__':
    configure(Path(__file__).resolve().parents[1])
