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

describe('inspect results helpers', () => {
  it('maps entropy onto the plot area, clamped to 0..8', async () => {
    const { entropyPath, hex } = await import('./inspect-results');
    expect(entropyPath([])).toBe('');
    const pts = entropyPath([0, 8, 12]).split(' ').map((p) => p.split(',').map(Number));
    expect(pts.length).toBe(3);
    expect(pts[0][1]).toBeGreaterThan(pts[1][1]);
    expect(pts[2][1]).toBe(pts[1][1]);
    expect(hex(255)).toBe('0x0000ff');
  });
});
