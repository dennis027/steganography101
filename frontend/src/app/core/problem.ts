import { HttpErrorResponse } from '@angular/common/http';
import { Problem } from './models';

/** Normalise any HTTP error into an RFC 7807 problem object. */
export function toProblem(err: unknown): Problem {
  if (err instanceof HttpErrorResponse) {
    const body = err.error;
    if (body && typeof body === 'object' && 'code' in body) {
      return body as Problem;
    }
    if (err.status === 0) {
      return { type: 'about:blank', title: 'Network error', status: 0, code: 'NETWORK_ERROR',
        detail: 'The server could not be reached.' };
    }
    if (err.status === 413) {
      return { type: 'about:blank', title: 'Upload too large', status: 413,
        code: 'PAYLOAD_TOO_LARGE', detail: 'The file exceeds the upload limit.' };
    }
    return { type: 'about:blank', title: err.statusText || 'Request failed', status: err.status,
      code: 'HTTP_' + err.status, detail: 'The request failed.' };
  }
  return { type: 'about:blank', title: 'Unexpected error', status: 0, code: 'CLIENT_ERROR',
    detail: String(err) };
}

/** Flatten DRF validation errors for display. */
export function problemMessages(p: Problem): string[] {
  const out: string[] = [];
  const walk = (prefix: string, v: unknown): void => {
    if (Array.isArray(v)) v.forEach((x) => walk(prefix, x));
    else if (v && typeof v === 'object') Object.entries(v).forEach(([k, x]) =>
      walk(k === 'non_field_errors' ? prefix : (prefix ? prefix + '.' : '') + k, x));
    else if (v !== undefined && v !== null) out.push(prefix ? `${prefix}: ${v}` : String(v));
  };
  if (p.errors) walk('', p.errors);
  return out;
}

/** Errors from blob-typed requests arrive as a Blob: read and parse the problem body. */
export async function blobProblem(err: unknown): Promise<Problem> {
  if (err instanceof HttpErrorResponse && err.error instanceof Blob) {
    try {
      const body = JSON.parse(await err.error.text());
      if (body && typeof body === 'object' && 'code' in body) return body as Problem;
    } catch { /* not JSON: fall through */ }
    return toProblem(new HttpErrorResponse({ status: err.status, statusText: err.statusText }));
  }
  return toProblem(err);
}
