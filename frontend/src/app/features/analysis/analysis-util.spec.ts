import { pct, sniffMedia, VERDICT_UI } from './analysis-util';

const bytes = (s: string | number[]) =>
  new Uint8Array(typeof s === 'string' ? [...s].map((c) => c.charCodeAt(0)) : s);

describe('analysis utilities', () => {
  it('sniffs WAV and images by content', () => {
    expect(sniffMedia(bytes('RIFF\0\0\0\0WAVEfmt '))).toBe('audio');
    expect(sniffMedia(bytes([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))).toBe('image');
    expect(sniffMedia(bytes('RIFF\0\0\0\0WEBPVP8 '))).toBe('image');
    expect(sniffMedia(bytes('%PDF-1.7'))).toBeNull();
  });

  it('labels every verdict in words, not colour alone', () => {
    for (const v of Object.values(VERDICT_UI)) expect(v.label.length).toBeGreaterThan(3);
    expect(VERDICT_UI.NO_EVIDENCE.summary).toContain('does not prove');
  });

  it('formats rates', () => {
    expect(pct(0.1234)).toBe('12.3 %');
    expect(pct(null)).toBe('–');
  });
});
