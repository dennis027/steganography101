import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { Problem, TimelineEvent } from '../../core/models';
import { toProblem } from '../../core/problem';
import { Icon } from '../../shared/icon';
import { ProblemAlert } from '../../shared/problem-alert';

export const KIND_META: Record<string, { label: string; icon: string }> = {
  case: { label: 'Case', icon: 'cases' }, member: { label: 'Members', icon: 'users' },
  evidence: { label: 'Evidence', icon: 'file' }, custody: { label: 'Custody', icon: 'lock' },
  analysis: { label: 'Analyses', icon: 'analysis' }, finding: { label: 'Findings', icon: 'check' },
  report: { label: 'Reports', icon: 'audit' }, task: { label: 'Tasks', icon: 'tasks' },
  comment: { label: 'Discussion', icon: 'chat' }, hashset: { label: 'Hash matches', icon: 'hash' },
};

/** Group events by calendar day (local time), keeping the newest-first order. */
export function byDay(events: TimelineEvent[]): { day: string; events: TimelineEvent[] }[] {
  const out: { day: string; events: TimelineEvent[] }[] = [];
  for (const e of events) {
    const d = new Date(e.at);
    const day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    const last = out[out.length - 1];
    if (last && last.day === day) last.events.push(e);
    else out.push({ day, events: [e] });
  }
  return out;
}

@Component({
  selector: 'app-case-timeline',
  imports: [DatePipe, RouterLink, Icon, ProblemAlert],
  template: `
    <div class="panel">
      <div class="panel-header"><div><h3>Activity timeline</h3>
        <div class="muted small">Assembled from the case's own records: audit log, custody, analyses, findings, reports,
          tasks and discussion. Newest first.</div></div></div>
      <div class="chips" role="group" aria-label="Show event types">
        @for (k of kinds; track k) {
          <button type="button" class="chip" [class.on]="selected().has(k)" [attr.aria-pressed]="selected().has(k)" (click)="toggle(k)">
            <app-icon [name]="meta[k].icon" [size]="14" />{{ meta[k].label }}</button>
        }
        @if (selected().size) { <button type="button" class="chip clear" (click)="clear()">Show all</button> }
      </div>
      @if (problem(); as p) { <app-problem [problem]="p" /> }
      @if (!events().length) { <p class="muted">{{ loading() ? 'Loading…' : 'Nothing to show.' }}</p> }
      @for (g of days(); track g.day) {
        <h4 class="day">{{ g.day }}</h4>
        <ol class="tl" data-testid="timeline">
          @for (e of g.events; track $index) {
            <li>
              <span class="dot" [attr.data-kind]="e.kind"><app-icon [name]="iconFor(e.kind)" [size]="14" /></span>
              <div class="what">
                <div>@if (e.link) { <a [routerLink]="e.link">{{ e.title }}</a> } @else { {{ e.title }} }</div>
                @if (e.detail) { <div class="detail muted small">{{ e.detail }}</div> }
                <div class="muted small">{{ e.at | date:'HH:mm:ss' }}@if (e.actor) { · {{ e.actor }} }</div>
              </div>
            </li>
          }
        </ol>
      }
    </div>
  `,
  styles: `
    h3 { margin: 0; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 6px; }
    .chip { display: inline-flex; gap: 6px; align-items: center; border: 1px solid var(--line); background: var(--bg-1);
      color: var(--text-1); border-radius: 999px; padding: 4px 10px; font: inherit; font-size: 12.5px; cursor: pointer; }
    .chip.on { background: var(--accent-dim); color: var(--accent-text); border-color: var(--accent); }
    .chip.clear { border-style: dashed; }
    .day { margin: 18px 0 6px; font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--text-2); }
    .tl { list-style: none; margin: 0; padding: 0 0 0 14px; border-left: 2px solid var(--line); }
    .tl li { position: relative; display: flex; gap: 10px; padding: 6px 0 10px 14px; }
    .dot { position: absolute; left: -26px; top: 6px; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center;
      background: var(--bg-1); border: 2px solid var(--line); color: var(--text-1); }
    .dot[data-kind=hashset], .dot[data-kind=finding] { border-color: var(--accent); color: var(--accent-text); }
    .detail { white-space: pre-wrap; word-break: break-word; max-width: 760px; }
  `,
})
export class CaseTimeline {
  private readonly api = inject(ApiService);
  readonly caseId = input.required<string>();
  readonly meta = KIND_META;
  readonly kinds = Object.keys(KIND_META);
  readonly selected = signal(new Set<string>());
  readonly events = signal<TimelineEvent[]>([]);
  readonly loading = signal(true);
  readonly problem = signal<Problem | null>(null);
  readonly days = computed(() => byDay(this.events()));

  constructor() {
    effect(() => this.load(this.caseId(), [...this.selected()]));
  }

  iconFor(kind: string): string { return KIND_META[kind]?.icon ?? 'file'; }

  toggle(k: string): void {
    this.selected.update((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  }
  clear(): void { this.selected.set(new Set()); }

  load(id: string, kinds: string[]): void {
    this.loading.set(true);
    this.api.caseTimeline(id, kinds).subscribe({
      next: (r) => { this.events.set(r.results); this.loading.set(false); },
      error: (e) => { this.problem.set(toProblem(e)); this.loading.set(false); },
    });
  }
}
