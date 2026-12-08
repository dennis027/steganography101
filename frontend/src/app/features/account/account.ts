import { copyText } from '../../core/clipboard';
import { DatePipe } from '@angular/common';
import { Component, effect, inject, input, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { ApiTokenInfo, LoginDeviceInfo, Problem, SignInActivity, TwoFactorSetup, TwoFactorStatus, UserSessionInfo } from '../../core/models';
import { toProblem } from '../../core/problem';
import { PasswordTools } from '../../shared/password-tools';
import { ProblemAlert } from '../../shared/problem-alert';

type Tab = 'profile' | 'password' | '2fa' | 'sessions' | 'activity' | 'tokens';
const TABS: Tab[] = ['profile', 'password', '2fa', 'sessions', 'activity', 'tokens'];

/** Group a base32 key in fours for reading aloud or typing into an authenticator. */
export function groupKey(k: string): string {
  return k.replace(/(.{4})/g, '$1 ').trim();
}

/** "Firefox on Linux"-style summary of a user agent; falls back to the raw string. */
export function describeAgent(ua: string): string {
  if (!ua) return 'Unknown client';
  const browser = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome'
    : /Safari\//.test(ua) ? 'Safari' : /python|curl|httpie|playwright/i.test(ua) ? 'Script' : 'Browser';
  const os = /Windows/.test(ua) ? 'Windows' : /Mac OS X/.test(ua) ? 'macOS' : /Android/.test(ua) ? 'Android'
    : /iPhone|iPad/.test(ua) ? 'iOS' : /Linux/.test(ua) ? 'Linux' : '';
  return os ? `${browser} on ${os}` : browser;
}

@Component({
  selector: 'app-account',
  imports: [DatePipe, FormsModule, ProblemAlert, PasswordTools],
  template: `
    <div class="panel-header"><div><h1>My Account</h1>
      <div class="muted">Your profile, sign-in security, active sessions and API tokens. Every change here is audited.</div></div></div>

    <div class="seg" role="tablist" aria-label="Account section">
      @for (t of tabs; track t.id) {
        <button role="tab" [class.on]="tab() === t.id" [attr.aria-selected]="tab() === t.id" (click)="open(t.id)">{{ t.label }}
          @if (t.id === '2fa') { <span class="count">{{ tf()?.enabled ? 'On' : 'Off' }}</span> }</button>
      }
    </div>
    @if (notice()) { <div class="alert ok small top" role="status">{{ notice() }}</div> }
    @if (problem(); as p) { <div class="top"><app-problem [problem]="p" /></div> }

    @switch (tab()) {
      @case ('profile') {
        <form class="panel narrow top stack" (ngSubmit)="saveProfile()">
          <label class="field">Username <input type="text" [value]="auth.user()?.username" disabled /></label>
          <label class="field">Full name <input type="text" name="fn" [(ngModel)]="fullName" maxlength="200" /></label>
          <label class="field">Email <input type="email" name="em" [(ngModel)]="email" maxlength="254" /></label>
          <div class="muted small">Roles: {{ auth.user()?.roles?.join(', ') }} · roles are assigned by an administrator.</div>
          <button class="btn primary" type="submit" [disabled]="busy()">Save profile</button>
        </form>
      }
      @case ('password') {
        <form class="panel narrow top stack" (ngSubmit)="changePassword()">
          <label class="field">Current password
            <input type="password" name="cur" [(ngModel)]="currentPw" autocomplete="current-password" /></label>
          <label class="field">New password
            <input [type]="showNew() ? 'text' : 'password'" name="new" [(ngModel)]="newPw" autocomplete="new-password" /></label>
          <app-password-tools [value]="newPw" [context]="[auth.user()?.username ?? '', fullName]"
                              (generated)="newPw = $event; showNew.set(true)" />
          <p class="muted small">Changing your password signs out your other sessions.</p>
          <button class="btn primary" type="submit" [disabled]="busy() || !currentPw || newPw.length < 8">Change password</button>
        </form>
      }
      @case ('2fa') {
        <div class="panel narrow top stack">
          @if (codes().length) {
            <h3>Save your recovery codes</h3>
            <p class="muted small">Each code signs you in once if you lose your authenticator. They are shown only now;
              store them somewhere safe and offline.</p>
            <ol class="codes mono" data-testid="recovery-codes">@for (c of codes(); track c) { <li>{{ c }}</li> }</ol>
            <div class="row">
              <button class="btn outline" type="button" (click)="copy(codes().join('\\n'))">Copy</button>
              <button class="btn primary" type="button" (click)="codes.set([])">I have saved them</button>
            </div>
          } @else if (tf()?.enabled) {
            <div class="row"><span class="badge ok">On</span>
              <span class="muted small">since {{ tf()?.confirmed_at | date:'mediumDate' }} ·
                {{ tf()?.recovery_codes_left }} recovery codes left</span></div>
            <p class="muted small">Signing in needs your password and a code from your authenticator app.</p>
            <label class="field">Current authenticator code
              <input type="text" name="c2" [(ngModel)]="code" autocomplete="one-time-code" maxlength="8" class="mono" /></label>
            <button class="btn outline" type="button" (click)="newCodes()" [disabled]="busy() || code.length < 6">
              New recovery codes</button>
            <label class="field">Password (to turn off)
              <input type="password" name="dpw" [(ngModel)]="disablePw" autocomplete="current-password" /></label>
            <button class="btn danger" type="button" (click)="disable()" [disabled]="busy() || code.length < 6 || !disablePw">
              Turn off two-factor</button>
          } @else if (setup(); as s) {
            <h3>Add Umbra to your authenticator</h3>
            <ol class="steps small">
              <li>Open an authenticator app (any TOTP app works) and add an account.</li>
              <li>Choose to enter a setup key, then type this key (time-based, 6 digits):
                <div class="key mono" data-testid="totp-secret">{{ groupKey(s.secret) }}</div>
                <button class="btn outline sm" type="button" (click)="copy(s.secret)">Copy key</button>
                On a phone you can instead <a [href]="s.otpauth_uri">open the setup link</a>.</li>
              <li>Enter the 6-digit code the app shows.</li>
            </ol>
            <label class="field">Code from the app
              <input type="text" name="c1" [(ngModel)]="code" autocomplete="one-time-code" maxlength="8" class="mono"
                     data-testid="totp-code" /></label>
            <div class="row">
              <button class="btn primary" type="button" (click)="confirm()" [disabled]="busy() || code.length < 6">Turn on</button>
              <button class="btn outline" type="button" (click)="setup.set(null)">Cancel</button>
            </div>
          } @else {
            <div class="row"><span class="badge">Off</span></div>
            <p>Protect your account with a second step at sign-in: a code from an authenticator app on your phone.</p>
            <button class="btn primary" type="button" (click)="startSetup()" [disabled]="busy()">Set up two-factor</button>
          }
        </div>
      }
      @case ('sessions') {
        <div class="panel top">
          <div class="panel-header"><h3>Signed-in sessions</h3>
            <button class="btn outline" type="button" (click)="revokeOthers()" [disabled]="busy() || sessions().length < 2">
              Sign out other sessions</button></div>
          <div class="scroll"><table class="data">
            <thead><tr><th>Device</th><th>IP address</th><th>Signed in</th><th>Last active</th><th></th></tr></thead>
            <tbody>
              @for (s of sessions(); track s.id) {
                <tr>
                  <td>{{ describeAgent(s.user_agent) }} @if (s.current) { <span class="badge info">This session</span> }
                    <div class="muted small ua" [title]="s.user_agent">{{ s.user_agent }}</div></td>
                  <td class="mono">{{ s.ip ?? '—' }}</td>
                  <td class="small">{{ s.created_at | date:'medium' }}</td>
                  <td class="small">{{ s.last_seen_at | date:'medium' }}</td>
                  <td>@if (!s.current) { <button class="btn outline sm" (click)="revoke(s)">Sign out</button> }</td>
                </tr>
              }
            </tbody></table></div>
        </div>
      }
      @case ('activity') {
        @if (activity(); as a) {
          @if (a.locked_until) {
            <div class="alert danger small">Sign-in is locked until {{ a.locked_until | date:'medium' }} after repeated failures.</div>
          }
          <div class="grid-side top">
            <div class="panel stack">
              <h3>Known devices</h3>
              <p class="muted small">A sign-in from a browser and network not listed here sends you an alert. Forget a device you no
                longer use or do not recognise, then change your password.</p>
              @for (d of a.devices; track d.id) {
                <div class="device" data-testid="device">
                  <div><strong>{{ d.label }}</strong>
                    <div class="muted small">{{ d.network || 'unknown network' }} · last {{ d.last_ip }} · {{ d.sign_ins }} sign-in{{ d.sign_ins === 1 ? '' : 's' }}</div>
                    <div class="muted small">first {{ d.first_seen_at | date:'mediumDate' }} · last {{ d.last_seen_at | date:'medium' }}</div></div>
                  <button class="btn outline sm" (click)="forget(d)" [disabled]="busy()">Forget</button>
                </div>
              } @empty { <p class="muted small">No devices recorded yet.</p> }
            </div>
            <div class="panel">
              <h3>Recent sign-in attempts</h3>
              <div class="scroll"><table class="data" data-testid="signin-history">
                <thead><tr><th>When</th><th>Result</th><th>Device</th><th>IP address</th><th>Method</th></tr></thead>
                <tbody>
                  @for (h of a.history; track $index) {
                    <tr><td class="small">{{ h.at | date:'medium' }}</td>
                      <td><span class="badge" [class.ok]="h.outcome === 'SUCCESS' && !h.step" [class.info]="!!h.step"
                                [class.danger]="h.outcome !== 'SUCCESS'">{{ h.step ? 'code pending' : h.outcome.toLowerCase() }}</span>
                        @if (h.reason) { <span class="muted small"> {{ h.reason.replace('_', ' ') }}</span> }</td>
                      <td>{{ h.device }}</td><td class="mono small">{{ h.ip || '–' }}</td>
                      <td class="small">{{ h.method === 'totp' ? 'authenticator' : h.method === 'recovery_code' ? 'recovery code' : (h.method || '–') }}</td></tr>
                  } @empty { <tr><td colspan="5" class="muted">No sign-ins recorded.</td></tr> }
                </tbody></table></div>
              <p class="muted small">The last 50 attempts on this account, from the audit log. Failed attempts for an unknown
                username are not linked to any account.</p>
            </div>
          </div>
        } @else { <div class="panel muted top">Loading…</div> }
      }
      @case ('tokens') {
        <div class="grid-side top">
          <form class="panel stack" (ngSubmit)="createToken()">
            <h3>New token</h3>
            <label class="field">Name <input type="text" name="tn" [(ngModel)]="tokenName" maxlength="80" placeholder="e.g. CI pipeline" /></label>
            <label class="field">Expires after
              <select name="td" [(ngModel)]="tokenDays">@for (d of expiryDays(); track d) { <option [ngValue]="d">{{ d }} days</option> }</select></label>
            <p class="muted small">A token acts with your roles over <span class="mono">Authorization: Bearer …</span>.
              It cannot change your password, two-factor settings or tokens.</p>
            <button class="btn primary" type="submit" [disabled]="busy() || !tokenName.trim()">Create token</button>
          </form>
          <div class="stack">
            @if (newToken(); as t) {
              <div class="alert ok">
                <strong>Copy your token now.</strong> It is shown only once.
                <div class="key mono wrap" data-testid="new-token">{{ t }}</div>
                <button class="btn outline sm" type="button" (click)="copy(t)">Copy</button>
              </div>
            }
            <div class="panel">
              <h3>Your tokens</h3>
              <div class="scroll"><table class="data">
                <thead><tr><th>Name</th><th>Prefix</th><th>Expires</th><th>Last used</th><th>State</th><th></th></tr></thead>
                <tbody>
                  @for (t of tokens(); track t.id) {
                    <tr [attr.data-token]="t.name">
                      <td>{{ t.name }}</td><td class="mono">{{ t.prefix }}…</td>
                      <td class="small">{{ t.expires_at | date:'mediumDate' }}</td>
                      <td class="small">{{ t.last_used_at ? (t.last_used_at | date:'medium') : 'never' }}</td>
                      <td><span class="badge" [class.ok]="t.state === 'active'" [class.danger]="t.state === 'revoked'">{{ t.state }}</span></td>
                      <td>@if (t.state === 'active') { <button class="btn outline sm" (click)="revokeToken(t)">Revoke</button> }</td>
                    </tr>
                  } @empty { <tr><td colspan="6" class="muted">No tokens yet.</td></tr> }
                </tbody></table></div>
            </div>
          </div>
        </div>
      }
    }
  `,
  styles: `
    .top { margin-top: 14px; }
    .narrow { max-width: 560px; }
    .stack { display: flex; flex-direction: column; gap: 12px; }
    .grid-side { display: grid; grid-template-columns: minmax(280px, 360px) minmax(0, 1fr); gap: var(--gap); }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    .codes { columns: 2; margin: 0; padding-left: 22px; line-height: 1.9; }
    .steps { padding-left: 20px; display: flex; flex-direction: column; gap: 10px; margin: 0; }
    .key { font-size: 16px; letter-spacing: .06em; background: var(--bg-2); border: 1px solid var(--line); border-radius: 8px;
      padding: 10px 12px; margin: 8px 0; user-select: all; }
    .wrap { word-break: break-all; }
    .ua { max-width: 360px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .sm { padding: 4px 10px; font-size: 12.5px; }
    .device { display: flex; justify-content: space-between; gap: 10px; align-items: center; padding: 10px 0; border-top: 1px solid var(--line); }
  `,
})
export class Account {
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthService);
  readonly tabs: { id: Tab; label: string }[] = [
    { id: 'profile', label: 'Profile' }, { id: 'password', label: 'Password' }, { id: '2fa', label: 'Two-factor' },
    { id: 'sessions', label: 'Sessions' }, { id: 'activity', label: 'Sign-in activity' }, { id: 'tokens', label: 'API tokens' }];
  /** ?tab=… from notification links. */
  readonly tabParam = input<string | undefined>(undefined, { alias: 'tab' });
  readonly activity = signal<SignInActivity | null>(null);
  protected readonly groupKey = groupKey;
  protected readonly describeAgent = describeAgent;

  readonly tab = signal<Tab>('profile');
  readonly busy = signal(false);
  readonly notice = signal('');
  readonly problem = signal<Problem | null>(null);

  fullName = this.auth.user()?.full_name ?? '';
  email = this.auth.user()?.email ?? '';
  currentPw = '';
  newPw = '';
  readonly showNew = signal(false);

  readonly tf = signal<TwoFactorStatus | null>(null);
  readonly setup = signal<TwoFactorSetup | null>(null);
  readonly codes = signal<string[]>([]);
  code = '';
  disablePw = '';

  readonly sessions = signal<UserSessionInfo[]>([]);
  readonly tokens = signal<ApiTokenInfo[]>([]);
  readonly expiryDays = signal<number[]>([30]);
  readonly newToken = signal<string | null>(null);
  tokenName = '';
  tokenDays = 30;

  constructor() {
    this.api.twoFactor().subscribe((s) => this.tf.set(s));
    effect(() => {
      const t = this.tabParam();
      if (t && (TABS as string[]).includes(t)) untracked(() => this.open(t as Tab));
    });
  }

  loadActivity(): void {
    this.api.signIns().subscribe({ next: (a) => this.activity.set(a), error: (e) => this.problem.set(toProblem(e)) });
  }

  forget(d: LoginDeviceInfo): void {
    this.run(this.api.forgetDevice(d.id), () => {
      this.notice.set(`Forgot ${d.label}. Its next sign-in will raise a new-device alert.`);
      this.loadActivity();
    });
  }

  open(t: Tab): void {
    this.tab.set(t);
    this.notice.set('');
    this.problem.set(null);
    if (t === 'sessions') this.api.sessions().subscribe((r) => this.sessions.set(r.results));
    if (t === 'tokens') this.loadTokens();
    if (t === 'activity') this.loadActivity();
    if (t === '2fa') this.api.twoFactor().subscribe((s) => this.tf.set(s));
  }

  private run<T>(obs: import('rxjs').Observable<T>, done: (v: T) => void): void {
    this.busy.set(true);
    this.problem.set(null);
    this.notice.set('');
    obs.subscribe({
      next: (v) => { this.busy.set(false); done(v); },
      error: (e) => { this.busy.set(false); this.problem.set(toProblem(e)); },
    });
  }

  saveProfile(): void {
    this.run(this.api.updateProfile({ full_name: this.fullName, email: this.email }), (u) => {
      this.auth.user.set(u);
      this.notice.set('Profile saved.');
    });
  }

  changePassword(): void {
    this.run(this.api.changePassword(this.currentPw, this.newPw), () => {
      this.currentPw = this.newPw = '';
      this.showNew.set(false);
      this.notice.set('Password changed. Your other sessions were signed out.');
    });
  }

  startSetup(): void {
    this.code = '';
    this.run(this.api.twoFactorSetup(), (s) => this.setup.set(s));
  }

  confirm(): void {
    this.run(this.api.twoFactorConfirm(this.code.trim()), (s) => {
      this.setup.set(null);
      this.code = '';
      this.tf.set(s);
      this.codes.set(s.recovery_codes ?? []);
      const u = this.auth.user();
      if (u) this.auth.user.set({ ...u, two_factor: true });
      this.notice.set('Two-factor authentication is on.');
    });
  }

  newCodes(): void {
    this.run(this.api.recoveryCodes(this.code.trim()), (s) => {
      this.code = '';
      this.tf.set(s);
      this.codes.set(s.recovery_codes ?? []);
    });
  }

  disable(): void {
    this.run(this.api.twoFactorDisable(this.disablePw, this.code.trim()), (s) => {
      this.code = this.disablePw = '';
      this.tf.set(s);
      const u = this.auth.user();
      if (u) this.auth.user.set({ ...u, two_factor: false });
      this.notice.set('Two-factor authentication is off.');
    });
  }

  revoke(s: UserSessionInfo): void {
    this.run(this.api.revokeSession(s.id), () => {
      this.sessions.update((all) => all.filter((x) => x.id !== s.id));
      this.notice.set('Session signed out.');
    });
  }

  revokeOthers(): void {
    this.run(this.api.revokeOtherSessions(), (r) => {
      this.sessions.update((all) => all.filter((x) => x.current));
      this.notice.set(`${r.revoked} other session${r.revoked === 1 ? '' : 's'} signed out.`);
    });
  }

  private loadTokens(): void {
    this.api.tokens().subscribe((r) => { this.tokens.set(r.results); this.expiryDays.set(r.expiry_days); });
  }

  createToken(): void {
    this.run(this.api.createToken(this.tokenName.trim(), this.tokenDays), (t) => {
      this.newToken.set(t.token ?? null);
      this.tokenName = '';
      this.loadTokens();
    });
  }

  revokeToken(t: ApiTokenInfo): void {
    this.run(this.api.revokeToken(t.id), () => { this.newToken.set(null); this.loadTokens(); });
  }

  copy(text: string): void {
    void copyText(text).then((ok) => this.notice.set(ok ? 'Copied to the clipboard.' : 'Copying was blocked by the browser: select the text and press Ctrl+C.'));
  }
}
