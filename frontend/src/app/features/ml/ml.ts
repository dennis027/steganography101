import { DecimalPipe, KeyValuePipe } from '@angular/common';
import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { Classification, ModelCard, Operation, Problem } from '../../core/models';
import { POLL_LIMIT, pollOperation } from '../../core/poll';
import { toProblem } from '../../core/problem';
import { Dropzone } from '../../shared/dropzone';
import { ProblemAlert } from '../../shared/problem-alert';
import { sniffMedia } from '../analysis/analysis-util';

/** Bar geometry for signed contributions: a centre axis, bars grow left (toward cover) or right (toward stego). */
export function contributionBars(c: Record<string, number>): { name: string; value: number; left: number; width: number }[] {
  const entries = Object.entries(c);
  const max = Math.max(1e-9, ...entries.map(([, v]) => Math.abs(v)));
  return entries
    .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
    .map(([name, value]) => {
      const w = (Math.abs(value) / max) * 50;
      return { name, value, left: value >= 0 ? 50 : 50 - w, width: w };
    });
}

@Component({
  selector: 'app-ml',
  imports: [DecimalPipe, KeyValuePipe, RouterLink, Dropzone, ProblemAlert],
  template: `
    <div class="panel-header"><div><h1>ML Analysis</h1>
      <div class="muted">A trained classifier scores how likely an image is to contain an Umbra payload. The output is a
        calibrated probability with the model's measured error rates beside it: a triage aid, not proof.</div></div></div>

    <div class="grid-side">
      <section class="stack">
        <div class="panel">
          <h3>Image</h3>
          <app-dropzone label="Drop a lossless image" accept="image/png,image/bmp,image/tiff,image/gif,image/jpeg,image/webp"
                        hint="PNG, BMP, TIFF, GIF (JPEG/WEBP are out of distribution)" [maxBytes]="40 * 1024 * 1024"
                        (fileChange)="pick($event)" />
          <button class="btn primary wide" (click)="run()" [disabled]="!file() || busy()">
            {{ busy() ? (op()?.status === 'RUNNING' ? 'Classifying…' : 'Queued…') : 'Classify' }}</button>
          @if (problem(); as p) { <div class="top"><app-problem [problem]="p" /></div> }
        </div>
        @if (card(); as m) {
          <div class="panel small">
            <h3>Model</h3>
            <dl class="kv">
              <dt>Model</dt><dd>{{ m.model_id }}</dd>
              <dt>Type</dt><dd class="ui">{{ m.kind }} · {{ m.n_trees }} trees · {{ m.n_features }} features</dd>
              <dt>Integrity</dt><dd><span class="badge ok">SHA-256 pinned</span><div class="hash">{{ m.sha256.slice(0, 16) }}…</div></dd>
              <dt>Training</dt><dd class="ui">{{ m.training.samples | number }} synthetic images ({{ m.training.split }})</dd>
              <dt>Held-out AUC</dt><dd>{{ m.metrics.auc | number:'1.3-3' }}</dd>
              <dt>At threshold {{ m.threshold | number:'1.2-2' }}</dt>
              <dd>detects {{ m.metrics.true_positive_rate * 100 | number:'1.0-0' }} % · false alarms {{ m.metrics.false_positive_rate * 100 | number:'1.0-0' }} %</dd>
            </dl>
          </div>
        }
      </section>

      <section class="stack">
        @if (result(); as r) {
          <div class="panel" [class.hi]="r.label === 'above threshold'">
            <div class="panel-header">
              <div><h2>Probability of hidden data</h2>
                <div class="muted small">{{ r.file?.filename }} · <span class="mono">{{ r.file?.sha256?.slice(0, 16) }}…</span></div></div>
              <span class="badge" [class.warn]="r.label === 'above threshold'" [class.ok]="r.label !== 'above threshold'"
                    data-testid="ml-label">{{ r.label }}</span>
            </div>
            <div class="gauge-row">
              <div class="big mono" data-testid="ml-probability">{{ r.probability * 100 | number:'1.0-1' }} %</div>
              <div class="gauge" role="img" [attr.aria-label]="'Probability ' + (r.probability * 100).toFixed(1) + ' percent; threshold ' + (r.threshold * 100).toFixed(0) + ' percent'">
                <span class="fill" [style.width.%]="r.probability * 100"></span>
                <span class="thr" [style.left.%]="r.threshold * 100"><span class="thr-label small">threshold {{ r.threshold * 100 | number:'1.0-0' }} %</span></span>
              </div>
            </div>
            <p class="small">{{ interpretation() }}</p>
            @for (w of r.warnings; track w) { <div class="alert warn small top">{{ w }}</div> }
            <div class="small top"><a [routerLink]="['/operations', op()?.id]">Operation record</a></div>
          </div>

          <div class="panel">
            <h3>What drove the score</h3>
            <p class="muted small">Contribution of each feature group to the log-odds (tree path attribution). Right = toward
              "contains data", left = toward "clean".</p>
            <div class="contrib">
              @for (b of bars(); track b.name) {
                <div class="c-row">
                  <div class="c-name small">{{ b.name }}</div>
                  <div class="c-track"><span class="axis"></span>
                    <span class="c-bar" [class.neg]="b.value < 0" [style.left.%]="b.left" [style.width.%]="b.width"></span></div>
                  <div class="c-val mono small">{{ b.value > 0 ? '+' : '' }}{{ b.value | number:'1.2-2' }}</div>
                </div>
              }
            </div>
            <table class="data top">
              <thead><tr><th>Strongest individual features</th><th>Contribution</th></tr></thead>
              <tbody>@for (f of r.top_features; track f.feature) { <tr><td class="mono">{{ f.feature }}</td>
                <td class="mono">{{ f.contribution > 0 ? '+' : '' }}{{ f.contribution | number:'1.3-3' }}</td></tr> }</tbody>
            </table>
          </div>
        } @else if (!busy()) {
          <div class="panel muted">The probability, its drivers and the model's measured accuracy will appear here.</div>
        }

        @if (card(); as m) {
          <div class="panel">
            <h3>Model card · held-out detection by algorithm</h3>
            <p class="muted small">Share of held-out stego images scored above the threshold, at {{ m.metrics.false_positive_rate * 100 | number:'1.0-0' }} %
              false alarms on clean images. Rates are the share of each algorithm's capacity used.</p>
            <div class="scroll">
              <table class="data">
                <thead><tr><th>Algorithm</th><th>n</th><th>Overall</th>
                  @for (b of rateBins(); track b) { <th>{{ b }}</th> }</tr></thead>
                <tbody>
                  @for (a of m.metrics.per_algorithm | keyvalue; track a.key) {
                    <tr>
                      <td class="mono small">{{ a.key }}</td><td class="mono">{{ a.value.n }}</td>
                      <td><div class="mono">{{ a.value.detection_rate * 100 | number:'1.0-0' }} %</div>
                        <div class="bar"><span [style.width.%]="a.value.detection_rate * 100"></span></div></td>
                      @for (b of rateBins(); track b) {
                        <td class="mono">{{ a.value.by_rate[b] ? (a.value.by_rate[b].detection_rate * 100 | number:'1.0-0') + ' %' : '–' }}</td>
                      }
                    </tr>
                  }
                </tbody>
              </table>
            </div>
            <h3 class="top">Calibration (held-out)</h3>
            <table class="data">
              <thead><tr><th>Predicted</th><th>n</th><th>Mean predicted</th><th>Observed share with data</th></tr></thead>
              <tbody>@for (c of m.metrics.calibration; track c.bin) {
                <tr><td class="mono">{{ c.bin }}</td><td class="mono">{{ c.n }}</td>
                  <td class="mono">{{ c.mean_predicted * 100 | number:'1.0-0' }} %</td>
                  <td class="mono">{{ c.observed_stego * 100 | number:'1.0-0' }} %</td></tr> }</tbody>
            </table>
            <h3 class="top">Limitations</h3>
            <ul class="small">@for (l of m.limitations; track l) { <li>{{ l }}</li> }</ul>
            <p class="muted small">Intended use: {{ m.intended_use }}</p>
          </div>
        }
      </section>
    </div>
  `,
  styles: `
    .grid-side { display: grid; grid-template-columns: minmax(280px, 360px) minmax(0, 1fr); gap: var(--gap); }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    .wide { width: 100%; padding: 11px; margin-top: 12px; }
    .top { margin-top: 12px; display: block; }
    dd.ui { font-family: var(--font-ui); word-break: normal; }
    .hi { border-left: 4px solid var(--warn); }
    .gauge-row { display: grid; grid-template-columns: max-content 1fr; gap: 20px; align-items: center; margin: 8px 0 20px; }
    .big { font-size: 34px; }
    .gauge { position: relative; height: 12px; background: var(--bg-3); border-radius: 6px; }
    .gauge .fill { position: absolute; inset: 0 auto 0 0; background: var(--accent); border-radius: 6px; }
    .gauge .thr { position: absolute; top: -6px; bottom: -6px; width: 2px; background: var(--text-0); }
    .thr-label { position: absolute; top: 22px; transform: translateX(-50%); white-space: nowrap; color: var(--text-2); }
    .contrib { display: grid; gap: 8px; }
    .c-row { display: grid; grid-template-columns: 190px 1fr 64px; gap: 10px; align-items: center; }
    .c-track { position: relative; height: 14px; }
    .c-track .axis { position: absolute; left: 50%; top: -3px; bottom: -3px; width: 1px; background: var(--line-strong); }
    .c-bar { position: absolute; top: 0; bottom: 0; background: var(--warn); border-radius: 3px; }
    .c-bar.neg { background: var(--ok); }
    .c-val { text-align: right; }
    .bar { height: 4px; background: var(--bg-3); border-radius: 2px; margin-top: 3px; }
    .bar span { display: block; height: 100%; background: var(--accent); border-radius: 2px; }
  `,
})
export class Ml {
  private readonly api = inject(ApiService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly card = signal<ModelCard | null>(null);
  protected readonly file = signal<File | null>(null);
  protected readonly busy = signal(false);
  protected readonly op = signal<Operation | null>(null);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly result = signal<Classification | null>(null);
  protected readonly bars = computed(() => contributionBars(this.result()?.contributions ?? {}));
  protected readonly rateBins = computed(() => {
    const s = new Set<string>();
    for (const a of Object.values(this.card()?.metrics.per_algorithm ?? {})) Object.keys(a.by_rate).forEach((k) => s.add(k));
    return [...s].sort((a, b) => parseInt(a) - parseInt(b));
  });
  protected readonly interpretation = computed(() => {
    const r = this.result();
    const m = this.card();
    if (!r || !m) return '';
    const fpr = Math.round(m.metrics.false_positive_rate * 100);
    return r.label === 'above threshold'
      ? `Above the operating threshold. On held-out synthetic data about ${fpr} % of clean images also scored this high, so confirm with statistical analysis before drawing conclusions.`
      : `Below the operating threshold. This model misses many payloads (it detects about ${Math.round(m.metrics.true_positive_rate * 100)} % overall, and very few ±1-matching or 2/3-bit embeddings), so this is not evidence the image is clean.`;
  });

  constructor() {
    this.api.mlModels().pipe(takeUntilDestroyed()).subscribe({
      next: (r) => this.card.set(r.models.find((m) => m.model_id === r.default) ?? null),
      error: (e) => this.problem.set(toProblem(e)),
    });
  }

  protected async pick(f: File | null): Promise<void> {
    this.file.set(f);
    this.problem.set(null);
    if (f && sniffMedia(new Uint8Array(await f.slice(0, 16).arrayBuffer())) !== 'image') {
      this.file.set(null);
      this.problem.set({ code: 'UNSUPPORTED_MEDIA', title: 'Unsupported file', detail: 'ML analysis supports images only.',
        status: 415, type: '' });
    }
  }

  protected run(): void {
    const f = this.file();
    if (!f) return;
    const fd = new FormData();
    fd.append('file', f);
    this.busy.set(true);
    this.problem.set(null);
    this.result.set(null);
    this.api.classify(fd).subscribe({
      next: (op) => { this.op.set(op); this.track(op.id); },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }

  private track(id: string): void {
    let n = 0;
    pollOperation(this.api, id).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
      next: (o) => {
        n++;
        this.op.set(o);
        if (o.status === 'SUCCEEDED') {
          this.result.set(o.result_summary as Classification);
          this.busy.set(false);
        } else if (o.status === 'FAILED' || o.status === 'CANCELLED') {
          this.problem.set({ code: o.error_code || 'FAILED', title: 'Classification failed', detail: o.error_message,
            status: 0, type: '' });
          this.busy.set(false);
        } else if (n >= POLL_LIMIT) {
          this.problem.set({ code: 'TIMEOUT', title: 'Still running', detail: 'Check the operation record later.',
            status: 0, type: '' });
          this.busy.set(false);
        }
      },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }
}
