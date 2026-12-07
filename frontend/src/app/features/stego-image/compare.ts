import { DecimalPipe } from '@angular/common';
import { Component, OnDestroy, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AlgorithmInfo, AlgorithmRun, CompareResponse, Problem, Verdict } from '../../core/models';
import { toProblem } from '../../core/problem';
import { Dropzone } from '../../shared/dropzone';
import { ProblemAlert } from '../../shared/problem-alert';
import { bytes } from '../../shared/format';
import { STATUS_LABELS, barPct, bestOf } from './compare-util';
import { VERDICT_UI, pct } from '../analysis/analysis-util';

@Component({
  selector: 'app-compare',
  imports: [FormsModule, DecimalPipe, RouterLink, Dropzone, ProblemAlert],
  template: `
    <div class="panel-header">
      <div><h1>Algorithm Comparison</h1>
        <div class="muted">Embeds the same payload with each algorithm, extracts it again and checks the SHA-256.
          Every number below comes from a verified round trip. Nothing is estimated.</div></div>
    </div>

    <div class="grid-3">
      <div class="panel">
        <h3>1 · Cover image</h3>
        <app-dropzone label="Drop a PNG or BMP cover" hint="Up to 4 megapixels for comparison"
                      accept="image/png,image/bmp" [maxBytes]="40 * 1048576" (fileChange)="setCover($event)" />
        @if (coverUrl()) { <img class="preview" [src]="coverUrl()" alt="Cover preview" /> }
      </div>
      <div class="panel">
        <h3>2 · Payload</h3>
        <label class="field">Text message
          <textarea [ngModel]="text()" (ngModelChange)="text.set($event)" name="text"
                    placeholder="The same message is embedded with every algorithm"></textarea></label>
        <div class="muted small">{{ payloadBytes() | number }} bytes · max 256 KiB</div>
        <label class="field top">Password <span class="muted">(optional; needed for keyed algorithms)</span>
          <input type="password" [ngModel]="password()" (ngModelChange)="password.set($event)" name="pw"
                 autocomplete="off" /></label>
      </div>
      <div class="panel">
        <h3>3 · Algorithms</h3>
        <div class="algos">
          @for (a of available(); track a.id) {
            <label class="check"><input type="checkbox" [checked]="selected().has(a.id)" (change)="toggle(a.id)" />
              {{ a.name }} @if (a.requires_password) { <span class="badge info">keyed</span> }</label>
          }
        </div>
        <div class="row top">
          <button class="btn ghost" type="button" (click)="selectAll()">All</button>
          <button class="btn ghost" type="button" (click)="clearSelection()">None</button>
        </div>
        <button class="btn primary wide top" (click)="run()" [disabled]="!canRun() || busy()">
          {{ busy() ? 'Running ' + selected().size + ' algorithms…' : 'Compare' }}</button>
        <app-problem [problem]="problem()" />
      </div>
    </div>

    @if (result(); as r) {
      <div class="panel top-gap">
        <div class="panel-header">
          <h2>Results · {{ r.image.width }}×{{ r.image.height }} · {{ fmt(r.payload_bytes) }} payload</h2>
          <a [routerLink]="['/operations', r.operation_id]" class="small">Operation record</a>
        </div>
        <div class="scroll">
          <table class="data" aria-describedby="cmp-note">
            <thead><tr>
              <th>Algorithm</th><th>Status</th><th>Usable capacity</th><th>Utilisation</th>
              <th>PSNR (dB)</th><th>SSIM</th><th>Changed values</th><th>Max Δ</th>
              <th>Embed</th><th>Extract</th><th>Detectability</th>
            </tr></thead>
            <tbody>
              @for (x of r.runs; track x.algorithm) {
                <tr>
                  <td><div>{{ x.name }}</div><div class="muted small mono">{{ x.algorithm }}</div></td>
                  <td class="nowrap">
                    <span class="badge" [class.ok]="x.status === 'ok'" [class.warn]="x.status === 'does_not_fit' || x.status === 'requires_password'"
                          [class.danger]="x.status === 'failed'">{{ statusLabel(x) }}</span>
                    @if (x.roundtrip_verified) { <div class="muted small">✓ SHA-256 verified</div> }
                    @if (x.error_code && x.status === 'failed') { <div class="muted small mono">{{ x.error_code }}</div> }
                  </td>
                  <td>
                    <div class="mono">{{ fmt(x.capacity.usable_bytes) }}</div>
                    <div class="bar" [title]="fmt(x.capacity.usable_bytes)"><span [style.width.%]="capPct(x)"></span></div>
                    @if (x.algorithm === bestCap()) { <span class="best">largest</span> }
                  </td>
                  <td class="mono">{{ x.capacity.utilisation_pct === null ? '–' : (x.capacity.utilisation_pct | number:'1.1-1') + ' %' }}</td>
                  <td>
                    @if (x.quality) {
                      <div class="mono">{{ x.quality.psnr_db === null ? '∞' : (x.quality.psnr_db | number:'1.1-1') }}</div>
                      <div class="bar" [title]="(x.quality.psnr_db ?? 0) + ' dB'"><span [style.width.%]="psnrPct(x)"></span></div>
                      @if (x.algorithm === bestPsnr()) { <span class="best">least distortion</span> }
                    } @else { <span class="muted">–</span> }
                  </td>
                  <td class="mono">{{ x.quality?.ssim === null || !x.quality ? '–' : (x.quality.ssim | number:'1.4-4') }}</td>
                  <td class="mono">{{ x.quality ? ((x.quality.changed_values / x.quality.total_values) * 100 | number:'1.2-2') + ' %' : '–' }}</td>
                  <td class="mono">{{ x.quality ? '±' + x.quality.max_abs_change : '–' }}</td>
                  <td class="mono">{{ x.embed_ms === null ? '–' : (x.embed_ms | number:'1.0-0') + ' ms' }}</td>
                  <td class="mono">{{ x.extract_ms === null ? '–' : (x.extract_ms | number:'1.0-0') + ' ms' }}</td>
                  <td class="nowrap">
                    @if (x.detectability; as d) {
                      <span class="badge" [class]="verdictUi(d.statistical_verdict).cls"
                            title="Statistical verdict, ignoring the marked header">{{ verdictUi(d.statistical_verdict).short }}</span>
                      <div class="muted small mono">RS {{ pct(d.rs_rate) }} · SPA {{ pct(d.spa_rate) }}</div>
                      @if (d.signature) { <div class="muted small">+ header</div> }
                    } @else { <span class="muted">–</span> }
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
        <p id="cmp-note" class="muted small">
          Bars are scaled to the largest value in this run. Higher PSNR and SSIM mean less distortion, which is not
          the same as being undetectable. Detectability is what the statistical detectors (chi-square, RS, SPA) report on
          each output from the signal alone. A marked-profile output also carries a findable header, which the
          Steganalysis page reports as a strong signature; the stealth profile has none. Timings include key derivation when a password is set.</p>
      </div>

      @if (previewEntries().length) {
        <div class="panel top-gap">
          <h3>Where each algorithm changed the image</h3>
          <p class="muted small">White = changed. Differences are amplified ×64 and max-pooled so that single changed
            values stay visible at this size.</p>
          <div class="maps">
            @for (p of previewEntries(); track p.id) {
              <figure>
                <img [src]="p.uri" [alt]="'Difference map for ' + p.name" class="pixelated" />
                <figcaption class="small">{{ p.name }}</figcaption>
              </figure>
            }
          </div>
        </div>
      }
    }
  `,
  styles: `
    .preview { margin-top: 12px; max-width: 100%; max-height: 200px; border-radius: var(--radius); border: 1px solid var(--line); }
    .top { margin-top: 12px; }
    label.top { display: flex; }
    .top-gap { margin-top: var(--gap); }
    .wide { width: 100%; padding: 10px; }
    .algos { display: flex; flex-direction: column; gap: 6px; }
    .scroll { overflow-x: auto; }
    .nowrap { white-space: nowrap; }
    .bar { height: 6px; width: 110px; background: var(--bg-3); border-radius: 3px; margin-top: 4px; }
    .bar span { display: block; height: 100%; background: var(--accent); border-radius: 3px; min-width: 2px; }
    .best { font-size: 11px; color: var(--text-1); }
    .maps { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; }
    figure { margin: 0; background: var(--bg-2); border: 1px solid var(--line); border-radius: var(--radius); padding: 8px; }
    figure img { width: 100%; display: block; background: #000; }
    figcaption { margin-top: 6px; color: var(--text-1); }
  `,
})
export class Compare implements OnDestroy {
  private readonly api = inject(ApiService);

  protected readonly algorithms = signal<AlgorithmInfo[]>([]);
  protected readonly selected = signal<Set<string>>(new Set());
  protected readonly cover = signal<File | null>(null);
  protected readonly coverUrl = signal<string | null>(null);
  protected readonly text = signal('The quick brown fox jumps over the lazy dog. '.repeat(8));
  protected readonly password = signal('');
  protected readonly busy = signal(false);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly result = signal<CompareResponse | null>(null);

  protected readonly available = computed(() =>
    this.algorithms().filter((a) => a.media === 'image' && a.status === 'available'));
  protected readonly payloadBytes = computed(() => new TextEncoder().encode(this.text()).length);
  protected readonly canRun = computed(() =>
    !!this.cover() && this.selected().size > 0 && this.payloadBytes() <= 262144);
  protected readonly bestPsnr = computed(() => bestOf(this.result()?.runs ?? [], (r) => r.quality?.psnr_db ?? null));
  protected readonly bestCap = computed(() => bestOf(this.result()?.runs ?? [], (r) => r.capacity.usable_bytes));
  protected readonly previewEntries = computed(() => {
    const r = this.result();
    if (!r) return [];
    return r.runs.filter((x) => r.previews[x.algorithm])
      .map((x) => ({ id: x.algorithm, name: x.name, uri: r.previews[x.algorithm] }));
  });
  protected readonly fmt = bytes;
  protected readonly pct = pct;
  protected verdictUi(v: Verdict) { return VERDICT_UI[v]; }

  constructor() {
    this.api.algorithms().subscribe((r) => {
      this.algorithms.set(r.algorithms);
      this.selectAll();
    });
  }

  protected selectAll(): void {
    this.selected.set(new Set(this.available().map((a) => a.id)));
  }

  protected clearSelection(): void {
    this.selected.set(new Set());
  }

  protected toggle(id: string): void {
    const next = new Set(this.selected());
    if (next.has(id)) next.delete(id); else next.add(id);
    this.selected.set(next);
  }

  protected setCover(f: File | null): void {
    if (this.coverUrl()) URL.revokeObjectURL(this.coverUrl()!);
    this.cover.set(f);
    this.coverUrl.set(f ? URL.createObjectURL(f) : null);
  }

  protected statusLabel(x: AlgorithmRun): string {
    return STATUS_LABELS[x.status];
  }

  protected capPct(x: AlgorithmRun): number {
    return barPct(x.capacity.usable_bytes, (this.result()?.runs ?? []).map((r) => r.capacity.usable_bytes));
  }

  protected psnrPct(x: AlgorithmRun): number {
    return barPct(x.quality?.psnr_db ?? 0, (this.result()?.runs ?? []).map((r) => r.quality?.psnr_db ?? 0));
  }

  protected run(): void {
    const cover = this.cover();
    if (!cover) return;
    const fd = new FormData();
    fd.append('cover', cover);
    fd.append('text', this.text());
    // Keep the registry order so rows are stable between runs.
    for (const a of this.available()) if (this.selected().has(a.id)) fd.append('algorithms', a.id);
    if (this.password()) fd.append('password', this.password());
    this.busy.set(true);
    this.problem.set(null);
    this.api.compare(fd).subscribe({
      next: (r) => { this.result.set(r); this.busy.set(false); },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }

  ngOnDestroy(): void {
    if (this.coverUrl()) URL.revokeObjectURL(this.coverUrl()!);
  }
}
