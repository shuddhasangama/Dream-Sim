"""Apply privacy descriptions after Codemagic regenerates the iOS project."""
from pathlib import Path
import plistlib

path = Path(__file__).resolve().parents[1] / 'ios' / 'App' / 'App' / 'Info.plist'
with path.open('rb') as source:
    settings = plistlib.load(source)
settings.update({
    'NSCameraUsageDescription': 'Take a selfie for your avatar or identity comparison, only when you choose to capture it.',
    'NSPhotoLibraryUsageDescription': 'Choose a recent selfie for your avatar or a photo for your DhaShu profile.',
    'NSPhotoLibraryAddUsageDescription': 'Save a receipt image to Photos when you choose Share receipt. Identity captures are never saved to Photos.',
    # quick-fixes bug 4: Guru voice input (the phone turns speech into text in the message box; DhaShu never receives audio).
    'NSMicrophoneUsageDescription': 'Speak your Guru message instead of typing. Only the text you choose to send leaves your phone.',
    'NSSpeechRecognitionUsageDescription': 'Your phone turns what you say into text in the Guru message box. You can edit it before sending.',
})
with path.open('wb') as target:
    plistlib.dump(settings, target)
print('Applied iOS camera, photo, microphone and speech privacy descriptions.')
