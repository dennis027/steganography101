import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { AdminUser, Problem, Role, SystemInfo } from '../../core/models';
import { toProblem } from '../../core/problem';
import { bytes } from '../../shared/format';
import { ProblemAlert } from '../../shared/problem-alert';

type Tab = 'users' | 'system';

@Component({
  selector: 'app-settings',
  imports: [DatePipe, DecimalPipe, FormsModule, ProblemAlert],
  template: `
    <div class="panel-header"><div><h1>System Settings</h1>
      <div class="muted">User accounts and roles, and the limits currently in force. Every change here is written to the audit log;
        passwords never are.</div></div></div>

    <div class="seg" role="tablist" aria-label="Section">
      <button type="button" role="tab" [class.on]="tab() === 'users'" [attr.aria-selected]="tab() === 'users'" (click)="tab.set('users'); problem.set(null)">Users &amp; roles</button>
      <button type="button" role="tab" [class.on]="tab() === 'system'" [attr.aria-selected]="tab() === 'system'" (click)="openSystem()">Limits &amp; system</button>
    </div>
    @if (problem(); as p) { <div class="top"><app-problem [problem]="p" /></div> }
    @if (notice()) { <div class="alert ok small top" role="status">{{ notice() }}</div> }

    @if (tab() === 'users') {
      <div class="grid-side top">
        <form class="panel stack" (ngSubmit)="create()" data-testid="new-user">
          <h3>New user</h3>
          <label class="field">Username <input type="text" name="username" [(ngModel)]="nu.username" required autocomplete="off" /></label>
          <label class="field">Full name <input type="text" name="full_name" [(ngModel)]="nu.full_name" /></label>
          <label class="field">Email <input name="email" type="email" [(ngModel)]="nu.email" /></label>
          <fieldset class="roles"><legend>Roles</legend>
            @for (r of roles(); track r.id) {
              <label class="check"><input type="checkbox" [checked]="nu.roles.includes(r.id)" (change)="toggle(nu.roles, r.id)" />
                {{ r.label }}</label>
            }
          </fieldset>
          <label class="field">Initial password
            <input name="password" type="password" [(ngModel)]="nu.password" autocomplete="new-password" /></label>
          <div class="muted small">At least 12 characters; checked against the password policy. Share it out of band.</div>
          <button class="btn primary" type="submit" [disabled]="busy() || !nu.username || !nu.roles.length || !nu.password">Create user</button>
        </form>

        <section class="panel">
          <h2>{{ users().length }} users</h2>
          <div class="scroll"><table class="data" data-testid="users">
            <thead><tr><th>User</th><th>Roles</th><th>Status</th><th>Last sign-in</th><th></th></tr></thead>
            <tbody>
              @for (u of users(); track u.id) {
                <tr [class.inactive]="!u.is_active" [attr.data-user]="u.username">
                  <td><div class="who"><span class="avatar" aria-hidden="true">{{ initials(u) }}</span>
                    <div class="cell"><strong>{{ u.full_name || u.username }}@if (u.id === me()) { <span class="muted small"> (you)</span> }</strong>
                      <span>{{ u.username }}@if (u.email) { · {{ u.email }} }</span></div></div></td>
                  <td>
                    @if (editing() === u.id) {
                      <div class="roles-inline">
                        @for (r of roles(); track r.id) {
                          <label class="check small"><input type="checkbox" [checked]="draft().includes(r.id)" (change)="toggleDraft(r.id)" />{{ r.label }}</label>
                        }
                      </div>
                      <div class="row small"><button class="btn" type="button" (click)="saveRoles(u)" [disabled]="busy() || !draft().length">Save roles</button>
                        <button class="btn ghost" type="button" (click)="editing.set(null)">Cancel</button></div>
                    } @else {
                      @for (r of u.roles; track r) { <span class="badge accent">{{ roleLabel(r) }}</span> }
                    }
                  </td>
                  <td>@if (!u.is_active) { <span class="badge planned">Inactive</span> }
                      @else if (u.locked) { <span class="badge warn">Locked</span> }
                      @else { <span class="badge ok">Active</span> }
                      @if (u.two_factor) { <span class="badge info" title="Two-factor authentication on">2FA</span> }</td>
                  <td class="small nowrap">{{ u.last_login ? (u.last_login | date:'yyyy-MM-dd HH:mm') : 'never' }}</td>
                  <td class="actions">
                    @if (resetting() === u.id) {
                      <form class="row" (ngSubmit)="reset(u)">
                        <input type="password" name="pw" [(ngModel)]="newPw" placeholder="New password" autocomplete="new-password" aria-label="New password" />
                        <button class="btn" type="submit" [disabled]="busy() || !newPw">Set</button>
                        <button class="btn ghost" type="button" (click)="resetting.set(null)">Cancel</button>
                      </form>
                    } @else {
                      <button class="btn ghost small" type="button" (click)="editRoles(u)">Roles</button>
                      <button class="btn ghost small" type="button" (click)="resetting.set(u.id); newPw = ''">Password</button>
                      @if (u.two_factor) {
                        <button class="btn ghost small" type="button" (click)="resetTwoFactor(u)" [disabled]="busy()">Reset 2FA</button>
                      }
                      <button class="btn ghost small" type="button" (click)="setActive(u, !u.is_active)" [disabled]="busy()">
                        {{ u.is_active ? 'Deactivate' : 'Reactivate' }}</button>
                    }
                  </td>
                </tr>
              }
            </tbody>
          </table></div>
          <div class="muted small top">Accounts are deactivated, never deleted, so operations, custody events and audit entries keep
            their author. The last active administrator cannot be deactivated or lose the Administrator role.</div>
        </section>
      </div>
    } @else {
      @if (sys(); as s) {
        <div class="grid-2 top">
          <section class="panel">
            <h2>Resource limits</h2>
            <div class="muted small">Read-only: set through environment variables at deployment (see <span class="mono">.env</span>), so a browser
              session can never raise them.</div>
            <table class="data top" data-testid="limits">
              @for (l of s.limits; track l.name) {
                <tr><td class="mono small">{{ l.name }}</td>
                  <td class="num">{{ l.unit === 'bytes' ? fmtBytes(l.value) : (l.value | number) + (l.unit ? ' ' + l.unit : '') }}</td></tr>
              }
            </table>
          </section>
          <section class="stack">
            <div class="panel">
              <h2>Platform</h2>
              <dl class="kv">
                <dt>Engine</dt><dd>umbra {{ s.engine_version }} · {{ s.algorithms }} algorithms</dd>
                <dt>Video support</dt><dd>@if (s.ffmpeg) { <span class="badge ok">ffmpeg available</span> } @else { <span class="badge warn">ffmpeg missing</span> }</dd>
                @for (m of s.models; track m.model_id) {
                  <dt>ML model</dt><dd><span class="mono">{{ m.model_id }}</span><div class="mono small muted">sha256 {{ m.sha256 }}</div></dd>
                }
              </dl>
            </div>
            <div class="panel">
              <h2>Security</h2>
              <dl class="kv">
                <dt>Sign-in lockout</dt><dd>after {{ s.security.login_max_failures }} failures, for {{ s.security.login_lockout_seconds / 60 }} min</dd>
                <dt>Extracted files kept</dt><dd>{{ s.security.extracted_retention_hours }} h</dd>
                @for (t of throttles(); track t[0]) { <dt>Rate limit: {{ t[0] }}</dt><dd>{{ t[1] }}</dd> }
                <dt>Secure cookies</dt><dd>{{ s.security.session_cookie_secure ? 'yes' : 'no (development)' }}</dd>
                <dt>Debug mode</dt><dd>@if (s.security.debug) { <span class="badge warn">on</span> } @else { off }</dd>
              </dl>
            </div>
          </section>
        </div>
      } @else { <div class="muted top">Loading…</div> }
    }
  `,
  styles: `
    .top { margin-top: var(--gap); }
    h3 { margin: 0; }
    .grid-side { display: grid; grid-template-columns: minmax(260px, 320px) minmax(0, 1fr); gap: var(--gap); align-items: start; }
    @media (max-width: 1000px) { .grid-side { grid-template-columns: 1fr; } }
    fieldset.roles { border: 1px solid var(--line); border-radius: var(--radius); padding: 8px 12px; display: grid; gap: 4px; }
    .check { display: flex; gap: 8px; align-items: center; }
    .roles-inline { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-bottom: 6px; }
    tr.inactive td { opacity: 0.6; }
    .actions { white-space: nowrap; text-align: right; }
    .actions input { width: 160px; }
    .actions .btn { padding: 4px 8px; font-size: 13px; }
    .scroll { overflow-x: auto; margin: 0 -8px; }
    .cell span { word-break: break-all; }
    .nowrap { white-space: nowrap; }
    .badge + .badge { margin-left: 4px; }
    .who { display: flex; align-items: center; gap: 12px; }
    .num { text-align: right; font-variant-numeric: tabular-nums; }
  `,
})
export class Settings {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  protected readonly fmtBytes = bytes;
  protected readonly tab = signal<Tab>('users');
  protected readonly users = signal<AdminUser[]>([]);
  protected readonly roles = signal<{ id: Role; label: string }[]>([]);
  protected readonly sys = signal<SystemInfo | null>(null);
  protected readonly busy = signal(false);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly notice = signal('');
  protected readonly editing = signal<string | null>(null);
  protected readonly resetting = signal<string | null>(null);
  protected readonly draft = signal<Role[]>([]);
  protected readonly me = computed(() => this.auth.user()?.id);
  protected readonly throttles = computed(() => Object.entries(this.sys()?.security.throttles ?? {}));
  protected nu = { username: '', full_name: '', email: '', roles: [] as Role[], password: '' };
  protected newPw = '';

  constructor() {
    this.load();
  }

  load(): void {
    this.api.adminUsers().subscribe({
      next: (r) => { this.users.set(r.results); this.roles.set(r.roles); },
      error: (e) => this.problem.set(toProblem(e)),
    });
  }

  openSystem(): void {
    this.tab.set('system');
    this.problem.set(null);
    if (!this.sys()) this.api.systemInfo().subscribe({ next: (s) => this.sys.set(s), error: (e) => this.problem.set(toProblem(e)) });
  }

  initials(u: AdminUser): string {
    const parts = (u.full_name || u.username).trim().split(/\s+/);
    return (parts.length > 1 ? parts[0][0] + parts[parts.length - 1][0] : parts[0].slice(0, 2)).toUpperCase();
  }

  roleLabel(r: Role): string {
    return this.roles().find((x) => x.id === r)?.label ?? r;
  }

  toggle(list: Role[], r: Role): void {
    const i = list.indexOf(r);
    if (i >= 0) list.splice(i, 1); else list.push(r);
  }

  toggleDraft(r: Role): void {
    const d = [...this.draft()];
    this.toggle(d, r);
    this.draft.set(d);
  }

  editRoles(u: AdminUser): void {
    this.draft.set([...u.roles]);
    this.editing.set(u.id);
  }

  create(): void {
    this.run(this.api.createUser(this.nu), (u: AdminUser) => {
      this.notice.set(`Created ${u.username}.`);
      this.nu = { username: '', full_name: '', email: '', roles: [], password: '' };
    });
  }

  saveRoles(u: AdminUser): void {
    this.run(this.api.updateUser(u.id, { roles: this.draft() }), () => {
      this.editing.set(null);
      this.notice.set(`Updated roles for ${u.username}.`);
    });
  }

  setActive(u: AdminUser, active: boolean): void {
    this.run(this.api.updateUser(u.id, { is_active: active }),
      () => this.notice.set(`${u.username} ${active ? 'reactivated' : 'deactivated'}.`));
  }

  resetTwoFactor(u: AdminUser): void {
    if (!confirm(`Remove ${u.username}'s second factor? They will sign in with their password only until they enrol again.`)) return;
    this.run(this.api.resetTwoFactor(u.id), () => {
      this.load();
      this.notice.set(`Two-factor removed for ${u.username}.`);
    });
  }

  reset(u: AdminUser): void {
    this.run(this.api.resetPassword(u.id, this.newPw), () => {
      this.resetting.set(null);
      this.newPw = '';
      this.notice.set(`Password set for ${u.username}; the account is unlocked.`);
    });
  }

  private run<T>(obs: import('rxjs').Observable<T>, done: (v: T) => void): void {
    this.busy.set(true);
    this.problem.set(null);
    this.notice.set('');
    obs.subscribe({
      next: (v) => { this.busy.set(false); done(v); this.load(); },
      error: (e) => { this.busy.set(false); this.problem.set(toProblem(e)); },
    });
  }
}
