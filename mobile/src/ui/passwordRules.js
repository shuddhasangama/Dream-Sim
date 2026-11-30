// forms 10: the password strength meter uses the SAME rules the server enforces
// (password_policy.py; GET /api/v1/auth/password/rules returns them). The server stays final.
export const MIN = 12, MAX = 128;
export const COMMON_WORDS = new Set(['password', 'passwords', 'passw', 'qwerty', 'qwertyuiop', 'dhashu', 'iloveyou', 'welcome', 'letmein',
  'admin', 'india', 'monkey', 'dragon', 'sunshine', 'princess', 'football', 'cricket', 'abc', 'abcdef']);
export const COMMON = new Set('000000000000 111111111111 123123123123 123456789012 1234567890123 1q2w3e4r5t6y abcdef123456 abcdefghijkl admin1234567 asdfghjkl123 baseball1234 bharat123456 changeme1234 dragon123456 football1234 iloveyou1234 india1234567 indian123456 letmein12345 monkey123456 passw0rd1234 password1234 password12345 passwordpassword princess1234 q1w2e3r4t5y6 qwerty123456 qwertyuiop12 qwertyuiopas sachin123456 sunshine1234 superman1234 trustno11234 welcome12345 zxcvbnm12345'.split(' '));
const SEQUENCES = ['0123456789', 'abcdefghijklmnopqrstuvwxyz', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm'];
export const STRENGTH_LABELS = ['Not accepted', 'Fair', 'Good', 'Strong', 'Very strong'];

export function passwordProblems(password, phone = '') {
  const p = String(password || '');
  if (!p) return [];
  const out = [];
  if (p.length < MIN || p.length > MAX) out.push(`Use ${MIN} to ${MAX} characters.`);
  const low = p.toLowerCase(), core = low.replace(/[^a-z]/g, '');
  if (COMMON.has(low) || COMMON_WORDS.has(core) || (!core && new Set(low).size <= 4)) out.push('Too common. Choose something only you would know.');
  else if (new Set(low).size <= 2) out.push('Avoid repeating the same characters.');
  else if (SEQUENCES.some((s) => (s.repeat(3)).includes(low) || ([...s].reverse().join('').repeat(3)).includes(low))) out.push('Avoid straight runs like 123456.');
  const digits = String(phone).replace(/\D/g, '');
  if (digits.length >= 10 && p.replace(/\D/g, '').includes(digits.slice(-10))) out.push('Do not use your phone number.');
  return out;
}

export function strength(password) {
  const p = String(password || '');
  if (!p || passwordProblems(p).length) return 0;
  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(p)).length;
  return Math.min(4, 1 + (p.length >= 16) + (p.length >= 20) + (classes >= 3));
}
