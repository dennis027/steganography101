import { Component, ElementRef, inject, input, signal, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { AuthService } from '../../core/auth.service';
import { Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { ProblemAlert } from '../../shared/problem-alert';

@Component({
  selector: 'app-login',
  imports: [FormsModule, ProblemAlert, RouterLink],
  template: `
    <div class="wrap">
      <form class="panel card" (ngSubmit)="submit()" autocomplete="on">
        <div class="brand"><span class="logo" aria-hidden="true">U</span>
          <div><strong>Umbra</strong><div class="muted small">Steganography · Steganalysis · Media Forensics</div></div>
        </div>
        @if (!mfa()) {
          <h1 class="welcome">Sign in</h1>
          @if (expired()) { <div class="alert info small">Your session expired. Please sign in again.</div> }
          <label class="field">Username
            <input type="text" name="username" [(ngModel)]="username" autocomplete="username" required autofocus /></label>
          <label class="field">Password
            <input type="password" name="password" [(ngModel)]="password" autocomplete="current-password" required /></label>
          <app-problem [problem]="problem()" />
          <button class="btn primary" type="submit" [disabled]="busy() || !username || !password">
            {{ busy() ? 'Signing in…' : 'Sign in' }}</button>
        } @else {
          <h1 class="welcome">Two-step verification</h1>
          <p class="muted small">Enter the 6-digit code from your authenticator app, or one of your recovery codes.</p>
          <label class="field">Verification code
            <input #codeBox type="text" name="code" [(ngModel)]="code" autocomplete="one-time-code" inputmode="text"
                   maxlength="16" required class="code" /></label>
          <app-problem [problem]="problem()" />
          <button class="btn primary" type="submit" [disabled]="busy() || code.trim().length < 6">
            {{ busy() ? 'Verifying…' : 'Verify' }}</button>
          <button class="btn outline" type="button" (click)="restart()">Use a different account</button>
        }
        <p class="muted small notice">Authorised users only. All activity is recorded in a tamper-evident audit log.</p>
        <a routerLink="/" class="small home">← About Umbra</a>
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
    .home { align-self: center; }
    .code { font-family: var(--font-mono); font-size: 20px; letter-spacing: .25em; text-align: center; }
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

  protected code = '';
  protected readonly mfa = signal(false);
  private readonly codeBox = viewChild<ElementRef<HTMLInputElement>>('codeBox');

  protected restart(): void {
    this.mfa.set(false);
    this.code = '';
    this.password = '';
    this.problem.set(null);
  }

  protected async submit(): Promise<void> {
    this.busy.set(true);
    this.problem.set(null);
    try {
      if (this.mfa()) {
        await this.auth.verify(this.code.trim());
      } else if ((await this.auth.login(this.username, this.password)) === 'mfa') {
        this.password = '';
        this.mfa.set(true);
        setTimeout(() => this.codeBox()?.nativeElement.focus());
        return;
      }
      this.password = '';
      this.code = '';
      const next = this.next();
      await this.router.navigateByUrl(next && next.startsWith('/') && !next.startsWith('//') ? next : '/dashboard');
    } catch (e) {
      const p = toProblem(e);
      if (p.code === 'MFA_EXPIRED') this.restart();
      this.problem.set(p);
    } finally {
      this.busy.set(false);
    }
  }
}
