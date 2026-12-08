import { HttpClient, HttpErrorResponse, HttpInterceptorFn, HttpRequest } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, switchMap, throwError } from 'rxjs';
import { API, csrfStore, isCrossOriginApi } from './api-base';
import { AuthService } from './auth.service';

const SAFE = new Set(['GET', 'HEAD', 'OPTIONS']);

export function withCsrf(req: HttpRequest<unknown>): HttpRequest<unknown> {
  const setHeaders: Record<string, string> = {};
  if (!SAFE.has(req.method) && csrfStore.token) setHeaders['X-CSRFToken'] = csrfStore.token;
  return req.clone({ withCredentials: true, setHeaders });
}

export function isCsrfFailure(err: unknown): boolean {
  if (!(err instanceof HttpErrorResponse) || err.status !== 403) return false;
  const body = typeof err.error === 'string' ? err.error : JSON.stringify(err.error ?? '');
  return /CSRF/i.test(body);
}

/**
 * Cross-origin API (split deployment): send the session cookie and the CSRF token explicitly,
 * since Angular's built-in XSRF support only covers same-origin requests. If the token has gone
 * stale, fetch a fresh one and retry the request once.
 */
export const crossOriginInterceptor: HttpInterceptorFn = (req, next) => {
  if (!isCrossOriginApi(req.url)) return next(req);
  const http = inject(HttpClient);
  return next(withCsrf(req)).pipe(
    catchError((err: unknown) => {
      if (SAFE.has(req.method) || !isCsrfFailure(err)) return throwError(() => err);
      return http.get<{ csrfToken: string }>(`${API}/auth/csrf`).pipe(
        switchMap((r) => {
          csrfStore.token = r.csrfToken;
          return next(withCsrf(req));
        }),
      );
    }),
  );
};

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
