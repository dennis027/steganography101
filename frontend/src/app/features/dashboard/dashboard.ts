import { DatePipe, DecimalPipe, PercentPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { DashboardData, KeyCount, Operation, Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { GettingStarted } from './getting-started';
import { MyTasks } from './my-tasks';
import { Icon } from '../../shared/icon';
import { ProblemAlert } from '../../shared/problem-alert';
import { VERDICT_UI } from '../analysis/analysis-util';
import { DayBar, KIND_LABEL, SERIES, dayBars, niceScale, share, topRounded } from './dashboard-util';

const W = 1080;
const H = 200;

@Component({
  selector: 'app-dashboard',
  imports: [RouterLink, DatePipe, DecimalPipe, PercentPipe, Icon, ProblemAlert, GettingStarted, MyTasks],
  template: `
    <div class="panel-header"><div><h1>Dashboard</h1>
      <div class="muted">Welcome, {{ auth.user()?.full_name || auth.user()?.username }}.
        @if (d(); as d) {
          <span data-testid="scope">{{ d.scope === 'platform' ? 'Platform-wide figures' : 'Your own activity' }}</span>,
          last {{ d.window_days }} days, computed {{ d.generated_at | date:'HH:mm:ss' }}.
        }</div></div></div>
    <app-getting-started />
    <app-my-tasks />
    @if (problem(); as p) { <app-problem [problem]="p" /> }

    @if (d(); as d) {
      <div class="grid-4">
        <div class="stat"><span class="tile"><app-icon name="activity" [size]="22" /></span><div><div class="label">Operations</div>
          <div class="value" data-testid="stat-ops">{{ d.operations.window | number }}</div>
          <div class="sub">{{ d.operations.total | number }} all time</div></div></div>
        <div class="stat"><span class="tile pink"><app-icon name="alert" [size]="22" /></span><div><div class="label">Failed</div>
          <div class="value" data-testid="stat-failed">{{ d.operations.failed_window | number }}</div>
          <div class="sub">{{ share(d.operations.failed_window, d.operations.window) | percent:'1.0-1' }} of operations</div></div></div>
        @if (d.cases; as c) {
          <div class="stat"><span class="tile purple"><app-icon name="cases" [size]="22" /></span><div><div class="label">Open cases</div>
            <div class="value" data-testid="stat-cases">{{ c.open }}</div>
            <div class="sub">{{ c.on_hold }} on hold · {{ c.closed }} closed</div></div></div>
          <div class="stat"><span class="tile green"><app-icon name="file" [size]="22" /></span><div><div class="label">Evidence items</div>
            <div class="value">{{ c.evidence }}</div>
            <div class="sub">@if (c.integrity_mismatches) { <span class="bad">⚠ {{ c.integrity_mismatches }} hash mismatch</span> }
              @else { hashes match · {{ c.reports }} reports }</div></div></div>
        } @else {
          <div class="stat"><span class="tile purple"><app-icon name="image" [size]="22" /></span><div><div class="label">Embeddings</div>
            <div class="value">{{ embeds() }}</div><div class="sub">image, audio and video</div></div></div>
          <div class="stat"><span class="tile green"><app-icon name="analysis" [size]="22" /></span><div><div class="label">Analyses</div>
            <div class="value">{{ analyses() }}</div><div class="sub">statistical and ML</div></div></div>
        }
      </div>

      <div class="panel top">
        <div class="panel-header">
          <div><h2>Operations per day</h2><div class="muted small">Last {{ d.operations.daily.length }} days</div></div>
          <div class="row">
            <div class="legend small" aria-hidden="true">
              <span><i [style.background]="series.completed"></i>Completed</span>
              <span><i [style.background]="series.failed"></i>Failed</span>
            </div>
            <div class="seg" role="group" aria-label="View">
              <button type="button" [class.on]="!asTable()" (click)="asTable.set(false)">Chart</button>
              <button type="button" [class.on]="asTable()" (click)="asTable.set(true)">Table</button>
            </div>
          </div>
        </div>
        @if (asTable()) {
          <table class="data" data-testid="daily-table">
            <thead><tr><th>Date</th><th class="num">Operations</th><th class="num">Failed</th></tr></thead>
            <tbody>@for (b of bars(); track b.date) {
              <tr><td class="mono">{{ b.date }}</td><td class="num">{{ b.total }}</td><td class="num">{{ b.failed }}</td></tr>
            }</tbody>
          </table>
        } @else {
          <div class="chart" (mouseleave)="hover.set(null)">
            <svg [attr.viewBox]="'-32 -8 ' + (w + 40) + ' ' + (h + 30)" role="img" data-testid="daily-chart"
                 [attr.aria-label]="'Operations per day over the last ' + d.operations.daily.length + ' days; ' + d.operations.window + ' in the window. Switch to Table for values.'">
              @for (t of scale().ticks; track t) {
                <line class="grid" x1="0" [attr.x2]="w" [attr.y1]="y(t)" [attr.y2]="y(t)" />
                <text class="tick" x="-8" [attr.y]="y(t) + 4" text-anchor="end">{{ t }}</text>
              }
              @for (b of bars(); track b.date; let i = $index) {
                <rect class="hit" [attr.x]="b.x - 4" y="0" [attr.width]="b.w + 8" [attr.height]="h"
                      (mouseenter)="hover.set(b)" />
                @if (b.hCompleted) { <path [attr.d]="path(b.x, b.yCompleted, b.w, b.hCompleted, !b.failed)" [style.fill]="series.completed" /> }
                @if (b.hFailed) { <path [attr.d]="path(b.x, b.yFailed, b.w, b.hFailed, true)" [style.fill]="series.failed" /> }
                @if (i % 2 === (bars().length - 1) % 2) {
                  <text class="tick" [attr.x]="b.x + b.w / 2" [attr.y]="h + 18" text-anchor="middle">{{ b.label }}</text>
                }
              }
              <line class="axis" x1="0" [attr.x2]="w" [attr.y1]="h" [attr.y2]="h" />
            </svg>
            @if (hover(); as b) {
              <div class="tip" [style.left.%]="(b.x + b.w / 2) / w * 100" data-testid="chart-tip">
                <div class="mono">{{ b.date }}</div>
                <div><i [style.background]="series.completed"></i>Completed <strong>{{ b.completed }}</strong></div>
                <div><i [style.background]="series.failed"></i>Failed <strong>{{ b.failed }}</strong></div>
              </div>
            }
          </div>
        }
      </div>

      <div class="grid-3 top">
        <div class="panel">
          <h3>By operation type</h3>
          @if (!d.operations.by_kind.length) { <div class="muted small">Nothing in this window.</div> }
          <ul class="bars">@for (k of d.operations.by_kind; track k.key) {
            <li><span class="name">{{ kindLabel(k.key) }}</span>
              <span class="track"><span class="fill" [style.width.%]="share(k.count, maxOf(d.operations.by_kind)) * 100"></span></span>
              <span class="val">{{ k.count }}@if (k.failed) { <span class="muted"> · {{ k.failed }} failed</span> }</span></li>
          }</ul>
        </div>
        <div class="panel">
          <h3>Embedding algorithms</h3>
          @if (!d.operations.algorithms.length) { <div class="muted small">No successful embeddings in this window.</div> }
          <ul class="bars">@for (k of d.operations.algorithms; track k.key) {
            <li><span class="name mono">{{ k.key }}</span>
              <span class="track"><span class="fill" [style.width.%]="share(k.count, maxOf(d.operations.algorithms)) * 100"></span></span>
              <span class="val">{{ k.count }}</span></li>
          }</ul>
        </div>
        <div class="panel">
          <h3>Failure reasons</h3>
          @if (!d.operations.errors.length) { <div class="muted small">No failures in this window.</div> }
          <table class="data">@for (e of d.operations.errors; track e.key) {
            <tr><td class="mono">{{ e.key }}</td><td class="num">{{ e.count }}</td></tr>
          }</table>
        </div>
      </div>

      <div class="grid-2 top">
        <div class="panel">
          <h3>Steganalysis outcomes</h3>
          <div class="muted small">Graded verdicts are indications, not proof; see each operation for its evidence.</div>
          @if (!d.analysis.verdicts.length && !d.analysis.ml_labels.length) { <div class="muted small top">No analyses in this window.</div> }
          <table class="data top">
            @for (v of d.analysis.verdicts; track v.key) {
              <tr><td>Statistical</td><td><span [class]="'badge ' + (verdictUi[v.key]?.cls ?? '')">{{ verdictUi[v.key]?.label ?? v.key }}</span></td><td class="num">{{ v.count }}</td></tr>
            }
            @for (v of d.analysis.ml_labels; track v.key) {
              <tr><td>ML classifier</td><td>{{ v.key }}</td><td class="num">{{ v.count }}</td></tr>
            }
          </table>
        </div>
        <div class="panel">
          <div class="panel-header"><h3>Recent operations</h3><a routerLink="/operations" class="small">View all</a></div>
          @if (!ops().length) { <p class="muted">No operations yet.</p> }
          <table class="data">
            <tbody>
              @for (o of ops(); track o.id) {
                <tr>
                  <td><a [routerLink]="['/operations', o.id]">{{ kindLabel(o.kind) }}</a></td>
                  <td><span class="badge" [class.ok]="o.status === 'SUCCEEDED'" [class.danger]="o.status === 'FAILED'">{{ o.status }}</span></td>
                  <td class="mono small">{{ o.error_code }}</td>
                  <td class="muted small">{{ o.created_at | date:'MM-dd HH:mm' }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      </div>
    } @else if (!problem()) { <div class="muted">Loading…</div> }
  `,
  styles: `
    .top { margin-top: var(--gap); }
    h3 { margin: 0 0 8px; }
    .grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--gap); }
    @media (max-width: 1100px) { .grid-3 { grid-template-columns: 1fr; } }
    .bad { color: var(--danger); }
    .legend { display: flex; gap: 14px; color: var(--text-1); }
    .legend i, .tip i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; }
    .chart { position: relative; }
    svg { width: 100%; height: auto; display: block; }
    .grid { stroke: var(--line); stroke-width: 1; }
    .axis { stroke: var(--line-strong); stroke-width: 1; }
    .tick { fill: var(--text-2); font-size: 11px; font-family: var(--font-ui); }
    .hit { fill: transparent; }
    svg path, svg text { pointer-events: none; }
    .hit:hover { fill: var(--text-0); fill-opacity: .05; }
    .tip { position: absolute; top: 0; transform: translateX(-50%); background: var(--bg-3); border: 1px solid var(--line-strong);
      border-radius: var(--radius); padding: 6px 10px; font-size: 12px; pointer-events: none; white-space: nowrap; box-shadow: var(--shadow); }
    .bars { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
    .bars li { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) auto; gap: 10px; align-items: center; font-size: 13px; }
    .bars .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .track { height: 8px; background: var(--bg-3); border-radius: 4px; overflow: hidden; }
    .fill { display: block; height: 100%; background: ${SERIES.completed}; border-radius: 0 4px 4px 0; }
    .val { color: var(--text-0); font-variant-numeric: tabular-nums; }
    .num { text-align: right; font-variant-numeric: tabular-nums; }
  `,
})
export class Dashboard {
  protected readonly auth = inject(AuthService);
  private readonly api = inject(ApiService);
  protected readonly d = signal<DashboardData | null>(null);
  protected readonly ops = signal<Operation[]>([]);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly hover = signal<DayBar | null>(null);
  protected readonly asTable = signal(false);
  protected readonly series = SERIES;
  protected readonly verdictUi = VERDICT_UI as Record<string, { label: string; cls: string }>;
  protected readonly share = share;
  protected readonly w = W;
  protected readonly h = H;
  protected readonly scale = computed(() => niceScale(Math.max(0, ...(this.d()?.operations.daily ?? []).map((x) => x.count))));
  protected readonly bars = computed(() => dayBars(this.d()?.operations.daily ?? [], W, H, this.scale().max));
  protected readonly embeds = computed(() => this.sum(['EMBED', 'AUDIO_EMBED', 'VIDEO_EMBED']));
  protected readonly analyses = computed(() => this.sum(['ANALYZE_IMAGE', 'ANALYZE_AUDIO', 'ML_CLASSIFY']));

  constructor() {
    this.api.dashboard().subscribe({ next: (d) => this.d.set(d), error: (e) => this.problem.set(toProblem(e)) });
    this.api.operations({ page_size: '6' }).subscribe((p) => this.ops.set(p.results.slice(0, 6)));
  }

  protected y(v: number): number {
    return H - (v / this.scale().max) * H;
  }

  protected path(x: number, y: number, w: number, h: number, rounded: boolean): string {
    return rounded ? topRounded(x, y, w, h) : `M${x},${y}h${w}v${h}h${-w}Z`;
  }

  protected kindLabel(k: string): string {
    return KIND_LABEL[k] ?? k;
  }

  protected maxOf(rows: KeyCount[]): number {
    return Math.max(1, ...rows.map((r) => r.count));
  }

  private sum(kinds: string[]): number {
    return (this.d()?.operations.by_kind ?? []).filter((k) => kinds.includes(k.key)).reduce((a, k) => a + k.count, 0);
  }
}
