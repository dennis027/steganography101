import { DecimalPipe } from '@angular/common';
import { Component, ElementRef, afterRenderEffect, computed, inject, input, viewChild } from '@angular/core';
import { ThemeService } from '../core/theme.service';
import { ParsedWav, changeBuckets, envelope } from './wav';

const COLUMNS = 900;

/** Waveform envelope of a WAV file; with ``compareTo`` it adds a strip showing where samples changed. */
@Component({
  selector: 'app-waveform',
  template: `
    <figure class="wf" role="img" [attr.aria-label]="label()">
      <canvas #wave width="900" height="120" class="wave"></canvas>
      @if (compareTo()) {
        <canvas #strip width="900" height="14" class="strip"></canvas>
        <figcaption class="small muted">
          <span>Where samples changed: {{ changedTotal() | number }} of {{ total() }} values</span>
          <span class="axis">0 s</span><span class="axis end">{{ duration() }} s</span>
        </figcaption>
      } @else if (wav(); as w) {
        <figcaption class="small muted">{{ w.channels }} ch · {{ w.sampleRate }} Hz · {{ w.bits }}-bit · {{ duration() }} s</figcaption>
      }
    </figure>
  `,
  imports: [DecimalPipe],
  styles: `
    .wf { margin: 0; }
    canvas { display: block; width: 100%; background: var(--bg-0); border: 1px solid var(--line); }
    .wave { height: 120px; border-radius: var(--radius) var(--radius) 0 0; }
    .strip { height: 14px; border-top: 0; border-radius: 0 0 var(--radius) var(--radius); }
    figcaption { display: flex; gap: 10px; margin-top: 6px; }
    .axis { margin-left: auto; } .axis.end { margin-left: 0; }
  `,
})
export class Waveform {
  private readonly theme = inject(ThemeService);
  readonly wav = input<ParsedWav | null>(null);
  readonly compareTo = input<ParsedWav | null>(null);
  private readonly wave = viewChild<ElementRef<HTMLCanvasElement>>('wave');
  private readonly strip = viewChild<ElementRef<HTMLCanvasElement>>('strip');

  protected readonly buckets = computed(() => {
    const a = this.wav(), b = this.compareTo();
    return a && b ? changeBuckets(a, b, COLUMNS) : null;
  });
  protected readonly changedTotal = computed(() => {
    const b = this.buckets();
    let n = 0;
    if (b) for (const x of b) n += x;
    return n;
  });
  protected readonly total = computed(() => (this.wav()?.samples.length ?? 0).toLocaleString());
  protected readonly duration = computed(() => {
    const w = this.wav();
    return w ? (w.frames / w.sampleRate).toFixed(2) : '0';
  });
  protected readonly label = computed(() => {
    const w = this.wav();
    if (!w) return 'No audio loaded';
    const base = `Waveform, ${this.duration()} seconds, ${w.channels} channel(s)`;
    return this.buckets() ? `${base}; ${this.changedTotal()} sample values changed by embedding` : base;
  });

  constructor() {
    // Draw after the DOM is updated: setting a canvas size clears it.
    afterRenderEffect(() => {
      this.theme.theme(); // redraw when the theme changes: colours come from CSS variables
      const w = this.wav(), canvas = this.wave()?.nativeElement;
      if (!w || !canvas) return;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      const css = getComputedStyle(canvas);
      const env = envelope(w, COLUMNS);
      const h = canvas.height, mid = h / 2;
      ctx.clearRect(0, 0, COLUMNS, h);
      ctx.fillStyle = css.getPropertyValue('--line').trim() || '#263241';
      ctx.fillRect(0, mid, COLUMNS, 1);
      ctx.fillStyle = css.getPropertyValue('--accent').trim() || '#4cc2ff';
      for (let c = 0; c < COLUMNS; c++) {
        const top = mid - env[2 * c + 1] * mid, bottom = mid - env[2 * c] * mid;
        ctx.fillRect(c, top, 1, Math.max(1, bottom - top));
      }
    });
    afterRenderEffect(() => {
      this.theme.theme();
      const b = this.buckets(), canvas = this.strip()?.nativeElement;
      if (!b || !canvas) return;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      const max = Math.max(1, ...b);
      ctx.clearRect(0, 0, COLUMNS, canvas.height);
      ctx.fillStyle = getComputedStyle(canvas).getPropertyValue('--text-0').trim() || '#e8edf6';
      for (let c = 0; c < COLUMNS; c++) {
        if (!b[c]) { continue; }
        ctx.globalAlpha = 0.25 + 0.75 * (b[c] / max);
        ctx.fillRect(c, 0, 1, canvas.height);
      }
      ctx.globalAlpha = 1;
    });
  }
}
