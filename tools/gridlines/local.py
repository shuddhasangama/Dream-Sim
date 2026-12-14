"""Local-only inputs and evidence paths. Do not inherit a deployed API key."""
import getpass
import json
from pathlib import Path
import warnings

RESULTS = Path(__file__).resolve().parent / 'results'


def hidden(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        try:
            return getpass.getpass(prompt)
        except getpass.GetPassWarning:
            raise ValueError('Hidden input unavailable. Use an interactive terminal.') from None


def secret():
    key = hidden('Gridlines TEST API key (hidden): ')
    if not key or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ValueError('API key is empty or contains invalid characters.')
    return key


def local_path(root, path):
    # Never follow a redirected results directory or a receipt outside it.
    if root.resolve() != root or path.resolve().parent != root or path.is_symlink():
        raise ValueError('Use only local files directly inside tools/gridlines/results/.')
    return path


def redact_key(response, key):
    return json.loads(json.dumps(response).replace(json.dumps(key)[1:-1], '[REDACTED_API_KEY]'))
