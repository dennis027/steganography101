import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, DestroyRef, computed, effect, inject, input, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { CustodyEvent, EvidenceDetail, EvidenceOperation, Problem } from '../../core/models';
import { pollOperation } from '../../core/poll';
import { toProblem } from '../../core/problem';
import { bytes } from '../../shared/format';
import { ProblemAlert } from '../../shared/problem-alert';
import { VERDICT_UI } from '../analysis/analysis-util';
import { CUSTODY_UI, canWrite, custodyBreaks } from './cases-util';

@Component({
  selector: 'app-evidence-detail',
  imports: [DatePipe, DecimalPipe, RouterLink, ProblemAlert],
  template: `
    @if (e(); as e) {
      <div class="panel-header">
        <div>
          <div class="muted small"><a routerLink="/cases">Cases</a> /
            <a [routerLink]="['/cases', e.case_id]" class="mono">{{ e.case_number }}</a> / <span class="mono">{{ e.evidence_number }}</span></div>
          <h1>{{ e.file.filename || e.evidence_number }}</h1>
          <div class="row small">
            <span class="badge" data-testid="integrity" [class.ok]="e.integrity_status === 'VERIFIED'"
                  [class.danger]="e.integrity_status === 'MISMATCH'">{{ e.integrity_status }}</span>
            @if (e.last_verified_at) { <span class="muted">last checked {{ e.last_verified_at | date:'yyyy-MM-dd HH:mm:ss' }}</span> }
          </div>
        </div>
        <div class="row">
          <button class="btn" (click)="verify()" [disabled]="busy()">Verify integrity</button>
          @if (e.my_role) { <a class="btn" [href]="api.evidenceDownloadUrl(e.id)" download (click)="afterDownload()">Download original</a> }
        </div>
      </div>
      @for (m of e.hashset_matches ?? []; track m.hashset_id) {
        <div class="alert small" [class]="m.category === 'KNOWN_GOOD' ? 'ok' : m.category === 'KNOWN_BAD' ? 'danger' : 'warn'"
             data-testid="hashset-match">
          <strong>Hash-set match:</strong> identical to an entry in <a [routerLink]="['/hashsets', m.hashset_id]">{{ m.hashset }}</a>
          ({{ m.category === 'KNOWN_BAD' ? 'known bad' : m.category === 'KNOWN_GOOD' ? 'known good' : 'watch list' }}){{ m.label ? ': ' + m.label : '' }}.
          An exact SHA-256 match means the same bytes; record your own assessment as a finding.</div>
      }
      @if (e.integrity_status === 'MISMATCH') {
        <div class="alert danger" role="alert"><strong>The stored original no longer matches its registered SHA-256.</strong>
          It cannot be downloaded or analysed, and any report will flag it. Investigate the storage before relying on this item.</div>
      }
      @if (problem(); as p) { <app-problem [problem]="p" /> }

      <div class="grid-2 top">
        <div class="panel">
          <h3>Registration</h3>
          <dl class="kv">
            <dt>Registered SHA-256</dt><dd data-testid="registered-sha">{{ e.registered_sha256 }}</dd>
            <dt>MD5 (legacy)</dt><dd>{{ e.file.md5 }}</dd>
            <dt>Type</dt><dd>{{ e.file.detected_mime }} · {{ fmtBytes(e.file.size_bytes) }} ({{ e.file.size_bytes | number }} bytes)</dd>
            <dt>Registered</dt><dd>{{ e.registered_at | date:'yyyy-MM-dd HH:mm:ss' }} · {{ e.registered_by.display_name }}</dd>
            <dt>Acquired</dt><dd>{{ e.acquired_at ? (e.acquired_at | date:'yyyy-MM-dd HH:mm') : 'not stated' }}</dd>
          </dl>
          <h3 class="top">Source</h3>
          <p class="src">{{ e.source_description }}</p>
        </div>

        <div class="panel">
          <div class="panel-header"><h3>Analyses</h3>
            @if (write() && analysable()) {
              <div class="row">
                <button class="btn" (click)="analyze('statistical')" [disabled]="busy() || e.integrity_status === 'MISMATCH'">Statistical</button>
                @if (isImage()) {
                  <button class="btn" (click)="analyze('ml')" [disabled]="busy() || e.integrity_status === 'MISMATCH'">ML classifier</button>
                }
              </div>
            }
          </div>
          @if (analysable()) {
            <div class="muted small">Runs on the registered original, never a copy. Each run is logged in the custody chain below.</div>
          } @else {
            <div class="muted small">No detector applies to {{ e.file.media_kind.toLowerCase() }} files: statistical analysis covers
              images and WAV audio, and the ML model covers images.</div>
          }
          @if (running()) { <div class="alert info small top">Analysis {{ running() }}…</div> }
          @if (!e.operations.length) { <div class="muted top">No analyses yet.</div> }
          @else {
            <table class="data top">
              <thead><tr><th>Method</th><th>Result</th><th>By</th><th>When</th></tr></thead>
              <tbody>
                @for (o of e.operations; track o.id) {
                  <tr>
                    <td><a [routerLink]="['/operations', o.id]">{{ o.kind === 'ML_CLASSIFY' ? 'ML classifier' : 'Statistical' }}</a></td>
                    <td [attr.data-testid]="'result-' + o.kind">{{ result(o) }}</td>
                    <td class="small">{{ o.user }}</td>
                    <td class="small">{{ o.created_at | date:'MM-dd HH:mm:ss' }}</td>
                  </tr>
                }
              </tbody>
            </table>
          }
          @if (write()) { <div class="small top"><a [routerLink]="['/cases', e.case_id]">Record a finding on the case →</a></div> }
        </div>
      </div>

      <div class="panel top">
        <div class="panel-header"><h3>Chain of custody</h3>
          @if (breaks().length) { <span class="badge danger">{{ breaks().length }} hash {{ breaks().length === 1 ? 'difference' : 'differences' }}</span> }
          @else { <span class="badge ok">hash consistent across {{ custody().length }} events</span> }
        </div>
        <div class="muted small">Append-only: the database rejects any change to or deletion of these entries.</div>
        <ol class="timeline" data-testid="custody">
          @for (c of custody(); track c.id) {
            <li [class.bad]="c.sha256_at_event !== e.registered_sha256">
              <div class="row"><strong>{{ custodyUi[c.action] ?? c.action }}</strong>
                <span class="muted small">{{ c.at | date:'yyyy-MM-dd HH:mm:ss' }} · {{ c.actor.display_name }}</span>
                @if (c.operation_id) { <a class="small mono" [routerLink]="['/operations', c.operation_id]">operation</a> }
              </div>
              @if (c.notes) { <div class="small">{{ c.notes }}</div> }
              <div class="hash small">{{ c.sha256_at_event }}</div>
            </li>
          }
        </ol>
      </div>
    } @else if (problem(); as p) { <app-problem [problem]="p" /> }
    @else { <div class="muted">Loading…</div> }
  `,
  styles: `
    .top { margin-top: var(--gap); }
    h3 { margin: 0 0 8px; }
    .src { white-space: pre-wrap; margin: 0; }
    .timeline { list-style: none; margin: 12px 0 0; padding: 0 0 0 16px; border-left: 2px solid var(--line-strong); }
    .timeline li { position: relative; padding: 0 0 14px 10px; }
    .timeline li::before { content: ''; position: absolute; left: -23px; top: 4px; width: 10px; height: 10px; border-radius: 50%;
      background: var(--ok); border: 2px solid var(--bg-1); }
    .timeline li.bad::before { background: var(--danger); }
    .timeline li.bad .hash { color: var(--danger); }
  `,
})
export class EvidenceDetailPage {
  readonly id = input.required<string>();
  protected readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly custodyUi = CUSTODY_UI;
  protected readonly fmtBytes = bytes;
  protected readonly e = signal<EvidenceDetail | null>(null);
  protected readonly custody = signal<CustodyEvent[]>([]);
  protected readonly busy = signal(false);
  protected readonly running = signal<string | null>(null);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly write = computed(() => {
    const e = this.e();
    return !!e && canWrite(e.my_role, e.case_status, this.auth.user()?.roles ?? []);
  });
  protected readonly isImage = computed(() => this.e()?.file.media_kind === 'IMAGE');
  protected readonly analysable = computed(() => ['IMAGE', 'AUDIO'].includes(this.e()?.file.media_kind ?? ''));
  protected readonly breaks = computed(() => custodyBreaks(this.custody(), this.e()?.registered_sha256 ?? ''));

  constructor() {
    effect(() => this.load(this.id()));
  }

  load(id: string): void {
    this.api.evidence(id).subscribe({ next: (e) => this.e.set(e), error: (err) => this.problem.set(toProblem(err)) });
    this.api.custody(id).subscribe((r) => this.custody.set(r.results));
  }

  result(o: EvidenceOperation): string {
    if (o.status !== 'SUCCEEDED') return o.status === 'FAILED' ? `Failed ${o.error_code}` : o.status.toLowerCase();
    if (o.kind === 'ML_CLASSIFY' && o.probability !== undefined) return `${(o.probability * 100).toFixed(1)} % · ${o.label}`;
    return o.verdict ? VERDICT_UI[o.verdict].label : '—';
  }

  verify(): void {
    this.busy.set(true);
    this.problem.set(null);
    this.api.verifyEvidence(this.id()).subscribe({
      next: () => { this.busy.set(false); this.load(this.id()); },
      error: (err) => { this.busy.set(false); this.problem.set(toProblem(err)); },
    });
  }

  afterDownload(): void {
    setTimeout(() => this.load(this.id()), 1500);
  }

  analyze(method: 'statistical' | 'ml'): void {
    this.busy.set(true);
    this.problem.set(null);
    this.running.set('queued');
    this.api.analyzeEvidence(this.id(), method).subscribe({
      next: (op) => pollOperation(this.api, op.id).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
        next: (o) => {
          this.running.set(o.status === 'RUNNING' ? 'running' : o.status === 'QUEUED' ? 'queued' : null);
          if (o.status === 'SUCCEEDED' || o.status === 'FAILED') { this.busy.set(false); this.load(this.id()); }
        },
        error: (err) => { this.busy.set(false); this.running.set(null); this.problem.set(toProblem(err)); },
      }),
      error: (err) => { this.busy.set(false); this.running.set(null); this.problem.set(toProblem(err)); },
    });
  }
}
