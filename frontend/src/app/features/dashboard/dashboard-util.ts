import { DailyCount } from '../../core/models';

/** Chart series colours are theme tokens (styles.scss), each step validated with the dataviz validator
 *  against its own surface. Identity is never colour-only: the legend names both, the tooltip and table
 *  give numbers. */
export const SERIES = { completed: 'var(--series-a)', failed: 'var(--series-fail)' } as const;

export const KIND_LABEL: Record<string, string> = {
  CAPACITY: 'Capacity check', EMBED: 'Image embed', EXTRACT: 'Image extract', COMPARE: 'Algorithm comparison',
  BENCHMARK: 'Benchmark', ROBUSTNESS_TEST: 'Robustness matrix', ANALYZE_IMAGE: 'Image steganalysis',
  ANALYZE_AUDIO: 'Audio steganalysis', ML_CLASSIFY: 'ML classification', AUDIO_EMBED: 'Audio embed',
  AUDIO_EXTRACT: 'Audio extract', VIDEO_EMBED: 'Video embed', VIDEO_EXTRACT: 'Video extract',
  REPORT_RENDER: 'Report rendering', TEXT_EMBED: 'Text embed', TEXT_EXTRACT: 'Text extract', BATCH_SCAN: 'Batch scan',
};

/** Smallest "nice" axis maximum ≥ v (1, 2, 5 × 10^k), and its evenly spaced ticks. */
export function niceScale(v: number, maxTicks = 4): { max: number; ticks: number[] } {
  if (v <= 0) return { max: 1, ticks: [0, 1] };
  const raw = v / maxTicks;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const unit = Math.max(1, step);
  const max = Math.ceil(v / unit) * unit;
  const ticks: number[] = [];
  for (let t = 0; t <= max + 1e-9; t += unit) ticks.push(Math.round(t));
  return { max, ticks };
}

export interface DayBar { date: string; label: string; total: number; failed: number; completed: number;
  x: number; w: number; yCompleted: number; hCompleted: number; yFailed: number; hFailed: number }

/** Stacked daily bars: completed at the baseline, failed on top, a 2px surface gap between segments. */
export function dayBars(days: DailyCount[], width: number, height: number, yMax: number, gap = 2): DayBar[] {
  const slot = width / Math.max(1, days.length);
  const w = Math.max(4, Math.min(28, slot * 0.6));
  const scale = (n: number) => (n / yMax) * height;
  return days.map((d, i) => {
    const completed = d.count - d.failed;
    const hC = scale(completed);
    const hF = d.failed ? Math.max(2, scale(d.failed) - (completed ? gap : 0)) : 0;
    return {
      date: d.date, label: d.date.slice(5), total: d.count, failed: d.failed, completed,
      x: i * slot + (slot - w) / 2, w,
      yCompleted: height - hC, hCompleted: hC,
      yFailed: height - hC - (completed && d.failed ? gap : 0) - hF, hFailed: hF,
    };
  });
}

/** Path for a bar rounded only at its data end (top), square at the baseline. */
export function topRounded(x: number, y: number, w: number, h: number, r = 4): string {
  if (h <= 0) return '';
  const rr = Math.min(r, w / 2, h);
  return `M${x},${y + h}V${y + rr}Q${x},${y} ${x + rr},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h}Z`;
}

export function share(n: number, of: number): number {
  return of > 0 ? n / of : 0;
}
