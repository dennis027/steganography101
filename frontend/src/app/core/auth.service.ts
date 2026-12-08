import { Injectable, computed, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ApiService } from './api.service';
import { Role, User } from './models';

@Injectable({ providedIn: 'root' })
export class AuthService {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);

  readonly user = signal<User | null>(null);
  readonly loaded = signal(false);
  readonly isAuthenticated = computed(() => this.user() !== null);

  hasRole(...roles: Role[]): boolean {
    const u = this.user();
    return !!u && u.roles.some((r) => roles.includes(r));
  }

  private pending: Promise<void> | null = null;

  /** Load the session once at startup; a 401/403 simply means "not logged in". */
  init(): Promise<void> {
    if (this.loaded()) return Promise.resolve();
    this.pending ??= this.load();
    return this.pending;
  }

  private async load(): Promise<void> {
    try {
      await firstValueFrom(this.api.csrf());
      this.user.set(await firstValueFrom(this.api.me()));
    } catch {
      this.user.set(null);
    } finally {
      this.loaded.set(true);
    }
  }

  /** Returns 'mfa' when the password was accepted and a second-factor code is needed. */
  async login(username: string, password: string): Promise<'ok' | 'mfa'> {
    await firstValueFrom(this.api.csrf());
    const r = await firstValueFrom(this.api.login(username, password));
    if ('mfa_required' in r) return 'mfa';
    await firstValueFrom(this.api.csrf()); // signing in rotates the CSRF token
    this.user.set(r);
    return 'ok';
  }

  async verify(code: string): Promise<void> {
    const u = await firstValueFrom(this.api.loginVerify(code));
    await firstValueFrom(this.api.csrf()); // signing in rotates the CSRF token
    this.user.set(u);
  }

  async logout(): Promise<void> {
    try {
      await firstValueFrom(this.api.logout());
    } finally {
      this.user.set(null);
      await this.router.navigateByUrl('/login');
    }
  }

  /** Called by the interceptor when the session has expired. */
  expire(): void {
    if (this.user()) {
      this.user.set(null);
      void this.router.navigate(['/login'], { queryParams: { expired: 1 } });
    }
  }
}
