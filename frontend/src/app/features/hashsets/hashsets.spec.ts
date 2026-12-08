import { CATEGORY_UI, countSha256 } from './hashsets';

describe('hash sets', () => {
  it('counts SHA-256 lines in every accepted format', () => {
    const a = 'a'.repeat(64);
    const text = [`${a}`, `${a}  file.bin`, `"${a}","label"`, `${a.toUpperCase()},x`, 'd41d8cd98f00b204e9800998ecf8427e', `${a}0`, '# c'].join('\n');
    expect(countSha256(text)).toBe(4);
    expect(countSha256('')).toBe(0);
  });
  it('labels every category', () => {
    expect(Object.keys(CATEGORY_UI).sort()).toEqual(['KNOWN_BAD', 'KNOWN_GOOD', 'WATCH']);
  });
});
