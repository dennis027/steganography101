import { changeBuckets, envelope, parseWav } from './wav';

function wav(samples: number[], channels = 1, bits = 16, rate = 8000): ArrayBuffer {
  const width = bits / 8;
  const data = samples.length * width;
  const buf = new ArrayBuffer(44 + data);
  const v = new DataView(buf);
  const str = (o: number, s: string) => [...s].forEach((ch, i) => v.setUint8(o + i, ch.charCodeAt(0)));
  str(0, 'RIFF'); v.setUint32(4, 36 + data, true); str(8, 'WAVE');
  str(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, channels, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * channels * width, true);
  v.setUint16(32, channels * width, true); v.setUint16(34, bits, true);
  str(36, 'data'); v.setUint32(40, data, true);
  samples.forEach((s, i) => {
    const o = 44 + i * width;
    if (bits === 8) v.setUint8(o, s + 128);
    else if (bits === 16) v.setInt16(o, s, true);
    else { v.setUint8(o, s & 0xff); v.setUint8(o + 1, (s >> 8) & 0xff); v.setUint8(o + 2, (s >> 16) & 0xff); }
  });
  return buf;
}

describe('wav helpers', () => {
  it('parses 8/16/24-bit PCM with sign handling', () => {
    expect(Array.from(parseWav(wav([-128, 0, 127], 1, 8)).samples)).toEqual([-128, 0, 127]);
    expect(Array.from(parseWav(wav([-32768, -1, 32767], 1, 16)).samples)).toEqual([-32768, -1, 32767]);
    const p = parseWav(wav([-8388608, -1, 8388607, 5], 2, 24));
    expect(Array.from(p.samples)).toEqual([-8388608, -1, 8388607, 5]);
    expect(p.frames).toBe(2);
    expect(p.channels).toBe(2);
  });

  it('rejects non-WAV and float data', () => {
    expect(() => parseWav(new ArrayBuffer(4))).toThrow();
    const f = wav([0, 0]);
    new DataView(f).setUint16(20, 3, true);
    expect(() => parseWav(f)).toThrow(/PCM/);
  });

  it('computes envelopes and change buckets', () => {
    const a = parseWav(wav([0, 16384, -16384, 0, 0, 0, 0, 0]));
    const env = envelope(a, 2);
    expect(env[0]).toBeCloseTo(-0.5);
    expect(env[1]).toBeCloseTo(0.5);
    const b = parseWav(wav([1, 16384, -16384, 0, 0, 0, 1, 1]));
    expect(Array.from(changeBuckets(a, b, 4))).toEqual([1, 0, 0, 2]);
  });
});
