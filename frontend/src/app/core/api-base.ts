/**
 * Where the API lives. In development and same-origin deployments it is '/api/v1'. For a split
 * deployment (frontend on GitHub Pages, API on Render) the build writes the API origin into
 * <meta name="umbra-api" content="https://umbra-api.onrender.com"> in index.html.
 */
export function readApiOrigin(doc: Document = document): string {
  const raw = doc.querySelector('meta[name="umbra-api"]')?.getAttribute('content')?.trim() ?? '';
  if (!raw) return '';
  try {
    const u = new URL(raw);
    return u.protocol === 'https:' || u.hostname === 'localhost' ? u.origin : '';
  } catch {
    return '';
  }
}

export const API_ORIGIN = readApiOrigin();
export const API = `${API_ORIGIN}/api/v1`;

/** True for requests to a cross-origin API, which need credentials and an explicit CSRF header. */
export function isCrossOriginApi(url: string): boolean {
  return API_ORIGIN !== '' && url.startsWith(API_ORIGIN + '/');
}

/**
 * The CSRF token for a cross-origin API. The browser cannot read the API's csrftoken cookie from
 * another origin, so the token is taken from the GET /auth/csrf response body instead.
 */
export const csrfStore = { token: '' };
