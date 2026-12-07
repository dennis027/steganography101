import { AlgorithmRun, RunStatus } from '../../core/models';

export const STATUS_LABELS: Record<RunStatus, string> = {
  ok: 'Verified',
  does_not_fit: 'Does not fit',
  requires_password: 'Needs password',
  failed: 'Failed',
};

/** Bar length as a percentage of the largest value in the run (0 when there is nothing to compare). */
export function barPct(value: number, all: number[]): number {
  const max = Math.max(0, ...all);
  return max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
}

/** Id of the run with the highest metric among verified runs; null if none. */
export function bestOf(runs: AlgorithmRun[], metric: (r: AlgorithmRun) => number | null): string | null {
  let best: AlgorithmRun | null = null;
  for (const r of runs) {
    const v = metric(r);
    if (r.status !== 'ok' || v === null) continue;
    if (!best || v > (metric(best) ?? -Infinity)) best = r;
  }
  return best?.algorithm ?? null;
}
