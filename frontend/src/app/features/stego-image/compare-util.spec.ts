import { AlgorithmRun } from '../../core/models';
import { barPct, bestOf } from './compare-util';

const run = (algorithm: string, status: AlgorithmRun['status'], psnr: number | null, cap: number): AlgorithmRun => ({
  algorithm, name: algorithm, domain: 'spatial', keyed: false, status,
  capacity: { usable_bytes: cap } as AlgorithmRun['capacity'],
  quality: psnr === null ? null : ({ psnr_db: psnr } as AlgorithmRun['quality']),
  embed_ms: null, extract_ms: null, roundtrip_verified: status === 'ok', error_code: null, detectability: null,
});

describe('compare utilities', () => {
  it('scales bars to the maximum and clamps', () => {
    expect(barPct(50, [100, 50])).toBe(50);
    expect(barPct(5, [0, 0])).toBe(0);
    expect(barPct(-1, [10])).toBe(0);
  });

  it('picks the best verified run and ignores failed or skipped runs', () => {
    const runs = [run('a', 'ok', 50, 10), run('b', 'failed', 90, 99), run('c', 'ok', 60, 5), run('d', 'requires_password', null, 50)];
    expect(bestOf(runs, (r) => r.quality?.psnr_db ?? null)).toBe('c');
    expect(bestOf(runs, (r) => r.capacity.usable_bytes)).toBe('a');
    expect(bestOf([], () => 1)).toBeNull();
  });
});
