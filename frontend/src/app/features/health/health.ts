import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { ApiService } from '../../core/api.service';
import { HealthCheck, HealthReport, HealthState, Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { bytes } from '../../shared/format';
import { Icon } from '../../shared/icon';
import { ProblemAlert } from '../../shared/problem-alert';

export const STATE_UI: Record<HealthState, { label: string; cls: string; icon: string }> = {
  ok: { label: 'Healthy', cls: 'ok', icon: 'check' },
  warn: { label: 'Needs attention', cls: 'warn', icon: 'alert' },
  error: { label: 'Problem', cls: 'danger', icon: 'alert' },
};

const REFRESH_MS = 15_000;

/** Human-readable interval, e.g. 3600 -> "1 h". */
export function every(seconds: number): string {
  if (seconds % 86400 === 0) return `${seconds / 86400} d`;
  if (seconds % 3600 === 0) return `${seconds / 3600} h`;
  if (seconds % 60 === 0) return `${seconds / 60} min`;
  return `${seconds} s`;
}

@Component({
  selector: 'app-health',
  imports: [DatePipe, DecimalPipe, Icon, ProblemAlert],
  template: `
    <div class="panel-header"><div><h1>System Health</h1>
      <div class="muted">Live checks of every part of this installation. Refreshes every 15 seconds while this tab is visible.</div></div>
      <div class="row">
        @if (report(); as r) { <span class="muted small">Checked {{ r.checked_at | date:'HH:mm:ss' }}</span> }
        <button class="btn outline" (click)="load()" [disabled]="busy()"><app-icon name="refresh" [size]="16" /> Refresh</button>
      </div></div>
    @if (problem(); as p) { <app-problem [problem]="p" /> }

    @if (report(); as r) {
      <div class="overall panel" [attr.data-state]="r.status" data-testid="health-overall">
        <span class="big badge" [class]="ui[r.status].cls"><app-icon [name]="ui[r.status].icon" [size]="16" /> {{ ui[r.status].label }}</span>
        <span class="muted small">{{ counts().ok }} healthy · {{ counts().warn }} need attention · {{ counts().error }} problem{{ counts().error === 1 ? '' : 's' }}</span>
        <span class="muted small versions">Python {{ r.versions.python }} · Django {{ r.versions.django }} · engine {{ r.versions.engine }}</span>
      </div>

      <div class="grid">
        @for (c of r.checks; track c.name) {
          <section class="panel hc" [attr.data-check]="c.name">
            <div class="panel-header"><h3>{{ c.label }}</h3>
              <span class="badge" [class]="ui[c.status].cls">{{ c.status === 'ok' ? 'ok' : c.status === 'warn' ? 'attention' : 'problem' }}</span></div>
            <p class="summary">{{ c.summary }}</p>
            @switch (c.name) {
              @case ('database') {
                <dl class="kv small"><dt>Size</dt><dd>{{ bytes(c.details['size_bytes']) }}</dd>
                  <dt>Connections</dt><dd>{{ c.details['connections'] }}</dd></dl>
              }
              @case ('redis') {
                <table class="data small"><thead><tr><th>Queue</th><th>Waiting</th></tr></thead><tbody>
                  @for (q of queueList(c); track q.name) { <tr><td class="mono">{{ q.name }}</td><td>{{ q.n | number }}</td></tr> }
                </tbody></table>
                <p class="muted small">Redis memory {{ bytes(c.details['used_memory_bytes']) }} · {{ c.details['clients'] }} clients</p>
              }
              @case ('workers') {
                @for (w of c.details['workers']; track w) { <div class="mono small">{{ w }}</div> }
                @empty { <p class="small">Start the worker container; queued jobs will wait until one runs.</p> }
              }
              @case ('scheduler') {
                <div class="scroll"><table class="data small"><thead><tr><th>Job</th><th>Every</th><th>Last run</th></tr></thead><tbody>
                  @for (j of c.details['jobs']; track j.task) {
                    <tr><td class="mono">{{ j.task }}</td><td>{{ every(j.interval_seconds) }}</td>
                      <td><span class="badge" [class]="stateCls(j.status)">{{ j.note }}</span>
                        @if (j.last_run) { <div class="muted">{{ j.last_run | date:'MMM d, HH:mm' }}</div> }</td></tr>
                  }
                </tbody></table></div>
              }
              @case ('storage') {
                <div class="meter" role="meter" [attr.aria-valuenow]="usedPct(c)" aria-valuemin="0" aria-valuemax="100"
                     [attr.aria-label]="'Disk used ' + usedPct(c) + ' %'"><span [style.width.%]="usedPct(c)"></span></div>
                <p class="muted small">{{ bytes(c.details['disk_free_bytes']) }} free of {{ bytes(c.details['disk_total_bytes']) }} ·
                  {{ bytes(c.details['stored_bytes']) }} in the content store</p>
              }
              @case ('operations') {
                <dl class="kv small">
                  @for (s of statusList(c); track s.k) { <dt>{{ s.k.toLowerCase() }}</dt><dd>{{ s.v | number }}</dd> }
                  <dt>Stuck</dt><dd>{{ c.details['stuck'] }}</dd></dl>
              }
              @case ('security') {
                @if (c.details['admins_without_2fa']?.length) {
                  <p class="small">Without 2FA: <span class="mono">{{ c.details['admins_without_2fa'].join(', ') }}</span></p>
                }
                <p class="muted small">{{ c.details['active_sessions'] }} signed-in session(s) · {{ c.details['locked_accounts'] }} locked</p>
              }
              @case ('audit') {
                <p class="muted small mono wrap">head {{ (c.details['head_hash'] || '').slice(0, 24) }}…</p>
              }
            }
            <p class="muted tiny">checked in {{ c.latency_ms | number:'1.0-1' }} ms</p>
          </section>
        }
      </div>
    } @else if (!problem()) { <div class="panel muted">Running checks…</div> }
  `,
  styles: `
    .overall { display: flex; gap: 16px; align-items: center; flex-wrap: wrap; margin-bottom: var(--gap); }
    .big { font-size: 14px; padding: 6px 12px; display: inline-flex; gap: 6px; align-items: center; }
    .versions { margin-left: auto; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: var(--gap); }
    .hc { display: flex; flex-direction: column; min-width: 0; }
    .hc h3 { margin: 0; }
    .hc .scroll { overflow-x: auto; }
    .hc .mono { word-break: break-all; }
    .summary { margin: 6px 0 10px; }
    .tiny { font-size: 11px; margin: 8px 0 0; }
    .meter { height: 8px; border-radius: 4px; background: var(--bg-3); overflow: hidden; }
    .meter span { display: block; height: 100%; background: var(--accent); border-radius: 0 4px 4px 0; }
    .wrap { word-break: break-all; }
  `,
})
export class Health {
  private readonly api = inject(ApiService);
  readonly ui = STATE_UI;
  readonly bytes = bytes;
  readonly every = every;
  readonly report = signal<HealthReport | null>(null);
  readonly busy = signal(false);
  readonly problem = signal<Problem | null>(null);
  readonly counts = computed(() => {
    const c = { ok: 0, warn: 0, error: 0 };
    for (const x of this.report()?.checks ?? []) c[x.status]++;
    return c;
  });
  private timer: ReturnType<typeof setInterval>;

  constructor() {
    this.load();
    this.timer = setInterval(() => { if (document.visibilityState === 'visible') this.load(); }, REFRESH_MS);
    inject(DestroyRef).onDestroy(() => clearInterval(this.timer));
  }

  load(): void {
    if (this.busy()) return;
    this.busy.set(true);
    this.api.health().subscribe({
      next: (r) => { this.report.set(r); this.problem.set(null); this.busy.set(false); },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }

  stateCls(s: string): string { return STATE_UI[s as HealthState]?.cls ?? ''; }
  queueList(c: HealthCheck) { return Object.entries(c.details['queues'] ?? {}).map(([name, n]) => ({ name, n: n as number })); }
  statusList(c: HealthCheck) { return Object.entries(c.details['last_24h'] ?? {}).map(([k, v]) => ({ k, v: v as number })); }
  usedPct(c: HealthCheck): number {
    const t = c.details['disk_total_bytes'] as number;
    return t ? Math.round(100 * (1 - (c.details['disk_free_bytes'] as number) / t)) : 0;
  }
}
