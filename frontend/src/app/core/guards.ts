import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './auth.service';
import { Role } from './models';

// inject() must run synchronously, before the first await (NG0203).

export const authGuard: CanActivateFn = async (_route, state) => {
  const auth = inject(AuthService);
  const router = inject(Router);
  await auth.init();
  if (auth.isAuthenticated()) return true;
  return router.createUrlTree(['/login'], { queryParams: { next: state.url } });
};

export function roleGuard(...roles: Role[]): CanActivateFn {
  return async () => {
    const auth = inject(AuthService);
    const router = inject(Router);
    await auth.init();
    return auth.hasRole(...roles) ? true : router.createUrlTree(['/forbidden']);
  };
}

/** The public landing page: signed-in users go straight to their dashboard. */
export const landingGuard: CanActivateFn = async () => {
  const auth = inject(AuthService);
  const router = inject(Router);
  await auth.init();
  return auth.isAuthenticated() ? router.createUrlTree(['/dashboard']) : true;
};
