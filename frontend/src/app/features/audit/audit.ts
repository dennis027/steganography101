import { ExportButton } from '../../shared/export-button';
import { DatePipe, JsonPipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../core/api.service';
import { AuditEntry, ChainVerification } from '../../core/models';
import { shortHash } from '../../shared/format';

@Component({
  selector: 'app-audit',
  imports: [DatePipe, JsonPipe, FormsModule, ExportButton],
  template: `
    <div class="panel-header"><div><h1>Audit Log</h1>
      <div class="muted">Append-only, SHA-256 hash-chained record of every security-relevant action.</div></div>
      <div class="row"><app-export-button path="/audit/export.csv" [params]="filters()" />
      <button class="btn" (click)="verify()" [disabled]="verifying()">{{ verifying() ? 'Verifying…' : 'Verify chain integrity' }}</button></div>
    </div>
    @if (verification(); as v) {
      <div class="alert" [class.ok]="v.valid" [class.danger]="!v.valid" role="status">
        @if (v.valid) { <strong>Chain intact.</strong> {{ v.entries_checked }} entries verified. }
        @else { <strong>Chain broken at entry #{{ v.first_broken_seq }}:</strong> {{ v.reason }} }
        <div class="code">head {{ v.head_hash }}</div>
      </div>
    }
    <div class="panel top">
      <div class="row filters">
        <label class="field">Action prefix <input type="search" [(ngModel)]="action" (keyup.enter)="load()" name="a" placeholder="e.g. stego." /></label>
        <label class="field">Actor <input type="search" [(ngModel)]="actor" (keyup.enter)="load()" name="u" /></label>
        <label class="field">Outcome
          <select [(ngModel)]="outcome" (ngModelChange)="load()" name="o"><option value="">All</option>
            <option>SUCCESS</option><option>FAILURE</option><option>DENIED</option></select></label>
        <button class="btn" (click)="load()">Apply</button>
      </div>
      <table class="data">
        <thead><tr><th>#</th><th>Time</th><th>Actor</th><th>Action</th><th>Outcome</th><th>Object</th><th>Details</th><th>Hash</th></tr></thead>
        <tbody>
          @for (e of entries(); track e.seq) {
            <tr>
              <td class="mono">{{ e.seq }}</td>
              <td class="small">{{ e.at | date:'medium' }}</td>
              <td>{{ e.actor_label || 'system' }}<div class="muted small mono">{{ e.actor_ip }}</div></td>
              <td class="mono">{{ e.action }}</td>
              <td><span class="badge" [class.ok]="e.outcome === 'SUCCESS'" [class.danger]="e.outcome === 'DENIED'" [class.warn]="e.outcome === 'FAILURE'">{{ e.outcome }}</span></td>
              <td class="mono small">{{ e.object_type }} {{ short(e.object_id, 8) }}</td>
              <td class="mono small details">{{ e.details | json }}</td>
              <td class="mono small" [title]="e.entry_hash">{{ short(e.entry_hash) }}</td>
            </tr>
          } @empty { <tr><td colspan="8" class="muted">No entries.</td></tr> }
        </tbody>
      </table>
      @if (next()) { <button class="btn top" (click)="more()">Load more</button> }
    </div>
  `,
  styles: `.top { margin-top: 14px; } .filters { margin-bottom: 12px; align-items: flex-end; } .filters .field { width: 180px; }
    .details { max-width: 340px; white-space: pre-wrap; word-break: break-all; }`,
})
export class Audit {
  private readonly api = inject(ApiService);
  protected readonly entries = signal<AuditEntry[]>([]);
  protected readonly next = signal<string | null>(null);
  protected readonly verification = signal<ChainVerification | null>(null);
  protected readonly verifying = signal(false);
  protected action = '';
  protected actor = '';
  protected outcome = '';
  protected readonly short = shortHash;

  constructor() { this.load(); }

  protected filters(): Record<string, string> {
    const p: Record<string, string> = {};
    if (this.action) p['action'] = this.action;
    if (this.actor) p['actor'] = this.actor;
    if (this.outcome) p['outcome'] = this.outcome;
    return p;
  }

  protected load(): void {
    this.api.audit(this.filters()).subscribe((r) => { this.entries.set(r.results); this.next.set(r.next); });
  }
  protected more(): void {
    const n = this.next();
    if (n) this.api.audit({}, n).subscribe((r) => { this.entries.update((e) => [...e, ...r.results]); this.next.set(r.next); });
  }
  protected verify(): void {
    this.verifying.set(true);
    this.api.verifyAudit().subscribe({
      next: (v) => { this.verification.set(v); this.verifying.set(false); this.load(); },
      error: () => this.verifying.set(false),
    });
  }
}
