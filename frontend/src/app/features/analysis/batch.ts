import { Component, DestroyRef, computed, effect, inject, input, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { BatchScan, Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { bytes } from '../../shared/format';
import { ProblemAlert } from '../../shared/problem-alert';
import { VERDICT_UI, pct } from './analysis-util';

interface Pending { file: File; state: 'waiting' | 'uploading' | 'queued' | 'rejected'; note: string }

const POLL_MS = 2000;

/** Order rows so the files most worth a look come first. */
export const VERDICT_RANK: Record<string, number> = { STRONG: 0, MODERATE: 1, WEAK: 2, INCONCLUSIVE: 3, NO_EVIDENCE: 4 };

@Component({
  selector: 'app-batch',
  imports: [RouterLink, ProblemAlert],
  template: `
    <div class="panel-header"><div><h1>Batch Steganalysis</h1>
      <div class="muted">Screen many images and WAV files at once with the same chi-square, RS and SPA detectors. Results
        are triage indications ranked for review, not proof.</div></div>
      <a routerLink="/analysis" class="btn outline">Single file</a></div>

    @if (!id()) {
      <div class="grid-side">
        <div class="panel stack">
          <label class="field">Batch name (optional)
            <input type="text" [value]="name()" (input)="name.set($any($event.target).value)" maxlength="80" placeholder="e.g. Seized phone, DCIM" /></label>
          <div class="dz" [class.over]="over()" role="button" tabindex="0" aria-label="Add files to the batch"
               (click)="picker.click()" (keydown.enter)="picker.click()"
               (dragover)="$event.preventDefault(); over.set(true)" (dragleave)="over.set(false)" (drop)="drop($event)">
            <input #picker type="file" multiple class="sr-only" accept="image/*,.wav,audio/wav" (change)="pick($event)"
                   data-testid="batch-files" />
            <div>Drop images and WAV files here, or click to choose</div>
            <div class="muted small">Up to {{ maxFiles }} files · PNG, BMP, TIFF, GIF, JPEG, WEBP, WAV</div>
          </div>
          <button class="btn primary" (click)="start()" [disabled]="!queue().length || busy()" data-testid="batch-start">
            {{ busy() ? 'Uploading ' + uploaded() + ' / ' + queue().length + '…' : 'Analyse ' + queue().length + ' file' + (queue().length === 1 ? '' : 's') }}</button>
          @if (problem(); as p) { <app-problem [problem]="p" /> }
        </div>
        <div class="panel">
          <h3>Files ({{ queue().length }})</h3>
          @if (!queue().length) { <p class="muted">No files chosen yet.</p> }
          @else {
            <ul class="files">
              @for (p of queue(); track $index) {
                <li><span class="name">{{ p.file.name }}</span><span class="muted small">{{ bytes(p.file.size) }}</span>
                  <span class="badge" [class.ok]="p.state === 'queued'" [class.danger]="p.state === 'rejected'">{{ p.note || p.state }}</span>
                  @if (!busy() && p.state === 'waiting') { <button class="btn icon sm" (click)="remove($index)" [attr.aria-label]="'Remove ' + p.file.name">✕</button> }</li>
              }
            </ul>
          }
        </div>
      </div>
    } @else if (batch(); as b) {
      <div class="panel">
        <div class="panel-header"><div><h2>{{ b.name || 'Batch' }}</h2>
          <div class="muted small">{{ b.summary.total }} files · {{ b.status === 'SUCCEEDED' ? 'complete' : 'running ' + b.progress + ' %' }}</div></div>
          <span class="badge" [class.ok]="b.status === 'SUCCEEDED'" data-testid="batch-status">{{ b.status }}</span></div>
        @if (b.status !== 'SUCCEEDED') {
          <div class="progress" role="progressbar" [attr.aria-valuenow]="b.progress"><span [style.width.%]="b.progress || 4"></span></div>
        }
        <div class="grid-4 top">
          <div class="stat"><div class="label">Flagged</div><div class="value" data-testid="batch-flagged">{{ b.summary.flagged }}</div>
            <div class="sub">weak, moderate or strong</div></div>
          <div class="stat"><div class="label">No evidence</div><div class="value">{{ b.summary.verdicts['NO_EVIDENCE'] || 0 }}</div></div>
          <div class="stat"><div class="label">Inconclusive</div><div class="value">{{ b.summary.verdicts['INCONCLUSIVE'] || 0 }}</div></div>
          <div class="stat"><div class="label">Failed</div><div class="value">{{ b.summary.failed }}</div></div>
        </div>
      </div>
      <div class="panel top">
        <div class="scroll"><table class="data" data-testid="batch-table">
          <thead><tr><th>File</th><th>Verdict</th><th>Estimated rate</th><th>SHA-256</th><th></th></tr></thead>
          <tbody>
            @for (i of sorted(); track i.id) {
              <tr>
                <td>{{ i.filename || '(unnamed)' }}<div class="muted small">{{ i.media }}</div></td>
                <td>@if (i.verdict) { <span class="badge" [class]="ui(i.verdict).cls">{{ ui(i.verdict).label }}</span> }
                    @else if (i.status === 'FAILED') { <span class="badge danger">Failed</span> <span class="muted small">{{ i.error_code }}</span> }
                    @else { <span class="badge">{{ i.status.toLowerCase() }}</span> }</td>
                <td class="mono">{{ pct(i.estimated_rate) }}</td>
                <td class="mono small" [title]="i.sha256">{{ i.sha256.slice(0, 16) }}…</td>
                <td><a [routerLink]="['/operations', i.id]" class="small">Details</a></td>
              </tr>
            }
          </tbody></table></div>
        <p class="muted small">Sorted by verdict, strongest first. Open a file's details for the detector evidence and charts.</p>
      </div>
    } @else {
      @if (problem(); as p) { <app-problem [problem]="p" /> } @else { <div class="panel muted">Loading…</div> }
    }
  `,
  styles: `
    .grid-side { display: grid; grid-template-columns: minmax(280px, 380px) minmax(0, 1fr); gap: var(--gap); }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    .grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--gap); }
    @media (max-width: 900px) { .grid-4 { grid-template-columns: repeat(2, 1fr); } }
    .stack { display: flex; flex-direction: column; gap: 12px; }
    .top { margin-top: 14px; }
    .dz { border: 1.5px dashed var(--line-strong); border-radius: 10px; padding: 28px 16px; text-align: center; cursor: pointer;
      background: var(--bg-2); display: flex; flex-direction: column; gap: 6px; }
    .dz.over, .dz:hover { border-color: var(--accent); }
    .files { list-style: none; margin: 0; padding: 0; max-height: 460px; overflow-y: auto; }
    .files li { display: flex; align-items: center; gap: 10px; padding: 8px 4px; border-bottom: 1px solid var(--line); }
    .files .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .sm { width: 26px; height: 26px; padding: 0; }
  `,
})
export class Batch {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  readonly id = input<string | undefined>(undefined);
  protected readonly bytes = bytes;
  protected readonly pct = pct;
  readonly maxFiles = 50;

  readonly name = signal('');
  readonly queue = signal<Pending[]>([]);
  readonly over = signal(false);
  readonly busy = signal(false);
  readonly uploaded = signal(0);
  readonly problem = signal<Problem | null>(null);
  readonly batch = signal<BatchScan | null>(null);
  readonly sorted = computed(() => [...(this.batch()?.items ?? [])].sort((a, b) =>
    (VERDICT_RANK[a.verdict ?? ''] ?? 5) - (VERDICT_RANK[b.verdict ?? ''] ?? 5) || (b.estimated_rate ?? 0) - (a.estimated_rate ?? 0)));
  private timer: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    inject(DestroyRef).onDestroy(() => clearTimeout(this.timer));
    effect(() => {
      const id = this.id();
      clearTimeout(this.timer);
      this.batch.set(null);
      if (id) this.poll(id);
    });
  }

  ui(v: string) { return VERDICT_UI[v as keyof typeof VERDICT_UI]; }

  private add(files: FileList | null): void {
    if (!files) return;
    const room = this.maxFiles - this.queue().length;
    const next = Array.from(files).slice(0, Math.max(room, 0)).map((file) => ({ file, state: 'waiting' as const, note: '' }));
    this.queue.update((q) => [...q, ...next]);
    if (files.length > room) this.problem.set({ type: 'about:blank', title: `Only ${this.maxFiles} files per batch`, status: 0,
      code: 'CLIENT_LIMIT', detail: 'Extra files were not added.' });
  }
  pick(e: Event): void {
    const input = e.target as HTMLInputElement;
    this.add(input.files);
    input.value = '';
  }
  drop(e: DragEvent): void {
    e.preventDefault();
    this.over.set(false);
    this.add(e.dataTransfer?.files ?? null);
  }
  remove(i: number): void { this.queue.update((q) => q.filter((_, j) => j !== i)); }

  private setState(i: number, state: Pending['state'], note = ''): void {
    this.queue.update((q) => q.map((p, j) => (j === i ? { ...p, state, note } : p)));
  }

  async start(): Promise<void> {
    this.busy.set(true);
    this.problem.set(null);
    this.uploaded.set(0);
    try {
      const b = await firstValueFrom(this.api.createBatch(this.name().trim()));
      let accepted = 0;
      for (let i = 0; i < this.queue().length; i++) {
        this.setState(i, 'uploading');
        try {
          await firstValueFrom(this.api.addBatchFile(b.id, this.queue()[i].file));
          this.setState(i, 'queued');
          accepted++;
        } catch (e) {
          this.setState(i, 'rejected', toProblem(e).title);
        }
        this.uploaded.update((n) => n + 1);
      }
      if (!accepted) throw new Error('None of the files is a supported image or WAV file.');
      await firstValueFrom(this.api.startBatch(b.id));
      this.queue.set([]);
      await this.router.navigate(['/analysis/batch', b.id]);
    } catch (e) {
      this.problem.set(toProblem(e));
    } finally {
      this.busy.set(false);
    }
  }

  private poll(id: string): void {
    this.api.batch(id).subscribe({
      next: (b) => {
        this.batch.set(b);
        if (b.status !== 'SUCCEEDED' && b.status !== 'FAILED') this.timer = setTimeout(() => this.poll(id), POLL_MS);
      },
      error: (e) => this.problem.set(toProblem(e)),
    });
  }
}
