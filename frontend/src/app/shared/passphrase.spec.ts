import { BITS_PER_WORD, estimateStrength, generatePassphrase } from './passphrase';

describe('passphrase generator', () => {
  it('produces the stated shape and exact entropy', () => {
    const p = generatePassphrase(5);
    expect(p.value).toMatch(/^([a-zA-Z]{5}-){5}\d{2}$/);
    expect(p.value.replace(/[^A-Z]/g, '').length).toBe(1);
    expect(p.bits).toBeCloseTo(5 * BITS_PER_WORD + Math.log2(5) + Math.log2(100), 6);
    expect(p.bits).toBeGreaterThan(85);
  });
  it('is random', () => {
    const seen = new Set(Array.from({ length: 50 }, () => generatePassphrase(4).value));
    expect(seen.size).toBe(50);
  });
});

describe('strength estimate', () => {
  it('ranks common and short passwords low', () => {
    expect(estimateStrength('password').score).toBe(0);
    expect(estimateStrength('Password1!').hints.join(' ')).toContain('common');
    expect(estimateStrength('aaaaaaaaaaaa').score).toBeLessThan(2);
    expect(estimateStrength('qwertyuiop').score).toBe(0);
  });
  it('ranks generated passphrases high', () => {
    expect(estimateStrength(generatePassphrase(5).value).score).toBe(4);
  });
  it('penalises the username', () => {
    const a = estimateStrength('operator-Blue-Fox-77');
    const b = estimateStrength('operator-Blue-Fox-77', ['operator']);
    expect(b.bits).toBeLessThan(a.bits);
    expect(b.hints.join(' ')).toContain('username');
  });
});
