"""security Part 3.2: password rules shared by the server and (as data) the app's strength meter.

Rules: 12 to 128 characters; not a common or guessable password (a short built-in list plus
patterns: one repeated character, a straight run like 123456789012, a common word padded with
digits or symbols (Password@2026), or the member's own phone digits). The server is the final authority."""
import re

MIN_LENGTH, MAX_LENGTH = 12, 128
COMMON = frozenset('''
123456789012 1234567890123 password1234 password12345 passwordpassword qwertyuiop12 qwertyuiopas
iloveyou1234 letmein12345 welcome12345 admin1234567 abcdefghijkl abcdef123456 111111111111
000000000000 123123123123 qwerty123456 india1234567 indian123456 bharat123456 sachin123456
monkey123456 dragon123456 sunshine1234 princess1234 football1234 baseball1234 superman1234
changeme1234 trustno11234 asdfghjkl123 zxcvbnm12345 1q2w3e4r5t6y q1w2e3r4t5y6 passw0rd1234
'''.split())
# A common word padded with digits or symbols (e.g. Password@2026, qwerty!!!!!!) is refused.
COMMON_WORDS = frozenset({'password', 'passwords', 'passw', 'qwerty', 'qwertyuiop', 'dhashu', 'iloveyou', 'welcome', 'letmein',
                          'admin', 'india', 'monkey', 'dragon', 'sunshine', 'princess', 'football', 'cricket', 'abc', 'abcdef'})
SEQUENCES = ('0123456789', 'abcdefghijklmnopqrstuvwxyz', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm')


def problems(password, phone=None):
    """A list of short, member-facing reasons this password is refused ([] = fine)."""
    if not isinstance(password, str):
        return ['Use a password of 12 to 128 characters.']
    out = []
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        out.append('Use a password of 12 to 128 characters.')
    low = password.lower()
    core = re.sub(r'[^a-z]', '', low)
    if low in COMMON or core in COMMON_WORDS or (not core and len(set(low)) <= 4):
        out.append('This password is too common. Choose something only you would know.')
    elif len(set(low)) <= 2:
        out.append('Avoid repeating the same characters.')
    elif any(low in seq * 3 or low in seq[::-1] * 3 for seq in SEQUENCES):
        out.append('Avoid straight runs like 123456 or abcdef.')
    digits = re.sub(r'\D', '', phone or '')
    if len(digits) >= 10 and digits[-10:] in re.sub(r'\D', '', password):
        out.append('Do not use your phone number in your password.')
    return out


def strength(password):
    """0-4 for the app's meter (length and variety), after the rules above pass."""
    if problems(password):
        return 0
    score = 1 + (len(password) >= 16) + (len(password) >= 20)
    classes = sum(bool(re.search(p, password)) for p in (r'[a-z]', r'[A-Z]', r'\d', r'[^A-Za-z0-9]'))
    return min(4, score + (classes >= 3))
