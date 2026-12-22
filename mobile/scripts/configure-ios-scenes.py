"""Adopt UIScene after Codemagic regenerates the Capacitor iOS project."""
from pathlib import Path
import plistlib
import sys

MARKER = '// DHASHU SCENE LIFECYCLE'


def configure(app_dir):
    app_dir = Path(app_dir)
    delegate = app_dir / 'AppDelegate.swift'
    source = delegate.read_text(encoding='utf-8')
    scene = Path(__file__).with_name('SceneDelegate.swift').read_text(encoding='utf-8')
    if 'class SceneDelegate' in source and MARKER not in source:
        raise RuntimeError('Unexpected existing SceneDelegate; review before replacing.')
    source = source.split(MARKER)[0].rstrip() + '\n\n' + MARKER + '\n' + scene
    path = app_dir / 'Info.plist'
    with path.open('rb') as stream:
        settings = plistlib.load(stream)
    # Regeneration also resets URL types. SceneDelegate can only receive
    # the Signzy and payment handoffs when iOS knows which app to open.
    types = settings.setdefault('CFBundleURLTypes', [])
    if not any('dhashu' in item.get('CFBundleURLSchemes', []) for item in types):
        types.append({'CFBundleURLName': 'com.dhashu.app',
                      'CFBundleURLSchemes': ['dhashu'], 'CFBundleTypeRole': 'Editor'})
    storyboard = settings.pop('UIMainStoryboardFile', 'Main')
    settings.pop('UIMainStoryboardFile~ipad', None)
    settings['UIApplicationSceneManifest'] = {
        'UIApplicationSupportsMultipleScenes': False,
        'UISceneConfigurations': {
            'UIWindowSceneSessionRoleApplication': [{
                'UISceneConfigurationName': 'Default Configuration',
                'UISceneClassName': 'UIWindowScene',
                'UISceneDelegateClassName': '$(PRODUCT_MODULE_NAME).SceneDelegate',
                'UISceneStoryboardFile': storyboard,
            }],
        },
    }
    delegate.write_text(source, encoding='utf-8')
    with path.open('wb') as stream:
        plistlib.dump(settings, stream)
    print('Configured single-window UIScene lifecycle and Capacitor return links.')


if __name__ == '__main__':
    configure(sys.argv[1] if len(sys.argv) > 1 else
              Path(__file__).resolve().parents[1] / 'ios' / 'App' / 'App')
