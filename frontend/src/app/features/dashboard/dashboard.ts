import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { MODULES } from '../../core/modules';
import { Operation } from '../../core/models';

@Component({
  selector: 'app-dashboard',
  imports: [RouterLink, DatePipe],
  template: `
    <div class="panel-header"><div><h1>Dashboard</h1>
      <div class="muted">Welcome, {{ auth.user()?.full_name || auth.user()?.username }}.</div></div></div>

    <div class="grid-4">
      <div class="stat"><div class="label">Operations (recent)</div><div class="value">{{ ops().length }}</div><div class="sub">last {{ ops().length }} shown</div></div>
      <div class="stat"><div class="label">Embeddings</div><div class="value">{{ count('EMBED') }}</div><div class="sub">in recent activity</div></div>
      <div class="stat"><div class="label">Extractions</div><div class="value">{{ count('EXTRACT') }}</div><div class="sub">in recent activity</div></div>
      <div class="stat"><div class="label">Failed</div><div class="value">{{ failed() }}</div><div class="sub">wrong password, corrupt, capacity…</div></div>
    </div>
    <p class="muted small">Platform-wide statistics (investigations, detections, algorithm usage) arrive with the analytics dashboard in phase 11.</p>

    <div class="grid-2 top">
      <div class="panel">
        <div class="panel-header"><h2>Recent operations</h2><a routerLink="/operations" class="small">View all</a></div>
        @if (ops().length === 0) { <p class="muted">No operations yet.</p> }
        <table class="data">
          <tbody>
            @for (o of ops().slice(0, 8); track o.id) {
              <tr>
                <td><a [routerLink]="['/operations', o.id]">{{ o.kind }}</a></td>
                <td><span class="badge" [class.ok]="o.status === 'SUCCEEDED'" [class.danger]="o.status === 'FAILED'">{{ o.status }}</span></td>
                <td class="mono">{{ o.error_code || (o.encrypted ? 'encrypted' : '') }}</td>
                <td class="muted small">{{ o.created_at | date:'medium' }}</td>
              </tr>
            }
          </tbody>
        </table>
      </div>
      <div class="panel">
        <h2>Modules</h2>
        <table class="data">
          <tbody>
            @for (m of modules; track m.path) {
              <tr>
                <td>@if (m.status === 'available') { <a [routerLink]="'/' + m.path">{{ m.label }}</a> } @else { {{ m.label }} }</td>
                <td>@if (m.status === 'available') { <span class="badge ok">Available</span> }
                    @else { <span class="badge planned">Planned · phase {{ m.phase }}</span> }</td>
              </tr>
            }
          </tbody>
        </table>
      </div>
    </div>
  `,
  styles: `.top { margin-top: 16px; }`,
})
export class Dashboard {
  protected readonly auth = inject(AuthService);
  private readonly api = inject(ApiService);
  protected readonly ops = signal<Operation[]>([]);
  protected readonly modules = MODULES;
  protected readonly failed = computed(() => this.ops().filter((o) => o.status === 'FAILED').length);

  constructor() {
    this.api.operations({ page_size: '100' }).subscribe((p) => this.ops.set(p.results));
  }

  protected count(kind: string): number {
    return this.ops().filter((o) => o.kind === kind).length;
  }
}
