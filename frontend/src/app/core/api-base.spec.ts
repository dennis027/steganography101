import { HttpErrorResponse, HttpRequest } from '@angular/common/http';
import { csrfStore, readApiOrigin } from './api-base';
import { isCsrfFailure, withCsrf } from './interceptors';

function docWith(content: string | null): Document {
  const d = document.implementation.createHTMLDocument('t');
  if (content !== null) {
    const m = d.createElement('meta');
    m.name = 'umbra-api';
    m.content = content;
    d.head.appendChild(m);
  }
  return d;
}

describe('split deployment', () => {
  afterEach(() => (csrfStore.token = ''));

  it('reads the API origin from the meta tag, HTTPS only', () => {
    expect(readApiOrigin(docWith(null))).toBe('');
    expect(readApiOrigin(docWith(''))).toBe('');
    expect(readApiOrigin(docWith('https://umbra-api.onrender.com/'))).toBe('https://umbra-api.onrender.com');
    expect(readApiOrigin(docWith('https://umbra-api.onrender.com/some/path'))).toBe('https://umbra-api.onrender.com');
    expect(readApiOrigin(docWith('http://evil.example'))).toBe(''); // plain HTTP would leak the session
    expect(readApiOrigin(docWith('http://localhost:8000'))).toBe('http://localhost:8000');
    expect(readApiOrigin(docWith('not a url'))).toBe('');
  });

  it('sends credentials, and the CSRF token only on unsafe methods', () => {
    csrfStore.token = 'tok';
    const get = withCsrf(new HttpRequest('GET', 'https://api.example/api/v1/cases'));
    expect(get.withCredentials).toBe(true);
    expect(get.headers.has('X-CSRFToken')).toBe(false);
    const post = withCsrf(new HttpRequest('POST', 'https://api.example/api/v1/cases', {}));
    expect(post.withCredentials).toBe(true);
    expect(post.headers.get('X-CSRFToken')).toBe('tok');
  });

  it('recognises CSRF rejections only', () => {
    expect(isCsrfFailure(new HttpErrorResponse({ status: 403, error: { detail: 'CSRF Failed: CSRF token incorrect.' } }))).toBe(true);
    expect(isCsrfFailure(new HttpErrorResponse({ status: 403, error: '<h1>CSRF verification failed</h1>' }))).toBe(true);
    expect(isCsrfFailure(new HttpErrorResponse({ status: 403, error: { code: 'PERMISSION_DENIED' } }))).toBe(false);
    expect(isCsrfFailure(new HttpErrorResponse({ status: 400, error: 'CSRF' }))).toBe(false);
  });
});
