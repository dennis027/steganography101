import { Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { CaseTask } from '../../core/models';
import { Icon } from '../../shared/icon';
import { TASK_STATUS, dueLabel } from '../cases/case-tasks';

/** Open case tasks assigned to the signed-in investigator. Hidden when there are none. */
@Component({
  selector: 'app-my-tasks',
  imports: [RouterLink, Icon],
  template: `
    @if (tasks().length) {
      <section class="panel" data-testid="my-tasks">
        <div class="panel-header"><h3><app-icon name="tasks" [size]="16" /> My open tasks</h3>
          <span class="muted small">{{ overdue() ? overdue() + ' overdue · ' : '' }}{{ tasks().length }} open</span></div>
        <ul>
          @for (t of tasks(); track t.id) {
            <li>
              <a [routerLink]="['/cases', t.case_id]" [queryParams]="{ tab: 'tasks' }">{{ t.title }}</a>
              <span class="mono small muted">{{ t.case_number }}</span>
              @if (t.priority === 'HIGH') { <span class="badge danger">high</span> }
              <span class="badge" [class]="statusUi[t.status].cls">{{ statusUi[t.status].label }}</span>
              @if (due(t); as d) { <span class="badge" [class]="d.cls">{{ d.text }}</span> }
            </li>
          }
        </ul>
      </section>
    }
  `,
  styles: `
    h3 { margin: 0; display: flex; gap: 8px; align-items: center; }
    ul { list-style: none; margin: 6px 0 0; padding: 0; }
    li { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 7px 0; border-bottom: 1px solid var(--line); }
    li:last-child { border-bottom: 0; }
    :host { display: block; margin-bottom: var(--gap); }
  `,
})
export class MyTasks {
  readonly statusUi = TASK_STATUS;
  readonly tasks = signal<CaseTask[]>([]);
  readonly overdue = computed(() => this.tasks().filter((t) => (dueLabel(t)?.cls ?? '') === 'danger').length);

  constructor() {
    if (inject(AuthService).hasRole('INVESTIGATOR')) {
      inject(ApiService).myTasks().subscribe({ next: (r) => this.tasks.set(r.results.slice(0, 8)), error: () => this.tasks.set([]) });
    }
  }

  due(t: CaseTask) { return dueLabel(t); }
}
