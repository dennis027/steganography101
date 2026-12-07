import { filenameFrom } from '../../shared/download';
import { TOOL_TABS } from './tools';
import { countZeroWidth } from './text-stego';

describe('forensic tools helpers', () => {
  it('lists every tool once', () => {
    expect(new Set(TOOL_TABS.map((t) => t.id)).size).toBe(TOOL_TABS.length);
    expect(TOOL_TABS.map((t) => t.id)).toContain('hashes');
  });
  it('reads the attachment filename and falls back', () => {
    expect(filenameFrom('attachment; filename="cat-clean.png"; filename*=UTF-8\'\'cat-clean.png', 'x')).toBe('cat-clean.png');
    expect(filenameFrom(null, 'fallback.bin')).toBe('fallback.bin');
  });
  it('counts zero-width characters', () => {
    expect(countZeroWidth('plain text')).toBe(0);
    expect(countZeroWidth('a​‌‍⁠b')).toBe(4);
  });
});
