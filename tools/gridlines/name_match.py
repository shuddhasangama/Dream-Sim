"""Run the standalone GL10046 test with the shared Profile Lookup client."""
import sys
from pathlib import Path

# Also support running the standalone script from inside tools/gridlines.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.gridlines.profile_flow import main

if __name__ == '__main__':
    main(['name-match', *sys.argv[1:]])
