import { Observable, switchMap, takeWhile, timer } from 'rxjs';
import { ApiService } from './api.service';
import { Operation } from './models';

export const POLL_MS = 800;
export const POLL_LIMIT = 225; // ≈3 minutes

export function isTerminal(o: Operation): boolean {
  return o.status === 'SUCCEEDED' || o.status === 'FAILED' || o.status === 'CANCELLED';
}

/** Emit the operation on every poll until it reaches a terminal state (inclusive) or the limit. */
export function pollOperation(api: ApiService, id: string, limit = POLL_LIMIT, every = POLL_MS): Observable<Operation> {
  let n = 0;
  return timer(0, every).pipe(
    switchMap(() => api.operation(id)),
    takeWhile((o) => !isTerminal(o) && ++n < limit, true),
  );
}
