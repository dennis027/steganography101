import { Component, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { AuthService } from '../../core/auth.service';
import { Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { ProblemAlert } from '../../shared/problem-alert';

@Component({
  selector: 'app-login',
  imports: [FormsModule, ProblemAlert],
  template: `
    <div class="wrap">
      <form class="panel card" (ngSubmit)="submit()" autocomplete="on">
        <div class="brand"><span class="logo" aria-hidden="true">U</span>
          <div><strong>Umbra</strong><div class="muted small">Steganography · Steganalysis · Media Forensics</div></div>
        </div>
        <h1 class="welcome">Sign in</h1>
        @if (expired()) { <div class="alert info small">Your session expired. Please sign in again.</div> }
        <label class="field">Username
          <input type="text" name="username" [(ngModel)]="username" autocomplete="username" required autofocus /></label>
        <label class="field">Password
          <input type="password" name="password" [(ngModel)]="password" autocomplete="current-password" required /></label>
        <app-problem [problem]="problem()" />
        <button class="btn primary" type="submit" [disabled]="busy() || !username || !password">
          {{ busy() ? 'Signing in…' : 'Sign in' }}</button>
        <p class="muted small notice">Authorised users only. All activity is recorded in a tamper-evident audit log.</p>
      </form>
    </div>
  `,
  styles: `
    .wrap { min-height: 100vh; display: grid; place-items: center; padding: 24px;
      background: radial-gradient(ellipse at top, var(--accent-dim) 0%, var(--bg-0) 60%); }
    .card { width: 400px; padding: 28px; display: flex; flex-direction: column; gap: 14px; }
    .brand { display: flex; gap: 12px; align-items: center; margin-bottom: 6px; }
    .logo { display: grid; place-items: center; width: 44px; height: 44px; border-radius: 12px; flex: none;
      background: linear-gradient(135deg, var(--accent), #6d5cf6); color: #fff; font-weight: 700; font-size: 21px; }
    .brand strong { font-size: 20px; }
    .welcome { font-size: 20px; margin: 4px 0 0; }
    .notice { margin: 0; }
  `,
})
export class Login {
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  readonly next = input<string>('');
  readonly expired = input<string>('');

  protected username = '';
  protected password = '';
  protected readonly busy = signal(false);
  protected readonly problem = signal<Problem | null>(null);

  protected async submit(): Promise<void> {
    this.busy.set(true);
    this.problem.set(null);
    try {
      await this.auth.login(this.username, this.password);
      this.password = '';
      const next = this.next();
      await this.router.navigateByUrl(next && next.startsWith('/') && !next.startsWith('//') ? next : '/dashboard');
    } catch (e) {
      this.problem.set(toProblem(e));
    } finally {
      this.busy.set(false);
    }
  }
}
