"""Apply privacy descriptions and export compliance after Capacitor regenerates iOS."""
import json
from pathlib import Path
import plistlib

root = Path(__file__).resolve().parents[1]
path = root / 'ios' / 'App' / 'App' / 'Info.plist'
# Capacitor does not merge ios.infoPlist into the generated native target.
key = 'ITSAppUsesNonExemptEncryption'
config = json.loads((root / 'capacitor.config.json').read_text(encoding='utf-8'))
declaration = config['ios']['infoPlist'][key]
if type(declaration) is not bool:
    raise ValueError(f'{key} must be a Boolean')
with path.open('rb') as source:
    settings = plistlib.load(source)
for obsolete in ('NSMicrophoneUsageDescription', 'NSSpeechRecognitionUsageDescription'):
    settings.pop(obsolete, None)
settings.update({
    key: declaration,
    'NSCameraUsageDescription': 'Take a selfie for your avatar or identity comparison, only when you choose to capture it.',
    'NSPhotoLibraryUsageDescription': 'Choose a recent selfie for your avatar or a photo for your DhaShu profile.',
    'NSPhotoLibraryAddUsageDescription': 'Save a receipt image to Photos when you choose Share receipt. Identity captures are never saved to Photos.',
})
with path.open('wb') as target:
    plistlib.dump(settings, target)
print(f'Applied iOS privacy descriptions and {key}={declaration}.')
