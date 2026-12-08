import { DecimalPipe } from '@angular/common';
import { Component, computed, input, signal } from '@angular/core';
import { JpegResult, JpegTable, ProfileResult, SpectrumResult } from '../../core/models';
import { bytes } from '../../shared/format';

const W = 640;
const H = 150;
const PAD = { l: 34, r: 8, t: 8, b: 22 };
export const HIGH_ENTROPY = 7.2;

/** SVG polyline points for a 0..8 bits/byte series across the plot area. */
export function entropyPath(values: number[], width = W, height = H): string {
  if (!values.length) return '';
  const iw = width - PAD.l - PAD.r;
  const ih = height - PAD.t - PAD.b;
  const step = values.length > 1 ? iw / (values.length - 1) : 0;
  return values.map((v, i) => `${(PAD.l + i * step).toFixed(1)},${(PAD.t + ih - (Math.min(Math.max(v, 0), 8) / 8) * ih).toFixed(1)}`).join(' ');
}

export function hex(n: number): string { return '0x' + n.toString(16).padStart(6, '0'); }

const TAG_LABEL: Record<string, string> = {
  pem: 'Key / certificate', url: 'URL', email: 'E-mail', ip: 'IP address', keyword: 'Keyword', base64: 'Base64-like',
};

@Component({
  selector: 'app-profile-result',
  imports: [DecimalPipe],
  template: `
    @let p = result();
    <div class="panel">
      <div class="panel-header"><div><h2>{{ p.type.label }}</h2>
        <div class="muted small">{{ p.filename || 'file' }} · {{ bytes(p.size) }} · <span class="mono">{{ p.type.mime }}</span></div></div>
        <span class="badge" [class]="p.extension_mismatch ? 'danger' : 'ok'" data-testid="type-badge">
          {{ p.extension_mismatch ? 'extension mismatch' : 'type consistent' }}</span></div>
      @for (n of p.notes; track n) { <div class="alert warn small note">{{ n }}</div> }
      @for (m of p.hashset_matches ?? []; track m.hashset_id) {
        <div class="alert small note" [class]="m.category === 'KNOWN_GOOD' ? 'ok' : 'danger'" data-testid="hashset-match">
          Listed in hash set <strong>{{ m.hashset }}</strong> ({{ catLabel(m.category) }}){{ m.label ? ': ' + m.label : '' }}</div>
      }
      <p class="mono small wrap">SHA-256 {{ p.sha256 }}</p>
      <div class="row stats">
        <span>Entropy <strong>{{ p.entropy | number:'1.2-2' }}</strong> bits/byte</span>
        <span>Printable <strong>{{ p.printable_ratio * 100 | number:'1.0-1' }} %</strong></span>
        <span>Zero bytes <strong>{{ p.null_ratio * 100 | number:'1.0-1' }} %</strong></span>
        <span>Strings <strong>{{ p.strings.total | number }}</strong></span>
      </div>
      <p class="muted small">{{ p.entropy_reading }}</p>
    </div>

    <div class="panel">
      <h3>Entropy across the file</h3>
      <p class="muted small">Each point is one {{ bytes(p.block_size) }} block. The dashed line at {{ high }} bits/byte
        marks compressed or encrypted data; a high plateau inside an otherwise low file is worth carving.</p>
      <div class="chart" (mouseleave)="hover.set(null)">
        <svg [attr.viewBox]="'0 0 ' + w + ' ' + h" role="img" aria-label="Entropy per block, 0 to 8 bits per byte"
             (mousemove)="move($event)">
          @for (g of [0, 2, 4, 6, 8]; track g) {
            <line class="grid" [attr.x1]="pad.l" [attr.x2]="w - pad.r" [attr.y1]="y(g)" [attr.y2]="y(g)" />
            <text class="axis" [attr.x]="pad.l - 6" [attr.y]="y(g) + 4" text-anchor="end">{{ g }}</text>
          }
          <line class="threshold" [attr.x1]="pad.l" [attr.x2]="w - pad.r" [attr.y1]="y(high)" [attr.y2]="y(high)" />
          <polyline class="series" [attr.points]="path()" />
          <text class="axis" [attr.x]="pad.l" [attr.y]="h - 6">0</text>
          <text class="axis" [attr.x]="w - pad.r" [attr.y]="h - 6" text-anchor="end">{{ bytes(p.size) }}</text>
          @if (hover(); as hv) {
            <line class="cross" [attr.x1]="hv.x" [attr.x2]="hv.x" [attr.y1]="pad.t" [attr.y2]="h - pad.b" />
            <circle class="dot" [attr.cx]="hv.x" [attr.cy]="y(hv.v)" r="4" />
          }
        </svg>
        @if (hover(); as hv) {
          <div class="tip" [style.left.%]="hv.x / w * 100">
            <span class="mono">{{ hex(hv.offset) }}</span> · <strong>{{ hv.v | number:'1.2-2' }}</strong> bits/byte</div>
        }
      </div>
      <div class="grid-2 top">
        <div><h4>High-entropy regions</h4>
          @if (p.high_entropy_regions.length) {
            <table class="data small"><thead><tr><th>Offset</th><th>Length</th></tr></thead><tbody>
              @for (r of p.high_entropy_regions; track r.offset) { <tr><td class="mono">{{ hex(r.offset) }}</td><td>{{ bytes(r.length) }}</td></tr> }
            </tbody></table>
          } @else { <p class="muted small">None.</p> }</div>
        <div><h4>Low-entropy regions (padding)</h4>
          @if (p.low_entropy_regions.length) {
            <table class="data small"><thead><tr><th>Offset</th><th>Length</th></tr></thead><tbody>
              @for (r of p.low_entropy_regions; track r.offset) { <tr><td class="mono">{{ hex(r.offset) }}</td><td>{{ bytes(r.length) }}</td></tr> }
            </tbody></table>
          } @else { <p class="muted small">None.</p> }</div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-header"><div><h3>Strings</h3>
        <div class="muted small">Printable runs of 6+ characters (ASCII and UTF-16).
          @if (p.strings.truncated) { Showing the first {{ p.strings.strings.length }} of {{ p.strings.total | number }}. }</div></div>
        <div class="seg" role="tablist" aria-label="Strings filter">
          <button role="tab" [class.on]="onlyTagged()" [attr.aria-selected]="onlyTagged()" (click)="onlyTagged.set(true)">
            Notable <span class="count">{{ p.strings.interesting.length }}</span></button>
          <button role="tab" [class.on]="!onlyTagged()" [attr.aria-selected]="!onlyTagged()" (click)="onlyTagged.set(false)">
            All <span class="count">{{ p.strings.strings.length }}</span></button>
        </div></div>
      <input type="search" placeholder="Filter strings" [value]="filter()" (input)="filter.set($any($event.target).value)"
             aria-label="Filter strings" />
      @if (shown().length) {
        <div class="scroll strings"><table class="data" data-testid="strings-table">
          <thead><tr><th>Offset</th><th>Kind</th><th>Text</th></tr></thead><tbody>
            @for (s of shown(); track s.offset + s.encoding) {
              <tr><td class="mono">{{ hex(s.offset) }}</td>
                <td>@if (s.tag) { <span class="badge warn">{{ tagLabel(s.tag) }}</span> } @else { <span class="muted small">{{ s.encoding }}</span> }</td>
                <td class="mono wrap">{{ s.text }}@if (s.length > s.text.length) { <span class="muted">…</span> }</td></tr>
            }
          </tbody></table></div>
      } @else { <p class="muted small top">No {{ onlyTagged() ? 'notable ' : '' }}strings{{ filter() ? ' match the filter' : '' }}.</p> }
      <p class="muted small">Strings are shown as text only; links are not clickable and nothing is opened.</p>
    </div>
  `,
  styles: `
    .note { margin-top: 8px; }
    .stats { gap: 18px; margin: 8px 0; color: var(--text-1); strong { color: var(--text-0); } }
    .wrap { word-break: break-all; }
    .top { margin-top: 12px; }
    h4 { margin: 0 0 6px; font-size: 13px; }
    .chart { position: relative; }
    svg { width: 100%; height: auto; display: block; }
    .grid { stroke: var(--line); stroke-width: 1; }
    .axis { fill: var(--text-2); font-size: 11px; }
    .threshold { stroke: var(--text-2); stroke-dasharray: 4 4; stroke-width: 1; }
    .series { fill: none; stroke: var(--accent); stroke-width: 2; stroke-linejoin: round; }
    .cross { stroke: var(--text-2); stroke-width: 1; }
    .dot { fill: var(--accent); stroke: var(--bg-1); stroke-width: 2; }
    .tip { position: absolute; top: 0; transform: translateX(-50%); background: var(--bg-1); border: 1px solid var(--line);
      border-radius: 6px; padding: 3px 8px; font-size: 12px; pointer-events: none; white-space: nowrap; box-shadow: var(--shadow-pop); }
    input[type=search] { margin: 10px 0 6px; width: 100%; }
    .strings { max-height: 420px; overflow-y: auto; }
  `,
})
export class ProfileResultView {
  readonly result = input.required<ProfileResult>();
  readonly bytes = bytes;
  readonly hex = hex;
  readonly high = HIGH_ENTROPY;
  readonly w = W;
  readonly h = H;
  readonly pad = PAD;
  readonly onlyTagged = signal(true);
  readonly filter = signal('');
  readonly hover = signal<{ x: number; v: number; offset: number } | null>(null);
  readonly path = computed(() => entropyPath(this.result().block_entropy));
  readonly shown = computed(() => {
    const s = this.result().strings;
    const q = this.filter().trim().toLowerCase();
    const list = this.onlyTagged() ? s.interesting : s.strings;
    return q ? list.filter((x) => x.text.toLowerCase().includes(q)) : list;
  });

  y(v: number): number { return PAD.t + (H - PAD.t - PAD.b) * (1 - v / 8); }
  tagLabel(t: string): string { return TAG_LABEL[t] ?? t; }
  catLabel(c: string): string { return c === 'KNOWN_BAD' ? 'known bad' : c === 'KNOWN_GOOD' ? 'known good' : 'watch list'; }

  move(e: MouseEvent): void {
    const vals = this.result().block_entropy;
    const svg = e.currentTarget as SVGSVGElement;
    const rect = svg.getBoundingClientRect();
    if (!vals.length || !rect.width) return;
    const x = ((e.clientX - rect.left) / rect.width) * W;
    const iw = W - PAD.l - PAD.r;
    const i = Math.round(((x - PAD.l) / iw) * (vals.length - 1));
    if (i < 0 || i >= vals.length) { this.hover.set(null); return; }
    const step = vals.length > 1 ? iw / (vals.length - 1) : 0;
    this.hover.set({ x: PAD.l + i * step, v: vals[i], offset: i * this.result().block_size });
  }
}

@Component({
  selector: 'app-jpeg-result',
  imports: [DecimalPipe],
  template: `
    @let j = result();
    <div class="panel">
      <div class="panel-header"><div><h2>Estimated quality {{ j.estimated_quality ?? '?' }}{{ j.quality_exact ? '' : ' (approx.)' }}</h2>
        <div class="muted small">{{ j.frame.process }} · {{ j.frame.width }}×{{ j.frame.height }} · {{ j.subsampling }}
          · {{ j.frame.components.length }} component{{ j.frame.components.length === 1 ? '' : 's' }}
          @if (j.restart_interval) { · restart every {{ j.restart_interval }} MCUs }</div></div>
        <span class="badge" [class]="j.quality_exact ? 'ok' : 'warn'" data-testid="jpeg-tables">
          {{ j.quality_exact ? 'libjpeg tables' : 'custom tables' }}</span></div>
      @for (n of j.notes; track n) { <div class="alert info small note">{{ n }}</div> }
    </div>
    <div class="tables">
      @for (t of j.tables; track t.id) {
        <div class="panel">
          <h3>Table {{ t.id }} · {{ t.kind }}</h3>
          <p class="muted small">Closest quality {{ t.quality }} · {{ t.standard ? 'exact match' : 'mean difference ' + (t.mean_abs_diff | number:'1.1-2') }}
            · {{ t.precision_bits }}-bit</p>
          <div class="q" role="table" [attr.aria-label]="'Quantization table ' + t.id">
            @for (v of t.values; track $index) {
              <span role="cell" [style.background]="shade(t, v)" [title]="'Value ' + v">{{ v }}</span>
            }
          </div>
          <p class="muted small">Larger values discard more detail. Top-left is the lowest frequency.</p>
        </div>
      }
    </div>
    <div class="panel">
      <h3>Segments</h3>
      @if (j.segments.length) {
        <table class="data small"><thead><tr><th>Marker</th><th>Content</th><th>Offset</th><th>Size</th></tr></thead><tbody>
          @for (s of j.segments; track s.offset) {
            <tr><td class="mono">{{ s.marker }}</td><td>{{ s.label }}</td><td class="mono">{{ hex(s.offset) }}</td><td>{{ bytes(s.length) }}</td></tr>
          }
        </tbody></table>
      } @else { <p class="muted small">No application or comment segments.</p> }
      @for (c of j.comments; track $index) { <p class="small">Comment: <span class="mono wrap">{{ c }}</span></p> }
    </div>
  `,
  styles: `
    .note { margin-top: 8px; }
    .tables { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: var(--gap); }
    .q { display: grid; grid-template-columns: repeat(8, 1fr); gap: 2px; font-family: var(--font-mono); font-size: 11px; }
    .q span { text-align: center; padding: 4px 0; border-radius: 3px; color: var(--text-0); }
    .wrap { word-break: break-all; }
  `,
})
export class JpegResultView {
  readonly result = input.required<JpegResult>();
  readonly bytes = bytes;
  readonly hex = hex;
  /** One-hue ramp: stronger accent tint for larger (coarser) quantization steps. */
  shade(t: JpegTable, v: number): string {
    const max = Math.max(...t.values, 1);
    return `color-mix(in srgb, var(--accent) ${Math.round(8 + 52 * (v / max))}%, transparent)`;
  }
}

@Component({
  selector: 'app-spectrum-result',
  imports: [DecimalPipe],
  template: `
    @let s = result();
    <div class="panel">
      <div class="panel-header"><div><h2>Spectrogram</h2>
        <div class="muted small">{{ s.duration_s | number:'1.1-2' }} s · {{ s.sample_rate | number }} Hz · {{ s.channels }} ch ·
          {{ s.bits_per_sample }}-bit · FFT {{ s.fft_size }}</div></div></div>
      @for (n of s.notes; track n) { <div class="alert warn small note">{{ n }}</div> }
      @for (n of s.warnings; track n) { <div class="alert info small note">{{ n }}</div> }
      <div class="spec">
        <div class="yaxis muted small"><span>{{ khz(s.max_frequency_hz) }}</span><span>{{ khz(s.max_frequency_hz / 2) }}</span><span>0 kHz</span></div>
        <img [src]="s.image" alt="Spectrogram: time left to right, frequency bottom to top, brighter is louder" data-testid="spectrogram" />
      </div>
      <div class="xaxis muted small"><span>0 s</span><span>{{ s.duration_s | number:'1.1-1' }} s</span></div>
      <p class="muted small">Brighter is louder (90 dB range). Shapes, text or steady lines that are not part of the sound,
        especially high up, can be hidden content. {{ s.coverage < 1 ? 'Long recordings are sampled: about ' + (s.coverage * 100 | number:'1.0-0') + ' % of the audio was analysed.' : '' }}</p>
    </div>
    <div class="panel">
      <h3>Levels</h3>
      <div class="row stats">
        <span>Peak <strong>{{ s.peak_dbfs ?? '-∞' }} dBFS</strong></span>
        <span>RMS <strong>{{ s.rms_dbfs ?? '-∞' }} dBFS</strong></span>
        <span>DC offset <strong>{{ s.dc_offset | number:'1.4-4' }}</strong></span>
      </div>
      <h3 class="top">Energy by band</h3>
      <table class="data small"><thead><tr><th>Band</th><th>Share of energy</th><th></th></tr></thead><tbody>
        @for (b of s.bands; track b.from_hz) {
          <tr><td>{{ b.label }}</td><td class="mono">{{ b.share * 100 | number:'1.1-2' }} %</td>
            <td class="barcell"><span class="bar" [style.width.%]="b.share * 100"></span></td></tr>
        }
      </tbody></table>
    </div>
  `,
  styles: `
    .note { margin-top: 8px; }
    .spec { display: grid; grid-template-columns: auto 1fr; gap: 6px; margin-top: 10px; }
    .spec img { width: 100%; height: 300px; object-fit: fill; image-rendering: auto; border-radius: 6px; background: #000; display: block; }
    .yaxis { display: flex; flex-direction: column; justify-content: space-between; text-align: right; }
    .xaxis { display: flex; justify-content: space-between; margin-left: 52px; }
    .stats { gap: 18px; color: var(--text-1); strong { color: var(--text-0); } }
    .top { margin-top: 14px; }
    .barcell { width: 40%; }
    .bar { display: block; height: 8px; border-radius: 0 4px 4px 0; background: var(--accent); min-width: 2px; }
  `,
})
export class SpectrumResultView {
  readonly result = input.required<SpectrumResult>();
  khz(hz: number): string { return `${(hz / 1000).toFixed(hz >= 10000 ? 0 : 1)} kHz`; }
}
