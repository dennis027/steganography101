import { bytes, shortHash } from './format';

describe('format', () => {
  it('formats byte sizes', () => {
    expect(bytes(512)).toBe('512 B');
    expect(bytes(2048)).toBe('2.0 KB');
    expect(bytes(5 * 1048576)).toBe('5.0 MB');
    expect(bytes(null)).toBe('—');
  });
  it('shortens hashes', () => {
    expect(shortHash('a'.repeat(64), 8)).toBe('aaaaaaaa…');
  });
});
