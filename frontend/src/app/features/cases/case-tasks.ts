import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { CaseMember, CaseTask, EvidenceItem, Problem, TaskPriority, TaskStatus } from '../../core/models';
import { toProblem } from '../../core/problem';
import { ProblemAlert } from '../../shared/problem-alert';

export const TASK_STATUS: Record<TaskStatus, { label: string; cls: string }> = {
  OPEN: { label: 'Open', cls: 'info' }, IN_PROGRESS: { label: 'In progress', cls: 'warn' }, DONE: { label: 'Done', cls: 'ok' },
};

/** Whole days from today to a YYYY-MM-DD due date (negative = overdue). */
export function daysUntil(due: string | null, today = new Date()): number | null {
  if (!due) return null;
  const [y, m, d] = due.split('-').map(Number);
  const a = Date.UTC(y, m - 1, d);
  const b = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  return Math.round((a - b) / 86_400_000);
}

export function dueLabel(t: Pick<CaseTask, 'due_date' | 'status'>, today = new Date()): { text: string; cls: string } | null {
  const n = daysUntil(t.due_date, today);
  if (n === null) return null;
  if (t.status === 'DONE') return { text: `due ${t.due_date}`, cls: '' };
  if (n < 0) return { text: `${-n} d overdue`, cls: 'danger' };
  if (n === 0) return { text: 'due today', cls: 'warn' };
  return { text: n === 1 ? 'due tomorrow' : `due in ${n} d`, cls: '' };
}

@Component({
  selector: 'app-case-tasks',
  imports: [DatePipe, RouterLink, ProblemAlert],
  template: `
    <div class="grid-side">
      @if (writable()) {
        <div class="panel stack">
          <h3>New task</h3>
          <label class="field">Title <input type="text" maxlength="200" [value]="title()" (input)="title.set($any($event.target).value)"
                                           data-testid="task-title" /></label>
          <label class="field">Details (optional)
            <textarea rows="3" maxlength="2000" [value]="details()" (input)="details.set($any($event.target).value)"></textarea></label>
          <div class="two">
            <label class="field">Assignee
              <select [value]="assignee()" (change)="assignee.set($any($event.target).value)" data-testid="task-assignee">
                <option value="">Unassigned</option>
                @for (m of assignable(); track m.user.username) { <option [value]="m.user.username">{{ m.user.display_name }}</option> }
              </select></label>
            <label class="field">Priority
              <select [value]="priority()" (change)="priority.set($any($event.target).value)">
                <option value="LOW">Low</option><option value="NORMAL">Normal</option><option value="HIGH">High</option>
              </select></label>
          </div>
          <div class="two">
            <label class="field">Due date <input type="date" [value]="due()" (input)="due.set($any($event.target).value)" /></label>
            <label class="field">About evidence
              <select [value]="evidenceId()" (change)="evidenceId.set($any($event.target).value)">
                <option value="">None</option>
                @for (e of evidence(); track e.id) { <option [value]="e.id">{{ e.evidence_number }}</option> }
              </select></label>
          </div>
          <button class="btn primary" (click)="create()" [disabled]="!title().trim() || busy()" data-testid="task-create">Add task</button>
        </div>
      }
      <div class="panel" [class.span]="!writable()">
        <div class="panel-header"><h3>Tasks</h3>
          <div class="seg" role="tablist" aria-label="Task filter">
            @for (f of filters; track f.id) {
              <button role="tab" [class.on]="filter() === f.id" [attr.aria-selected]="filter() === f.id" (click)="filter.set(f.id)">
                {{ f.label }} <span class="count">{{ countOf(f.id) }}</span></button>
            }
          </div></div>
        @if (problem(); as p) { <app-problem [problem]="p" /> }
        @if (!shown().length) { <p class="muted">{{ tasks().length ? 'No tasks in this view.' : 'No tasks yet.' }}</p> }
        <ul class="tasks" data-testid="task-list">
          @for (t of shown(); track t.id) {
            <li [class.done]="t.status === 'DONE'">
              <div class="main">
                <div class="row title">
                  @if (t.priority === 'HIGH') { <span class="badge danger">high</span> }
                  <strong>{{ t.title }}</strong>
                  <span class="badge" [class]="statusUi[t.status].cls">{{ statusUi[t.status].label }}</span>
                  @if (dueOf(t); as d) { <span class="badge" [class]="d.cls">{{ d.text }}</span> }
                </div>
                @if (t.details) { <p class="details">{{ t.details }}</p> }
                <div class="muted small">
                  {{ t.assignee ? 'Assigned to ' + t.assignee.display_name : 'Unassigned' }}
                  @if (t.evidence) { · <a [routerLink]="['/evidence', t.evidence.id]">{{ t.evidence.evidence_number }}</a> }
                  · added {{ t.created_at | date:'yyyy-MM-dd' }} by {{ t.created_by.username }}
                  @if (t.completed_at) { · done {{ t.completed_at | date:'yyyy-MM-dd HH:mm' }} by {{ t.completed_by?.username }} }
                </div>
              </div>
              @if (writable()) {
                <div class="actions">
                  <select [value]="t.status" (change)="setStatus(t, $any($event.target).value)" [attr.aria-label]="'Status of ' + t.title"
                          [attr.data-testid]="'task-status-' + $index">
                    <option value="OPEN">Open</option><option value="IN_PROGRESS">In progress</option><option value="DONE">Done</option>
                  </select>
                  @if (canDelete(t)) { <button class="btn ghost small" (click)="remove(t)" [attr.aria-label]="'Delete ' + t.title">Delete</button> }
                </div>
              }
            </li>
          }
        </ul>
      </div>
    </div>
  `,
  styles: `
    .grid-side { display: grid; grid-template-columns: minmax(260px, 360px) minmax(0, 1fr); gap: var(--gap); align-items: start; }
    .span { grid-column: 1 / -1; }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    .stack { display: flex; flex-direction: column; gap: 10px; }
    .two { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
    h3 { margin: 0; }
    .tasks { list-style: none; margin: 0; padding: 0; }
    .tasks li { display: flex; gap: 14px; padding: 12px 2px; border-bottom: 1px solid var(--line); align-items: flex-start; }
    .tasks li.done strong { text-decoration: line-through; color: var(--text-2); }
    .main { flex: 1; min-width: 0; }
    .title { gap: 8px; align-items: center; flex-wrap: wrap; }
    .details { margin: 4px 0; white-space: pre-wrap; color: var(--text-1); }
    .actions { display: flex; gap: 6px; align-items: center; }
    .btn.small { padding: 3px 9px; font-size: 12px; }
  `,
})
export class CaseTasks {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  readonly caseId = input.required<string>();
  readonly writable = input(false);
  readonly manage = input(false);
  readonly members = input<CaseMember[]>([]);
  readonly evidence = input<EvidenceItem[]>([]);
  readonly countChange = output<number>();

  readonly statusUi = TASK_STATUS;
  readonly filters = [{ id: 'open', label: 'Open' }, { id: 'mine', label: 'Mine' }, { id: 'done', label: 'Done' },
    { id: 'all', label: 'All' }] as const;
  readonly tasks = signal<CaseTask[]>([]);
  readonly filter = signal<'open' | 'mine' | 'done' | 'all'>('open');
  readonly busy = signal(false);
  readonly problem = signal<Problem | null>(null);
  readonly title = signal('');
  readonly details = signal('');
  readonly assignee = signal('');
  readonly priority = signal<TaskPriority>('NORMAL');
  readonly due = signal('');
  readonly evidenceId = signal('');

  readonly assignable = computed(() => this.members().filter((m) => m.role_in_case !== 'VIEWER'));
  readonly shown = computed(() => this.tasks().filter((t) => this.matches(t, this.filter())));

  constructor() {
    effect(() => this.load(this.caseId()));
  }

  private me(): string | undefined { return this.auth.user()?.username; }
  private matches(t: CaseTask, f: string): boolean {
    if (f === 'open') return t.status !== 'DONE';
    if (f === 'done') return t.status === 'DONE';
    if (f === 'mine') return t.assignee?.username === this.me() && t.status !== 'DONE';
    return true;
  }
  countOf(f: string): number { return this.tasks().filter((t) => this.matches(t, f)).length; }
  dueOf(t: CaseTask) { return dueLabel(t); }
  canDelete(t: CaseTask): boolean { return this.manage() || t.created_by.username === this.me(); }

  private fail = (e: unknown) => { this.problem.set(toProblem(e)); this.busy.set(false); };

  load(id: string): void {
    this.api.caseTasks(id).subscribe({
      next: (r) => { this.tasks.set(r.results); this.countChange.emit(r.results.filter((t) => t.status !== 'DONE').length); },
      error: this.fail,
    });
  }

  create(): void {
    this.busy.set(true);
    this.problem.set(null);
    this.api.createTask(this.caseId(), {
      title: this.title().trim(), details: this.details().trim(), priority: this.priority(),
      assignee: this.assignee() || null, due_date: this.due() || null, evidence_id: this.evidenceId() || null,
    }).subscribe({
      next: () => {
        this.title.set(''); this.details.set(''); this.due.set(''); this.evidenceId.set('');
        this.busy.set(false);
        this.load(this.caseId());
      },
      error: this.fail,
    });
  }

  setStatus(t: CaseTask, status: TaskStatus): void {
    this.problem.set(null);
    this.api.updateTask(t.id, { status }).subscribe({ next: () => this.load(this.caseId()), error: this.fail });
  }

  remove(t: CaseTask): void {
    if (!confirm(`Delete the task "${t.title}"?`)) return;
    this.api.deleteTask(t.id).subscribe({ next: () => this.load(this.caseId()), error: this.fail });
  }
}
