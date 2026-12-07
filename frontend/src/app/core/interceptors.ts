import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, throwError } from 'rxjs';
import { AuthService } from './auth.service';

/** Session expiry: a 401/403 on /auth/me-style calls drops the local session. */
export const sessionInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  return next(req).pipe(
    catchError((err: unknown) => {
      if (err instanceof HttpErrorResponse && err.status === 401 && !req.url.includes('/auth/')) {
        auth.expire();
      }
      if (err instanceof HttpErrorResponse && err.status === 403 && err.error?.code === 'NOT_AUTHENTICATED') {
        auth.expire();
      }
      return throwError(() => err);
    }),
  );
};
