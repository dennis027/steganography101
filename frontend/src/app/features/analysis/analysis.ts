import { DecimalPipe } from '@angular/common';
import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { DomSanitizer, SafeUrl } from '@angular/platform-browser';
import { RouterLink } from '@angular/router';
import { Subscription, switchMap, takeWhile, timer } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { AnalysisReport, ChannelAnalysis, Operation, Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { HistogramChart, LineChart } from '../../shared/charts';
import { Dropzone } from '../../shared/dropzone';
import { ProblemAlert } from '../../shared/problem-alert';
import { VERDICT_UI, pct, sniffMedia } from './analysis-util';

const POLL_MS = 800;
const POLL_LIMIT = 225; // ≈3 minutes

@Component({
  selector: 'app-analysis',
  imports: [DecimalPipe, RouterLink, Dropzone, ProblemAlert, LineChart, HistogramChart],
  template: `
    <div class="panel-header"><div><h1>Steganalysis</h1>
      <div class="muted">Statistical tests for LSB-replacement steganography in images and WAV audio. Results are graded
        indications with stated limits, never proof. No extraction is attempted and no password is needed.</div></div></div>

    <div class="grid-side">
      <section class="stack">
        <div class="panel">
          <h3>Suspect file</h3>
          <app-dropzone label="Drop an image or WAV file" accept="image/png,image/bmp,image/tiff,image/jpeg,image/webp,image/gif,.wav,audio/wav"
                        hint="PNG, BMP, TIFF, GIF, WAV (JPEG/WEBP accepted with a warning)" [maxBytes]="200 * 1024 * 1024"
                        (fileChange)="pick($event)" />
          @if (media()) { <p class="muted small">Detected as <strong>{{ media() }}</strong> by content.</p> }
          <button class="btn primary wide" (click)="run()" [disabled]="!file() || !media() || busy()">
            {{ busy() ? statusText() : 'Analyse' }}</button>
          @if (busy()) { <div class="progress" role="progressbar" [attr.aria-valuenow]="op()?.progress ?? 0"><span [style.width.%]="op()?.progress ?? 5"></span></div> }
          @if (problem(); as p) { <div class="top"><app-problem [problem]="p" /></div> }
        </div>
        <div class="panel small">
          <h3>Detectors</h3>
          <dl class="kv det">
            <dt>Chi-square</dt><dd>Westfeld &amp; Pfitzmann: equalised (2k, 2k+1) value pairs</dd>
            <dt>RS</dt><dd>Fridrich, Goljan &amp; Du: regular/singular group balance</dd>
            <dt>SPA</dt><dd>Dumitrescu, Wu &amp; Wang: sample-pair trace sets</dd>
          </dl>
          <p class="muted">Blind to ±1 matching, DCT/DWT embedding and very small payloads. See the comparison dashboard
            for how each Umbra algorithm scores.</p>
        </div>
      </section>

      <section class="stack">
        @if (report(); as r) {
          <div class="panel verdict" [class]="'v-' + ui().cls">
            <div class="panel-header">
              <div>
                <h2>{{ ui().label }}</h2>
                <div class="muted small">{{ r.file?.filename }} · {{ r.media }} · <span class="mono">{{ r.file?.sha256?.slice(0, 16) }}…</span></div>
              </div>
              <span class="badge" [class]="ui().cls" data-testid="verdict">{{ r.verdict.replace('_', ' ') }}</span>
            </div>
            <p>{{ ui().summary }}</p>
            <div class="grid-3">
              <div class="stat"><div class="label">Estimated rate</div>
                <div class="value">{{ pct(r.estimated_rate) }}</div><div class="sub">bits per value, ±≈5 pts</div></div>
              <div class="stat"><div class="label">RS · SPA</div>
                <div class="value small-value">{{ rates(r.overall) }}</div><div class="sub">all channels</div></div>
              <div class="stat"><div class="label">Chi-square p</div>
                <div class="value">{{ r.overall.chi_square.applicable ? (r.overall.chi_square.p_value | number:'1.3-3') : 'n/a' }}</div>
                <div class="sub">≈1 ⇒ pairs equalised</div></div>
            </div>
            @if (r.signature; as s) {
              <div class="alert danger top">Format signature: a valid Umbra container header ({{ s.algorithm }}). This is
                definitive for the presence of an Umbra marked payload, not for its content.</div>
            }
            <h3 class="top">Why</h3>
            <ul class="reasons">@for (x of r.reasons; track x) { <li>{{ x }}</li> }</ul>
            @for (w of r.warnings; track w) { <div class="alert warn small top">{{ w }}</div> }
            <div class="small top"><a [routerLink]="['/operations', op()?.id]">Operation record</a></div>
          </div>

          <div class="panel">
            <h3>Per-channel detectors</h3>
            <div class="scroll">
              <table class="data">
                <thead><tr><th>Channel</th><th>RS rate</th><th>SPA rate</th><th>χ² p (dof)</th><th>Pair imbalance</th>
                  <th>LSB = 1</th><th>Smooth pairs</th></tr></thead>
                <tbody>
                  @for (c of [r.overall, ...r.channels]; track c.channel) {
                    <tr [class.total]="c.channel === 'all'">
                      <td>{{ c.channel === 'all' ? 'All' : c.channel }}</td>
                      <td class="mono">{{ c.rates_applicable ? pct(c.rs.rate) : 'n/a' }}@if (c.rs.saturated) { <span class="muted"> (saturated)</span> }</td>
                      <td class="mono">{{ c.rates_applicable ? pct(c.spa.rate) : 'n/a' }}</td>
                      <td class="mono">{{ c.chi_square.applicable ? (c.chi_square.p_value | number:'1.3-3') + ' (' + c.chi_square.dof + ')' : 'n/a' }}</td>
                      <td class="mono">{{ c.pair_imbalance | number:'1.3-3' }}</td>
                      <td class="mono">{{ pct(c.lsb_ones) }}</td>
                      <td class="mono">{{ pct(c.smooth_fraction) }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
            <p class="muted small">"n/a": the test's preconditions are not met (too few smooth neighbour pairs for RS/SPA,
              or too sparse a histogram for chi-square), so its number would be noise and is not shown.</p>
          </div>

          <div class="grid-2">
            <div class="panel">
              <h3>Chi-square p over the carrier</h3>
              <app-line-chart [points]="r.overall.chi_square.curve" label="Chi-square p-value against fraction of the carrier analysed"
                              xLabel="analysed" yLabel="p" [threshold]="0.95" thresholdLabel="p = 0.95 threshold" />
              <p class="muted small">Sequential embedding shows p near 1 up to the payload's end, then a drop.
                Equalised prefix: {{ pct(r.overall.chi_square.sequential_fraction, 0) }} of the carrier.</p>
            </div>
            <div class="panel">
              <h3>Value histogram{{ r.media === 'audio' ? ' (around the median)' : '' }}</h3>
              <app-histogram-chart [counts]="r.overall.histogram" [start]="r.overall.histogram_start"
                                   label="Histogram of sample values" />
              <p class="muted small">LSB replacement pulls each even/odd pair toward equal height ("staircase").</p>
            </div>
          </div>

          @if (planeUrl(); as u) {
            <div class="panel">
              <h3>LSB plane</h3>
              <img [src]="u" alt="Least-significant-bit plane of the image" class="pixelated plane" />
              <p class="muted small">White = odd channel sum. Natural images show structure from edges; uniform noise across
                a region (often the top rows, for sequential embedding) is consistent with replaced LSBs.</p>
            </div>
          }

          <div class="panel">
            <h3>Limitations</h3>
            <ul class="small">@for (l of r.limitations; track l) { <li>{{ l }}</li> }</ul>
          </div>
        } @else if (!busy()) {
          <div class="panel muted">The verdict, detector evidence and charts will appear here.</div>
        }
      </section>
    </div>
  `,
  styles: `
    .grid-side { display: grid; grid-template-columns: minmax(280px, 360px) minmax(0, 1fr); gap: var(--gap); }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    .wide { width: 100%; padding: 11px; margin-top: 12px; }
    .top { margin-top: 12px; display: block; }
    .progress { height: 4px; background: var(--bg-3); border-radius: 2px; margin-top: 8px; overflow: hidden; }
    .progress span { display: block; height: 100%; background: var(--accent); transition: width .3s; }
    .verdict { border-left: 4px solid var(--line-strong); }
    .v-ok { border-left-color: var(--ok); } .v-info { border-left-color: var(--info); }
    .v-warn { border-left-color: var(--warn); } .v-danger { border-left-color: var(--danger); }
    .v-planned { border-left-color: var(--planned); }
    .small-value { font-size: 16px !important; }
    .reasons { margin: 0; padding-left: 18px; }
    .plane { width: 100%; max-height: 520px; object-fit: contain; background: #000; border-radius: var(--radius); }
    tr.total td { font-weight: 600; }
    .det dd { font-family: var(--font-ui); font-size: 12.5px; word-break: normal; }
  `,
})
export class Analysis {
  private readonly api = inject(ApiService);
  private readonly sanitizer = inject(DomSanitizer);
  private readonly destroyRef = inject(DestroyRef);
  private poll?: Subscription;
  private objectUrl?: string;

  protected readonly file = signal<File | null>(null);
  protected readonly media = signal<'image' | 'audio' | null>(null);
  protected readonly busy = signal(false);
  protected readonly op = signal<Operation | null>(null);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly report = signal<AnalysisReport | null>(null);
  protected readonly planeUrl = signal<SafeUrl | null>(null);
  protected readonly ui = computed(() => VERDICT_UI[this.report()?.verdict ?? 'INCONCLUSIVE']);
  protected readonly statusText = computed(() =>
    this.op()?.status === 'RUNNING' ? 'Analysing…' : this.op() ? 'Queued…' : 'Uploading…');
  protected readonly pct = pct;

  constructor() {
    this.destroyRef.onDestroy(() => this.revoke());
  }

  protected async pick(f: File | null): Promise<void> {
    this.file.set(f);
    this.media.set(null);
    this.problem.set(null);
    if (!f) return;
    const head = new Uint8Array(await f.slice(0, 16).arrayBuffer());
    const m = sniffMedia(head);
    this.media.set(m);
    if (!m) this.problem.set({ code: 'UNSUPPORTED_MEDIA', title: 'Unsupported file',
      detail: 'Only images and PCM WAV audio can be analysed.', status: 415 } as Problem);
  }

  protected rates(c: ChannelAnalysis): string {
    return c.rates_applicable ? `${pct(c.rs.rate)} · ${pct(c.spa.rate)}` : 'n/a';
  }

  protected run(): void {
    const f = this.file();
    const m = this.media();
    if (!f || !m) return;
    const fd = new FormData();
    fd.append('file', f);
    this.busy.set(true);
    this.problem.set(null);
    this.report.set(null);
    this.op.set(null);
    this.revoke();
    this.poll?.unsubscribe();
    this.api.analyze(fd, m).subscribe({
      next: (op) => { this.op.set(op); this.track(op.id); },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }

  private track(id: string): void {
    let n = 0;
    this.poll = timer(0, POLL_MS).pipe(
      switchMap(() => this.api.operation(id)),
      takeWhile((o) => (o.status === 'QUEUED' || o.status === 'RUNNING') && ++n < POLL_LIMIT, true),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe({
      next: (o) => {
        this.op.set(o);
        if (o.status === 'SUCCEEDED') this.done(o);
        else if (o.status === 'FAILED' || o.status === 'CANCELLED') {
          this.problem.set({ code: o.error_code || 'FAILED', title: 'Analysis failed',
            detail: o.error_message, status: 0 } as Problem);
          this.busy.set(false);
        } else if (n >= POLL_LIMIT) {
          this.problem.set({ code: 'TIMEOUT', title: 'Still running',
            detail: 'The analysis is taking longer than expected. Check the operation record later.', status: 0 } as Problem);
          this.busy.set(false);
        }
      },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }

  private done(o: Operation): void {
    const r = o.result_summary as AnalysisReport;
    this.report.set(r);
    this.busy.set(false);
    const art = r.artefacts?.lsb_plane;
    if (art) {
      this.api.fileBlob(art).subscribe((b) => {
        this.revoke();
        // Served as an attachment; we render our own artefact via a typed blob URL.
        this.objectUrl = URL.createObjectURL(new Blob([b], { type: 'image/png' }));
        this.planeUrl.set(this.sanitizer.bypassSecurityTrustUrl(this.objectUrl));
      });
    }
  }

  private revoke(): void {
    if (this.objectUrl) URL.revokeObjectURL(this.objectUrl);
    this.objectUrl = undefined;
    this.planeUrl.set(null);
  }
}
