import { DecimalPipe } from '@angular/common';
import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AlgorithmInfo, Operation, Problem, RobustnessReport } from '../../core/models';
import { POLL_LIMIT, pollOperation } from '../../core/poll';
import { toProblem } from '../../core/problem';
import { Dropzone } from '../../shared/dropzone';
import { ProblemAlert } from '../../shared/problem-alert';
import { attackOrder, ECC_LABEL, berText, cellText, summarise } from './robustness-util';

@Component({
  selector: 'app-robustness',
  imports: [DecimalPipe, FormsModule, RouterLink, Dropzone, ProblemAlert],
  template: `
    <div class="panel-header"><div><h1>Robustness Matrix</h1>
      <div class="muted">Embeds a random probe payload with each algorithm and error-correction level, applies common
        processing, then tries to recover it. Every ✓ is a real SHA-256-verified recovery; nothing is estimated.</div></div></div>

    <div class="grid-side">
      <section class="stack">
        <div class="panel">
          <h3>Cover image</h3>
          <app-dropzone label="Drop a PNG or BMP cover" accept="image/png,image/bmp,image/tiff"
                        hint="Up to 1 megapixel (larger covers are rejected)" [maxBytes]="40 * 1024 * 1024"
                        (fileChange)="cover.set($event)" />
          <label class="field top">Probe payload (bytes)
            <input type="number" min="16" max="4096" [ngModel]="payloadBytes()" (ngModelChange)="payloadBytes.set(+$event)" name="pb" /></label>
        </div>
        <div class="panel">
          <h3>Error correction</h3>
          @for (l of eccOptions(); track l.id) {
            <label class="check"><input type="checkbox" [checked]="ecc().has(l.id)" (change)="toggle(ecc, l.id)" [name]="'ecc-' + l.id" />
              {{ eccLabel[l.id] }} <span class="muted small">{{ l.parity_bytes ? l.parity_bytes + ' parity / 255' : '' }}</span></label>
          }
          <h3 class="top">Algorithms</h3>
          @for (a of algorithms(); track a.id) {
            <label class="check"><input type="checkbox" [checked]="algos().has(a.id)" (change)="toggle(algos, a.id)" [name]="'a-' + a.id" />
              {{ a.name }} @if (a.requires_password) { <span class="badge info">Keyed</span> }</label>
          }
          <button class="btn primary wide" (click)="run()" [disabled]="!cover() || !algos().size || !ecc().size || busy()">
            {{ busy() ? 'Running… ' + (op()?.progress ?? 0) + ' %' : 'Run matrix' }}</button>
          @if (busy()) { <div class="progress"><span [style.width.%]="op()?.progress ?? 2"></span></div> }
          @if (problem(); as p) { <div class="top"><app-problem [problem]="p" /></div> }
        </div>
      </section>

      <section class="stack">
        @if (report(); as r) {
          <div class="panel">
            <div class="panel-header">
              <h2>{{ r.image.width }}×{{ r.image.height }} · {{ r.payload_bytes }}-byte probe</h2>
              <a [routerLink]="['/operations', op()?.id]" class="small">Operation record</a>
            </div>
            <div class="scroll">
              <table class="data matrix" aria-describedby="rob-note">
                <thead><tr><th>Algorithm</th><th>ECC</th><th>PSNR</th><th>Survived</th>
                  @for (a of attackIds(); track a) { <th class="att" [title]="r.attacks[a]">{{ r.attacks[a] }}</th> }</tr></thead>
                <tbody>
                  @for (row of r.rows; track row.algorithm + row.ecc) {
                    <tr>
                      <td><div>{{ row.name }}</div><div class="muted small mono">{{ row.algorithm }}</div></td>
                      <td class="nowrap">{{ eccLabel[row.ecc] }}</td>
                      <td class="mono">{{ row.psnr_db === null ? '–' : (row.psnr_db | number:'1.1-1') }}</td>
                      @if (row.status === 'ok') {
                        <td class="mono">{{ summary().perRow.get(row) }} / {{ row.cells.length }}</td>
                        @for (c of row.cells; track c.attack) {
                          <td class="cell" [class.ok]="c.recovered" [class.bad]="!c.recovered"
                              [attr.data-testid]="'cell-' + row.algorithm + '-' + row.ecc + '-' + c.attack"
                              [title]="(c.recovered ? 'Recovered and verified' : (c.error_code || 'Failed')) + ' · ' + berText(c)">
                            <div class="mark">{{ cellText(c) }}</div>
                            <div class="small mono muted">{{ berText(c) }}</div>
                          </td>
                        }
                      } @else {
                        <td [attr.colspan]="attackIds().length + 1" class="muted small">
                          {{ row.status === 'not_applicable' ? 'Error correction is not available for keyed algorithms.'
                             : row.status === 'does_not_fit' ? 'The probe does not fit this cover with this algorithm.'
                             : 'Embedding failed (' + row.error_code + ').' }}</td>
                      }
                    </tr>
                  }
                </tbody>
              </table>
            </div>
            <p id="rob-note" class="muted small">✓ = payload recovered and SHA-256 verified ("n fixed" = bytes repaired by
              Reed–Solomon). ✗ = not recovered. BER is the raw bit error rate of the embedded frame before correction;
              RS can repair roughly up to 1–1.5 % BER at high strength, never 30–50 %, which is what fragile LSB methods
              see after JPEG. "Positions lost": cropping, or texture changes for edge-adaptive LSB, desynchronise the embedding positions, which defeats every method here.</p>
            @if (summary().unsurvived.length) {
              <div class="alert warn small">No configuration survived: {{ unsurvivedLabels() }}.</div>
            }
          </div>
        } @else if (!busy()) {
          <div class="panel muted">Pick a cover and run the matrix. With all algorithms and two ECC levels a 512×512 cover
            takes a few seconds.</div>
        }
      </section>
    </div>
  `,
  styles: `
    .grid-side { display: grid; grid-template-columns: minmax(260px, 320px) minmax(0, 1fr); gap: var(--gap); }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    .wide { width: 100%; padding: 11px; margin-top: 12px; }
    .top { margin-top: 12px; display: block; }
    .check { display: flex; gap: 8px; align-items: center; margin: 4px 0; }
    .progress { height: 4px; background: var(--bg-3); border-radius: 2px; margin-top: 8px; overflow: hidden; }
    .progress span { display: block; height: 100%; background: var(--accent); transition: width .3s; }
    .scroll { overflow-x: auto; }
    .matrix th.att { font-size: 11px; max-width: 110px; white-space: normal; }
    .cell { text-align: center; border-left: 3px solid transparent; white-space: nowrap; }
    .cell.ok { background: color-mix(in srgb, var(--ok) 12%, transparent); border-left-color: var(--ok); }
    .cell.bad { background: color-mix(in srgb, var(--danger) 8%, transparent); border-left-color: var(--danger); }
    .mark { font-weight: 600; }
  `,
})
export class Robustness {
  private readonly api = inject(ApiService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly eccLabel = ECC_LABEL;
  protected readonly cellText = cellText;
  protected readonly berText = berText;
  protected readonly algorithms = signal<AlgorithmInfo[]>([]);
  protected readonly eccOptions = signal<{ id: string; parity_bytes: number }[]>([]);
  protected readonly attackLabels = signal<Record<string, string>>({});
  protected readonly cover = signal<File | null>(null);
  protected readonly payloadBytes = signal(128);
  protected readonly algos = signal(new Set<string>());
  protected readonly ecc = signal(new Set<string>(['none', 'high']));
  protected readonly busy = signal(false);
  protected readonly op = signal<Operation | null>(null);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly report = signal<RobustnessReport | null>(null);
  protected readonly attackIds = computed(() => (this.report() ? attackOrder(this.report()!) : []));
  protected readonly summary = computed(() => summarise(this.report()!));
  protected readonly unsurvivedLabels = computed(() =>
    this.summary().unsurvived.map((a) => this.report()!.attacks[a]).join(', '));

  constructor() {
    this.api.algorithms().pipe(takeUntilDestroyed()).subscribe((r) => {
      const img = r.algorithms.filter((a) => a.media === 'image' && a.status === 'available');
      this.algorithms.set(img);
      this.algos.set(new Set(img.map((a) => a.id)));
    });
    this.api.robustnessOptions().pipe(takeUntilDestroyed()).subscribe((o) => this.eccOptions.set(o.ecc_levels));
  }

  protected toggle(sig: ReturnType<typeof signal<Set<string>>>, id: string): void {
    const next = new Set(sig());
    if (next.has(id)) next.delete(id); else next.add(id);
    sig.set(next);
  }

  protected run(): void {
    const f = this.cover();
    if (!f) return;
    const fd = new FormData();
    fd.append('cover', f);
    fd.append('payload_bytes', String(this.payloadBytes()));
    this.algos().forEach((a) => fd.append('algorithms', a));
    // keep the server's canonical order (none → high)
    this.eccOptions().filter((l) => this.ecc().has(l.id)).forEach((l) => fd.append('ecc_levels', l.id));
    this.busy.set(true);
    this.problem.set(null);
    this.report.set(null);
    this.api.robustness(fd).subscribe({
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
        if (o.status === 'SUCCEEDED') { this.report.set(o.result_summary as RobustnessReport); this.busy.set(false); }
        else if (o.status === 'FAILED' || o.status === 'CANCELLED') {
          this.problem.set({ code: o.error_code || 'FAILED', title: 'Robustness test failed', detail: o.error_message,
            status: 0, type: '' });
          this.busy.set(false);
        } else if (n >= POLL_LIMIT) {
          this.problem.set({ code: 'TIMEOUT', title: 'Still running', detail: 'Check the operation record later.', status: 0, type: '' });
          this.busy.set(false);
        }
      },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }
}
