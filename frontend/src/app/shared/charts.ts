import { Component, computed, input, signal } from '@angular/core';

/** Small, dependency-free SVG charts for analysis results.
 *  One series each (so no legend: the panel title names it), recessive axes,
 *  a hover read-out, and a data table available alongside in the page. */

const W = 400;
const H = 190;
const M = { l: 42, r: 20, t: 10, b: 26 };
const PW = W - M.l - M.r;
const PH = H - M.t - M.b;

export function niceTicks(max: number, n = 4): number[] {
  if (max <= 0) return [0];
  const raw = max / n;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((s) => s * mag).find((s) => raw <= s) ?? raw;
  const out: number[] = [];
  for (let v = 0; v <= max + 1e-9; v += step) out.push(+v.toFixed(10));
  if (out[out.length - 1] < max) out.push(+(out[out.length - 1] + step).toFixed(10)); // axis covers the data
  return out;
}

export function compact(n: number): string {
  if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + 'M';
  if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + 'k';
  return String(n);
}

/** p-value against fraction of the carrier analysed, with a threshold reference line. */
@Component({
  selector: 'app-line-chart',
  template: `
    <svg [attr.viewBox]="'0 0 ' + W + ' ' + H" class="chart" role="img" [attr.aria-label]="label()"
         (pointermove)="move($event)" (pointerleave)="hover.set(null)">
      @for (t of yTicks; track t) {
        <line [attr.x1]="M.l" [attr.x2]="W - M.r" [attr.y1]="y(t)" [attr.y2]="y(t)" class="grid" />
        <text [attr.x]="M.l - 6" [attr.y]="y(t) + 4" class="tick" text-anchor="end">{{ t }}</text>
      }
      @for (t of xTicks; track t) {
        <text [attr.x]="x(t)" [attr.y]="H - 8" class="tick" text-anchor="middle">{{ t * 100 }}%</text>
      }
      @if (threshold() !== null) {
        <line [attr.x1]="M.l" [attr.x2]="W - M.r" [attr.y1]="y(threshold()!)" [attr.y2]="y(threshold()!)" class="ref" />
        <text [attr.x]="M.l + 6" [attr.y]="y(threshold()!) + 14" class="tick">{{ thresholdLabel() }}</text>
      }
      <path [attr.d]="path()" class="series" />
      @if (hover(); as h) {
        <line [attr.x1]="x(h[0])" [attr.x2]="x(h[0])" [attr.y1]="M.t" [attr.y2]="H - M.b" class="cross" />
        <circle [attr.cx]="x(h[0])" [attr.cy]="y(h[1])" r="4" class="dot" />
      }
    </svg>
    <div class="readout small mono" aria-live="polite">
      @if (hover(); as h) { {{ xLabel() }} {{ (h[0] * 100).toFixed(0) }}% · {{ yLabel() }} {{ h[1].toFixed(4) }} }
      @else { <span class="muted">Hover the chart for values</span> }
    </div>
  `,
  styles: [chartStyles()],
})
export class LineChart {
  readonly points = input.required<[number, number][]>();
  readonly label = input('');
  readonly xLabel = input('x');
  readonly yLabel = input('y');
  readonly threshold = input<number | null>(null);
  readonly thresholdLabel = input('');
  protected readonly W = W;
  protected readonly H = H;
  protected readonly M = M;
  protected readonly yTicks = [0, 0.25, 0.5, 0.75, 1];
  protected readonly xTicks = [0, 0.25, 0.5, 0.75, 1];
  protected readonly hover = signal<[number, number] | null>(null);
  protected readonly path = computed(() =>
    this.points().map(([a, b], i) => `${i ? 'L' : 'M'}${this.x(a).toFixed(1)},${this.y(b).toFixed(1)}`).join(''));

  protected x(v: number): number { return M.l + v * PW; }
  protected y(v: number): number { return M.t + (1 - v) * PH; }

  protected move(e: PointerEvent): void {
    const svg = e.currentTarget as SVGSVGElement;
    const r = svg.getBoundingClientRect();
    const fx = ((e.clientX - r.left) / r.width * W - M.l) / PW;
    const pts = this.points();
    if (!pts.length) return;
    let best = pts[0];
    for (const p of pts) if (Math.abs(p[0] - fx) < Math.abs(best[0] - fx)) best = p;
    this.hover.set(best);
  }
}

/** Value histogram; even/odd bins are shaded differently so pair (2k, 2k+1) equalisation is visible. */
@Component({
  selector: 'app-histogram-chart',
  template: `
    <svg [attr.viewBox]="'0 0 ' + W + ' ' + H" class="chart" role="img" [attr.aria-label]="label()"
         (pointermove)="move($event)" (pointerleave)="hover.set(null)">
      @for (t of yTicks(); track t) {
        <line [attr.x1]="M.l" [attr.x2]="W - M.r" [attr.y1]="y(t)" [attr.y2]="y(t)" class="grid" />
        <text [attr.x]="M.l - 6" [attr.y]="y(t) + 4" class="tick" text-anchor="end">{{ compact(t) }}</text>
      }
      @for (t of xTicks(); track t) {
        <text [attr.x]="x(t) + bw() / 2" [attr.y]="H - 8" class="tick" text-anchor="middle">{{ start() + t }}</text>
      }
      @for (b of bars(); track b.i) {
        <rect [attr.x]="b.x" [attr.y]="b.y" [attr.width]="b.w" [attr.height]="b.h"
              [class.odd]="(start() + b.i) % 2 !== 0" class="bar" />
      }
      @if (hover() !== null) {
        <rect [attr.x]="x(hover()!)" [attr.y]="M.t" [attr.width]="bw()" [attr.height]="PH" class="hl" />
      }
    </svg>
    <div class="readout small mono" aria-live="polite">
      @if (hover() !== null) { value {{ start() + hover()! }} · count {{ counts()[hover()!] }} }
      @else { <span class="muted">Hover a bar for its count · light bars are odd values</span> }
    </div>
  `,
  styles: [chartStyles()],
})
export class HistogramChart {
  readonly counts = input.required<number[]>();
  readonly start = input(0);
  readonly label = input('');
  protected readonly W = W;
  protected readonly H = H;
  protected readonly M = M;
  protected readonly PH = PH;
  protected readonly compact = compact;
  protected readonly hover = signal<number | null>(null);
  /** Trim empty tails so the populated range fills the plot. */
  private readonly range = computed(() => {
    const c = this.counts();
    let a = 0;
    let b = c.length - 1;
    while (a < b && c[a] === 0) a++;
    while (b > a && c[b] === 0) b--;
    return [a, b] as const;
  });
  protected readonly max = computed(() => Math.max(1, ...this.counts()));
  protected readonly yTicks = computed(() => niceTicks(this.max()));
  protected readonly bw = computed(() => PW / (this.range()[1] - this.range()[0] + 1));
  protected readonly xTicks = computed(() => {
    const [a, b] = this.range();
    const step = Math.max(1, Math.ceil((b - a + 1) / 6));
    const out: number[] = [];
    for (let i = a; i <= b; i += step) out.push(i);
    return out;
  });
  protected readonly bars = computed(() => {
    const [a, b] = this.range();
    const c = this.counts();
    const w = this.bw();
    const gap = w > 4 ? 1 : 0;
    const out: { i: number; x: number; y: number; w: number; h: number }[] = [];
    for (let i = a; i <= b; i++) {
      const h = (c[i] / this.yMax()) * PH;
      out.push({ i, x: this.x(i) + gap / 2, y: M.t + PH - h, w: Math.max(0.5, w - gap), h });
    }
    return out;
  });
  private readonly yMax = computed(() => this.yTicks().at(-1) || this.max());

  protected x(i: number): number { return M.l + (i - this.range()[0]) * this.bw(); }
  protected y(v: number): number { return M.t + PH - (v / this.yMax()) * PH; }

  protected move(e: PointerEvent): void {
    const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width * W;
    const [a, b] = this.range();
    const i = a + Math.floor((px - M.l) / this.bw());
    this.hover.set(i >= a && i <= b ? i : null);
  }
}

function chartStyles(): string {
  return `
    :host { display: block; }
    .chart { width: 100%; height: auto; display: block; touch-action: none; }
    .grid { stroke: var(--line); stroke-width: 1; }
    .tick { fill: var(--text-2); font: 11px var(--font-mono); }
    .series { fill: none; stroke: var(--accent); stroke-width: 2; stroke-linejoin: round; }
    .ref { stroke: var(--text-2); stroke-dasharray: 4 4; stroke-width: 1; }
    .cross { stroke: var(--text-2); stroke-width: 1; }
    .dot { fill: var(--accent); stroke: var(--bg-1); stroke-width: 2; }
    .bar { fill: var(--accent); }
    .bar.odd { fill: color-mix(in srgb, var(--accent) 45%, var(--bg-1)); }
    .hl { fill: var(--text-0); fill-opacity: .07; }
    .readout { min-height: 18px; margin-top: 4px; color: var(--text-1); }
  `;
}
