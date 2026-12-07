import { Verdict } from '../../core/models';

/** Content sniffing for routing the upload; the server re-checks and is authoritative. */
export function sniffMedia(head: Uint8Array): 'image' | 'audio' | null {
  const ascii = (a: number, b: number) => String.fromCharCode(...head.slice(a, b));
  if (head.length >= 12 && ascii(0, 4) === 'RIFF' && ascii(8, 12) === 'WAVE') return 'audio';
  const sigs: number[][] = [[0x89, 0x50, 0x4e, 0x47], [0xff, 0xd8, 0xff], [0x42, 0x4d], [0x47, 0x49, 0x46],
    [0x49, 0x49, 0x2a, 0x00], [0x4d, 0x4d, 0x00, 0x2a]];
  if (sigs.some((s) => s.every((b, i) => head[i] === b))) return 'image';
  if (head.length >= 12 && ascii(0, 4) === 'RIFF' && ascii(8, 12) === 'WEBP') return 'image';
  return null;
}

export interface VerdictUi { label: string; short: string; cls: 'ok' | 'info' | 'warn' | 'danger' | 'planned'; summary: string }

export const VERDICT_UI: Record<Verdict, VerdictUi> = {
  NO_EVIDENCE: { label: 'No evidence', short: 'None', cls: 'ok',
    summary: 'None of the applicable detectors found LSB-replacement artefacts. This does not prove the file is clean.' },
  WEAK: { label: 'Weak indication', short: 'Weak', cls: 'info',
    summary: 'A small estimated rate. Natural images and processing can produce this; treat it as a lead, not a finding.' },
  MODERATE: { label: 'Moderate indication', short: 'Moderate', cls: 'warn',
    summary: 'Independent detectors agree on a non-trivial LSB embedding rate.' },
  STRONG: { label: 'Strong indication', short: 'Strong', cls: 'danger',
    summary: 'Detectors agree on a substantial embedding rate, or a known container signature was found.' },
  INCONCLUSIVE: { label: 'Inconclusive', short: 'n/a', cls: 'planned',
    summary: 'The statistical tests do not apply to this content (for example loud, noisy audio), so no conclusion is drawn.' },
};

export function pct(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined ? '–' : (v * 100).toFixed(digits) + ' %';
}
