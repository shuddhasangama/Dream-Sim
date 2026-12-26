"""Only export a closed-test AAB if the packaged web app targets Railway simulation."""
import re
import sys
from zipfile import ZipFile

ORIGIN = b'https://dream-sim-simulation.up.railway.app'
PUBLIC = 'base/assets/public/'


def check(path):
    with ZipFile(path) as bundle:
        html = bundle.read(PUBLIC + 'index.html')
        for directive in (b'connect-src', b'media-src'):
            if directive + b" 'self' " + ORIGIN + b';' not in html:
                raise ValueError('Unexpected simulation content security policy')
        api_found = False
        for name in bundle.namelist():
            if not name.startswith(PUBLIC) or not name.endswith(('.html', '.js', '.json')):
                continue
            data = bundle.read(name)
            for url in re.findall(rb'https?://[\w.-]+\.up\.railway\.app\b(?::\d+)?', data):
                if url != ORIGIN:
                    raise ValueError(f'Unexpected Railway host in {name}')
                if name.endswith('.js'):
                    api_found = True
        if not api_found:
            raise ValueError('Missing simulation API in packaged JavaScript')


if __name__ == '__main__':
    check(sys.argv[1])
    print('Closed testing bundle verified for', ORIGIN.decode())
