import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { CaseStatus, CaseSummary, Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { ProblemAlert } from '../../shared/problem-alert';
import { STATUS_UI } from './cases-util';

@Component({
  selector: 'app-cases',
  imports: [DatePipe, FormsModule, RouterLink, ProblemAlert],
  template: `
    <div class="panel-header"><div><h1>Cases &amp; Evidence</h1>
      <div class="muted">Register evidence with a fixed SHA-256, analyse it in place, record typed findings and issue
        signed-off PDF/JSON reports. Every access is written to the item's chain of custody.</div></div></div>

    <div class="grid-side">
      <section class="stack">
        @if (canCreate) {
          <form class="panel stack" (ngSubmit)="create()" #f="ngForm">
            <h3>New case</h3>
            <label class="field">Title
              <input type="text" name="title" [(ngModel)]="title" required maxlength="200" /></label>
            <label class="field">Description
              <textarea name="description" [(ngModel)]="description" maxlength="5000" rows="4"
                        placeholder="Scope, origin of the request, legal basis"></textarea></label>
            <button class="btn primary" type="submit" [disabled]="!title.trim() || busy()">Open case</button>
            <div class="muted small">You become the case lead. Add analysts from the case page.</div>
            @if (problem(); as p) { <app-problem [problem]="p" /> }
          </form>
        } @else {
          <div class="panel small muted">
            @if (auth.hasRole('AUDITOR', 'ADMIN')) { Read-only oversight: you can see every case, verify evidence integrity and
              download reports, but cannot add to cases. } @else { Only investigators open cases. }
          </div>
        }
      </section>

      <section class="panel">
        <div class="panel-header">
          <h2>{{ filtered().length }} {{ filtered().length === 1 ? 'case' : 'cases' }}</h2>
          <div class="seg" role="group" aria-label="Filter by status">
            @for (s of filters; track s.id) {
              <button type="button" [class.on]="status() === s.id" (click)="status.set(s.id)">{{ s.label }} <span class="count">{{ count(s.id) }}</span></button>
            }
          </div>
        </div>
        @if (loading()) { <div class="muted">Loading…</div> }
        @else if (!filtered().length) {
          <div class="muted">{{ cases().length ? 'No cases with this status.' : 'No cases yet.' }}</div>
        } @else {
          <table class="data">
            <thead><tr><th>Case</th><th>Title</th><th>Status</th><th>Evidence</th><th>Your role</th><th>Opened</th></tr></thead>
            <tbody>
              @for (c of filtered(); track c.id) {
                <tr class="link" (click)="router.navigate(['/cases', c.id])">
                  <td class="mono"><a [routerLink]="['/cases', c.id]">{{ c.case_number }}</a></td>
                  <td>{{ c.title }}</td>
                  <td><span [class]="'badge ' + ui[c.status].cls">{{ ui[c.status].label }}</span></td>
                  <td class="mono">{{ c.evidence_count }}</td>
                  <td class="small">{{ c.my_role ?? (auth.hasRole('AUDITOR', 'ADMIN') ? 'oversight' : '—') }}</td>
                  <td class="small">{{ c.created_at | date:'yyyy-MM-dd HH:mm' }} · {{ c.created_by.username }}</td>
                </tr>
              }
            </tbody>
          </table>
        }
      </section>
    </div>
  `,
  styles: `
    .grid-side { display: grid; grid-template-columns: minmax(260px, 340px) minmax(0, 1fr); gap: var(--gap); align-items: start; }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    tr.link { cursor: pointer; }
  `,
})
export class Cases {
  protected readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  protected readonly router = inject(Router);
  protected readonly ui = STATUS_UI;
  protected readonly canCreate = this.auth.hasRole('INVESTIGATOR');
  protected readonly filters: { id: CaseStatus | 'ALL'; label: string }[] = [
    { id: 'ALL', label: 'All' }, { id: 'OPEN', label: 'Open' }, { id: 'ON_HOLD', label: 'On hold' }, { id: 'CLOSED', label: 'Closed' }];
  protected readonly cases = signal<CaseSummary[]>([]);
  protected readonly status = signal<CaseStatus | 'ALL'>('ALL');
  protected count(id: CaseStatus | 'ALL'): number {
    return id === 'ALL' ? this.cases().length : this.cases().filter((c) => c.status === id).length;
  }
  protected readonly filtered = computed(() =>
    this.status() === 'ALL' ? this.cases() : this.cases().filter((c) => c.status === this.status()));
  protected readonly loading = signal(true);
  protected readonly busy = signal(false);
  protected readonly problem = signal<Problem | null>(null);
  protected title = '';
  protected description = '';

  constructor() {
    this.api.cases().subscribe({
      next: (r) => { this.cases.set(r.results); this.loading.set(false); },
      error: (e) => { this.problem.set(toProblem(e)); this.loading.set(false); },
    });
  }

  create(): void {
    this.busy.set(true);
    this.problem.set(null);
    this.api.createCase({ title: this.title.trim(), description: this.description }).subscribe({
      next: (c) => this.router.navigate(['/cases', c.id]),
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }
}
