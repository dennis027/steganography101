import { ExportButton } from '../../shared/export-button';
import { DatePipe, JsonPipe } from '@angular/common';
import { Component, effect, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { Operation } from '../../core/models';
import { bytes } from '../../shared/format';

@Component({
  selector: 'app-operations',
  imports: [RouterLink, DatePipe, FormsModule, ExportButton],
  template: `
    <div class="panel-header"><div><h1>Operations History</h1>
      <div class="muted">Every embedding and extraction, with file hashes and outcomes. Passwords are never recorded.</div></div>
      <app-export-button path="/operations/export.csv" [params]="filters()" /></div>
    <div class="panel">
      <div class="row filters">
        <label class="field">Kind
          <select [(ngModel)]="kind" (ngModelChange)="load()" name="kind">
            <option value="">All</option><option>EMBED</option><option>EXTRACT</option>
          </select></label>
        <label class="field">Status
          <select [(ngModel)]="status" (ngModelChange)="load()" name="status">
            <option value="">All</option><option>SUCCEEDED</option><option>FAILED</option>
          </select></label>
      </div>
      <table class="data">
        <thead><tr><th>When</th><th>Kind</th><th>Algorithm</th><th>Status</th><th>Detail</th><th>User</th><th>Duration</th></tr></thead>
        <tbody>
          @for (o of ops(); track o.id) {
            <tr>
              <td class="small">{{ o.created_at | date:'medium' }}</td>
              <td><a [routerLink]="['/operations', o.id]">{{ o.kind }}</a></td>
              <td class="mono">{{ o.algorithm_id || 'auto' }}</td>
              <td><span class="badge" [class.ok]="o.status === 'SUCCEEDED'" [class.danger]="o.status === 'FAILED'">{{ o.status }}</span></td>
              <td class="mono">{{ o.error_code || (o.encrypted ? 'encrypted' : 'plaintext') }}</td>
              <td>{{ o.user }}</td>
              <td class="mono">{{ o.duration_ms ?? '—' }} ms</td>
            </tr>
          } @empty { <tr><td colspan="7" class="muted">No operations match.</td></tr> }
        </tbody>
      </table>
      @if (next()) { <button class="btn top" (click)="more()">Load more</button> }
    </div>
  `,
  styles: `.filters { margin-bottom: 12px; } .filters .field { width: 180px; } .top { margin-top: 12px; }`,
})
export class Operations {
  private readonly api = inject(ApiService);
  protected readonly ops = signal<Operation[]>([]);
  protected readonly next = signal<string | null>(null);
  protected kind = '';
  protected status = '';

  constructor() { this.load(); }

  protected filters(): Record<string, string> {
    const params: Record<string, string> = {};
    if (this.kind) params['kind'] = this.kind;
    if (this.status) params['status'] = this.status;
    return params;
  }

  protected load(): void {
    this.api.operations(this.filters()).subscribe((p) => { this.ops.set(p.results); this.next.set(p.next); });
  }

  protected more(): void {
    const n = this.next();
    if (n) this.api.operations({}, n).subscribe((p) => { this.ops.update((o) => [...o, ...p.results]); this.next.set(p.next); });
  }
}

@Component({
  selector: 'app-operation-detail',
  imports: [RouterLink, DatePipe, JsonPipe],
  template: `
    @if (op(); as o) {
      <div class="panel-header"><div><h1>{{ o.kind }} operation</h1><div class="mono muted small">{{ o.id }}</div></div>
        @if (o.kind === 'BATCH_SCAN') { <a class="btn outline" [routerLink]="['/analysis/batch', o.id]">Open batch results</a> }
        <span class="badge" [class.ok]="o.status === 'SUCCEEDED'" [class.danger]="o.status === 'FAILED'">{{ o.status }}</span></div>
      <div class="grid-2">
        <div class="panel">
          <h3>Summary</h3>
          <dl class="kv">
            <dt>User</dt><dd>{{ o.user }}</dd>
            <dt>Algorithm</dt><dd>{{ o.algorithm_id || 'auto-detect' }}</dd>
            <dt>Encrypted</dt><dd>{{ o.encrypted ? 'yes' : 'no' }}</dd>
            <dt>Started</dt><dd>{{ o.started_at | date:'medium' }}</dd>
            <dt>Finished</dt><dd>{{ o.finished_at | date:'medium' }}</dd>
            <dt>Duration</dt><dd>{{ o.duration_ms ?? '—' }} ms</dd>
            @if (o.error_code) { <dt>Error</dt><dd>{{ o.error_code }}: {{ o.error_message }}</dd> }
          </dl>
          <h3 class="top">Parameters (secret-free)</h3>
          <pre class="json">{{ o.params | json }}</pre>
        </div>
        <div class="panel">
          <h3>Files</h3>
          <table class="data">
            <thead><tr><th>Use</th><th>Name</th><th>SHA-256</th><th>Size</th></tr></thead>
            <tbody>
              @for (f of o.files; track f.file_id) {
                <tr><td>{{ f.use }}</td><td>{{ f.filename || '—' }}</td><td class="mono hash">{{ f.sha256 }}</td><td class="mono">{{ fmt(f.size_bytes) }}</td></tr>
              }
            </tbody>
          </table>
          <h3 class="top">Result summary</h3>
          <pre class="json">{{ o.result_summary | json }}</pre>
        </div>
      </div>
    } @else { <p class="muted">Loading…</p> }
    <p><a routerLink="/operations">← All operations</a></p>
  `,
  styles: `.json { background: var(--bg-0); border: 1px solid var(--line); border-radius: var(--radius); padding: 10px;
    font-family: var(--font-mono); font-size: 12px; max-height: 360px; overflow: auto; } .top { margin-top: 14px; }`,
})
export class OperationDetail {
  private readonly api = inject(ApiService);
  readonly id = input.required<string>();
  protected readonly op = signal<Operation | null>(null);
  protected readonly fmt = bytes;
  constructor() {
    effect(() => { this.api.operation(this.id()).subscribe((o) => this.op.set(o)); });
  }
}
