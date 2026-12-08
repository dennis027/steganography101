/** Passphrase generation and password strength estimation, entirely in the browser.
 *
 *  Generated passphrases are random pronounceable words (consonant–vowel patterns) drawn with
 *  crypto.getRandomValues, so their entropy is exact, not estimated. The strength meter for typed
 *  passwords is a heuristic estimate (character pools minus penalties for common patterns); it is
 *  labelled as such and is no substitute for the server-side policy. */

const CONSONANTS = 'bdfghjklmnprstvz'; // 16
const VOWELS = 'aeiou'; // 5
const PATTERN = 'cvcvc';
export const BITS_PER_WORD = Math.log2(CONSONANTS.length ** 3 * VOWELS.length ** 2);

function randomBelow(n: number): number {
  const limit = Math.floor(0x1_0000_0000 / n) * n; // rejection sampling: no modulo bias
  const buf = new Uint32Array(1);
  do { crypto.getRandomValues(buf); } while (buf[0] >= limit);
  return buf[0] % n;
}

export interface Passphrase { value: string; bits: number }

export function generatePassphrase(words = 5, separator = '-'): Passphrase {
  const out: string[] = [];
  for (let w = 0; w < words; w++) {
    let word = '';
    for (const p of PATTERN) word += (p === 'c' ? CONSONANTS : VOWELS)[randomBelow(p === 'c' ? 16 : 5)];
    out.push(word);
  }
  const cap = randomBelow(words);
  out[cap] = out[cap][0].toUpperCase() + out[cap].slice(1);
  const digit = randomBelow(100);
  const value = out.join(separator) + separator + String(digit).padStart(2, '0');
  return { value, bits: words * BITS_PER_WORD + Math.log2(words) + Math.log2(100) };
}

const COMMON = new Set(['password', 'passw0rd', '123456', '12345678', '123456789', 'qwerty', 'qwertyuiop', 'letmein',
  'welcome', 'admin', 'administrator', 'iloveyou', 'monkey', 'dragon', 'football', 'baseball', 'abc123', 'sunshine',
  'princess', 'trustno1', 'master', 'secret', 'changeme', 'password1', 'p@ssw0rd', 'umbra', 'steganography',
  'shadow', 'superman', 'michael', 'charlie', 'login', 'starwars', 'whatever', 'hello', 'freedom', 'qazwsx']);
const ROWS = ['qwertyuiop', 'asdfghjkl', 'zxcvbnm', '1234567890', 'abcdefghijklmnopqrstuvwxyz'];

export interface Strength { bits: number; score: 0 | 1 | 2 | 3 | 4; label: string; hints: string[] }

const LABELS = ['Very weak', 'Weak', 'Fair', 'Strong', 'Very strong'];

export function estimateStrength(pw: string, context: string[] = []): Strength {
  const hints: string[] = [];
  if (!pw) return { bits: 0, score: 0, label: LABELS[0], hints: ['Enter a password or generate a passphrase.'] };
  let pool = 0;
  if (/[a-z]/.test(pw)) pool += 26;
  if (/[A-Z]/.test(pw)) pool += 26;
  if (/[0-9]/.test(pw)) pool += 10;
  if (/[^a-zA-Z0-9]/.test(pw)) pool += 33;
  // Count runs and sequences as single characters, then charge the pool for the rest.
  let effective = 0;
  for (let i = 0; i < pw.length; i++) {
    const repeat = i > 0 && pw[i] === pw[i - 1];
    const lower = pw.toLowerCase();
    const seq = i > 1 && ROWS.some((r) => r.includes(lower.slice(i - 2, i + 1)) || [...r].reverse().join('').includes(lower.slice(i - 2, i + 1)));
    effective += repeat || seq ? 0.25 : 1;
  }
  let bits = effective * Math.log2(Math.max(pool, 1));
  const lower = pw.toLowerCase();
  const stripped = lower.replace(/[^a-z0-9@]/g, '').replace(/\d+$/, '');
  if (COMMON.has(lower) || COMMON.has(stripped)) { bits = Math.min(bits, 10); hints.push('This is a very common password.'); }
  for (const c of context.filter((x) => x && x.length >= 3)) {
    if (lower.includes(c.toLowerCase())) { bits -= 12; hints.push('Avoid your username or name.'); break; }
  }
  if (/(.)\1{2,}/.test(pw)) hints.push('Avoid repeated characters.');
  if (pw.length < 12) hints.push('Use at least 12 characters; a passphrase of several words is easier to remember.');
  if (pool <= 26 && pw.length < 16) hints.push('Mix in other character types or add more words.');
  bits = Math.max(0, Math.round(bits));
  const score = (bits < 28 ? 0 : bits < 40 ? 1 : bits < 60 ? 2 : bits < 80 ? 3 : 4) as Strength['score'];
  return { bits, score, label: LABELS[score], hints };
}
