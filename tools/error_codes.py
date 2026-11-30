"""e2e-flow 4/6: every error code the API can return, found by scanning the server source.

Sources (all non-test .py files in the repository root and its packages):
  ApiError('code', ...)                     the ~550 raise sites
  failure(msg, 4xx, 'code') / code='...'    auth.py, abuse_guard.py, api.py helpers
  NAME_CODE = '...' / APP_SESSION_REQUIRED  constants raised by name
  api.py's status -> default code map       codes the envelope fills in for bare 4xx/5xx

Used by test_error_catalogue.py: it fails when the server can return a code that the
mobile error catalogue (mobile/src/errorCatalogue.json) has no entry for.

    python tools/error_codes.py            # print the codes, one per line
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIP_DIRS = {'.venv', 'venv', 'node_modules', 'mobile', 'tests', '.git', 'tools', 'migrations', '__pycache__', 'dev-reports', 'data'}
SNAKE = r"[a-z][a-z0-9_]*"
PATTERNS = [
    re.compile(r"ApiError\(\s*['\"](" + SNAKE + r")['\"]"),
    re.compile(r"failure\([^\n]*?,\s*\d{3}\s*,\s*['\"](" + SNAKE + r")['\"]"),
    # api.py's own helper takes the code first: failure('code', 'message', status)
    re.compile(r"failure\(\s*['\"](" + SNAKE + r")['\"]\s*,\s*['\"]"),
    re.compile(r"\bcode\s*=\s*['\"](" + SNAKE + r")['\"]"),
    re.compile(r"\b(?:[A-Z_]*CODE[A-Z_]*|APP_SESSION_REQUIRED)\s*=\s*['\"](" + SNAKE + r")['\"]"),
]
# `code = 'a' if ... else ('b' if ... else 'c')` spread over two lines (evolution_service.py).
CODE_EXPR = re.compile(r"^\s*code\s*=\s*['\"]")
# The candidate results of the expression, not the strings it tests (`'x' in text`).
QUOTED_RESULT = re.compile(r"(?<![\[\w])['\"](" + SNAKE + r")['\"](?![\w'\"\]]|\s+(?:in|not)\b)")
STATUS_MAP = re.compile(r"\b\d{3}:\s*['\"](" + SNAKE + r")['\"]")
# Words that match the patterns above but are not error codes (field names, enum values).
NOT_CODES = {'utf', 'phone', 'email'}


def python_files():
    for path in ROOT.rglob('*.py'):
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        if rel.name.startswith('test_') or rel.name == 'conftest.py':
            continue
        yield path


def server_error_codes() -> dict[str, list[str]]:
    """code -> sorted list of files that can raise it."""
    found: dict[str, set[str]] = {}
    for path in python_files():
        text = path.read_text(encoding='utf-8', errors='replace')
        names = set()
        for pattern in PATTERNS:
            names.update(pattern.findall(text))
        lines = text.splitlines()
        for i, line in enumerate(lines):
            # Only when the expression is raised a few lines later (not a status value).
            if CODE_EXPR.match(line) and any('ApiError(code' in later for later in lines[i:i + 5]):
                expr = line + (lines[i + 1] if line.rstrip().endswith('(') and i + 1 < len(lines) else '')
                names.update(QUOTED_RESULT.findall(expr))
        if path.name == 'api.py':
            names.update(STATUS_MAP.findall(text))
        for name in names - NOT_CODES:
            found.setdefault(name, set()).add(path.relative_to(ROOT).as_posix())
    # The envelope's own fallback when a handler gives no code (api.py).
    found.setdefault('internal_error', set()).add('api.py')
    return {k: sorted(v) for k, v in sorted(found.items())}


if __name__ == '__main__':
    codes = server_error_codes()
    for code, files in codes.items():
        print(f'{code}\t{", ".join(files[:3])}{" …" if len(files) > 3 else ""}')
    print(f'# {len(codes)} codes')
