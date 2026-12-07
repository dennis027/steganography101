/** Minimal PCM WAV reader for display only (waveforms, change maps). The server does the real,
 *  strict parsing. The browser's decodeAudioData is not used because it resamples, which would
 *  hide exact sample changes. */
export interface ParsedWav {
  sampleRate: number;
  channels: number;
  bits: number;
  frames: number;
  samples: Int32Array; // interleaved, centred on 0 (8-bit is converted from offset binary)
}

export function parseWav(buf: ArrayBuffer): ParsedWav {
  const v = new DataView(buf);
  const tag = (o: number) => String.fromCharCode(v.getUint8(o), v.getUint8(o + 1), v.getUint8(o + 2), v.getUint8(o + 3));
  if (buf.byteLength < 12 || tag(0) !== 'RIFF' || tag(8) !== 'WAVE') throw new Error('Not a RIFF/WAVE file');
  let pos = 12;
  let fmt: { channels: number; rate: number; bits: number; format: number } | null = null;
  while (pos + 8 <= buf.byteLength) {
    const id = tag(pos);
    const size = v.getUint32(pos + 4, true);
    const body = pos + 8;
    if (id === 'fmt ') {
      fmt = { format: v.getUint16(body, true), channels: v.getUint16(body + 2, true),
              rate: v.getUint32(body + 4, true), bits: v.getUint16(body + 14, true) };
    } else if (id === 'data') {
      if (!fmt) throw new Error('data before fmt');
      if (fmt.format !== 1 && fmt.format !== 0xfffe) throw new Error('Not integer PCM');
      const width = fmt.bits / 8;
      if (![1, 2, 3, 4].includes(width) || fmt.channels < 1) throw new Error('Unsupported format');
      const len = Math.min(size, buf.byteLength - body);
      const n = Math.floor(len / width);
      const out = new Int32Array(n - (n % fmt.channels));
      for (let i = 0; i < out.length; i++) {
        const o = body + i * width;
        if (width === 1) out[i] = v.getUint8(o) - 128;
        else if (width === 2) out[i] = v.getInt16(o, true);
        else if (width === 3) out[i] = ((v.getUint8(o) | (v.getUint8(o + 1) << 8) | (v.getUint8(o + 2) << 16)) << 8) >> 8;
        else out[i] = v.getInt32(o, true);
      }
      return { sampleRate: fmt.rate, channels: fmt.channels, bits: fmt.bits, frames: out.length / fmt.channels, samples: out };
    }
    pos = body + size + (size & 1);
  }
  throw new Error('No data chunk');
}

/** Peak envelope per column: [min, max] normalised to −1…1, all channels mixed. */
export function envelope(w: ParsedWav, columns: number): Float32Array {
  const out = new Float32Array(columns * 2);
  const full = 2 ** (w.bits - 1);
  const per = Math.max(1, Math.ceil(w.frames / columns));
  for (let c = 0; c < columns; c++) {
    let lo = 0, hi = 0;
    const start = c * per * w.channels, end = Math.min(w.samples.length, (c + 1) * per * w.channels);
    for (let i = start; i < end; i++) {
      const s = w.samples[i];
      if (s < lo) lo = s;
      if (s > hi) hi = s;
    }
    out[2 * c] = lo / full;
    out[2 * c + 1] = hi / full;
  }
  return out;
}

/** Number of changed samples in each of ``buckets`` equal time slices. */
export function changeBuckets(a: ParsedWav, b: ParsedWav, buckets: number): Uint32Array {
  const out = new Uint32Array(buckets);
  const n = Math.min(a.samples.length, b.samples.length);
  if (!n) return out;
  for (let i = 0; i < n; i++) {
    if (a.samples[i] !== b.samples[i]) out[Math.min(buckets - 1, Math.floor((i / n) * buckets))]++;
  }
  return out;
}
