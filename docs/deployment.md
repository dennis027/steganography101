# Deploying Umbra: GitHub Pages + Render + Neon

This guide puts the Angular frontend on GitHub Pages, the API and Redis on Render, and PostgreSQL on Neon.

```
Browser ──HTTPS──▶ GitHub Pages (static Angular app)
   │
   └─HTTPS, cookies + CSRF──▶ Render web service "umbra-api"
                                 ├─ gunicorn (API)
                                 ├─ Celery worker  ─┐ share the persistent disk
                                 ├─ Celery beat     │ /var/lib/umbra/store
                                 ├─▶ Neon PostgreSQL (external)
                                 └─▶ Render Key Value "umbra-redis" (private)
```

The API, worker and scheduler run in **one** Render service. Evidence originals and media files live on a Render disk, and a Render disk can be attached to only one service. If the worker ran as a separate service, it could not read the files that the API stored.

## What it costs

| Resource | Plan in `render.yaml` | Why |
|---|---|---|
| `umbra-api` web service | Standard (2 GB RAM) | Runs the API, worker and scheduler together; image analysis needs the memory. Starter (512 MB) runs out of memory under analysis load. |
| `umbra-store` disk | 10 GB | Evidence must survive restarts and deploys. Free web services cannot have a disk. |
| Neon PostgreSQL | Neon plan | External PostgreSQL 16-compatible database. Choose backups and retention appropriate for evidence data. |
| `umbra-redis` | Free | Queue and cache only. Nothing in it needs to survive a restart. |
| GitHub Pages | Free | Public repositories, or private ones on a paid GitHub plan. |

Check Render and Neon pricing pages for current prices. You can change the Render plans in `render.yaml` or in the Render dashboard.

## Before you start

1. Push this repository to GitHub with `main` as the default branch.
2. Make sure `.env` is not committed (it is in `.gitignore`). Secrets for the hosted deployment are set in Render, never in the repository.

## Step 1: Backend, Redis and Neon database

1. Create a PostgreSQL database in Neon and copy its pooled connection string. Neon URLs are usually `postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require`.
2. In Render, choose **New > Blueprint** and select the repository. Render reads `render.yaml` and offers to create `umbra-redis` and `umbra-api`.
3. Render asks for the values marked `sync: false`:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | The complete Neon connection string, including `?sslmode=require`. Do not expose this value in Git. |
   | `UMBRA_FRONTEND_ORIGINS` | The GitHub Pages origin: `https://<github-user>.github.io`. Use the scheme and host only, with no `/repo` path and no trailing slash. With a custom domain, use that domain, for example `https://umbra.example.org`. |
   | `UMBRA_ADMIN_USERNAME` | The first administrator's username. |
   | `UMBRA_ADMIN_PASSWORD` | A strong password, at least 12 characters, that passes the password rules. It is used once, on the first start, and is never printed. |

4. Apply the Blueprint. The first build takes several minutes because it installs ffmpeg, WeasyPrint and the scientific Python stack.
5. When the service is live, open `https://<service>.onrender.com/healthz`. It should return `{"status": "ok"}`.
6. Copy the service URL, for example `https://umbra-api.onrender.com`. Step 2 needs it.

Every start of the service does the following, in order (see `infra/render/run.sh`):

- runs the migrations
- applies the database role setup (see "Database roles")
- creates the first administrator if no administrator exists
- starts gunicorn, the Celery worker and Celery beat

If any of the three processes stops, the service exits and Render restarts it.

**Optional demo accounts.** Set `UMBRA_SEED_DEMO_USERS=1` and `UMBRA_DEMO_PASSWORD=<password>` to create the operator, investigator, auditor and analyst demo users. Do not do this on a deployment that holds real evidence.

## Step 2: Frontend on GitHub Pages

1. In the GitHub repository, open **Settings > Pages** and set **Source** to **GitHub Actions**.
2. Open **Settings > Secrets and variables > Actions > Variables** and add the repository variable `UMBRA_API_URL` with the Render URL from Step 1, for example `https://umbra-api.onrender.com`.
3. Run the workflow **Deploy frontend to GitHub Pages** from the Actions tab, or push a change under `frontend/`.

The workflow (`.github/workflows/deploy-frontend.yml`) does the following:

- runs the frontend unit tests
- builds the app with the right base path: `/<repo>/` for a project site, `/` for a custom domain
- runs `scripts/configure_pages.py`, which:
  - writes the API URL into the page
  - adds a Content-Security-Policy that allows only that API
  - adds `404.html` so links such as `/cases/12` work
  - adds `.nojekyll`

4. Open `https://<github-user>.github.io/<repo>/` and sign in with the administrator from Step 1.

## Step 3: Check the deployment

1. Sign in, then open **My Account > Sign-in activity**. The IP address shown should be your public IP.
   - If it shows a `10.x`, `172.16–31.x` or `100.64–127.x` address, Render's proxy chain has one more hop than configured.
   - Set `UMBRA_PROXY_HOPS` to `2` and redeploy. A wrong value makes all users share one IP for rate limits and lock-outs.
2. Open **System Health** (administrators). Database, cache, workers and scheduled jobs should all be green. The scheduled jobs turn green after their first run.
3. Do a quick round trip:
   - Text Steganography › Hide, then Reveal.
   - Register a small evidence file in a test case, then download it again.

## How the split deployment works

The frontend (`github.io`) and the API (`onrender.com`) are on different sites. The API is set up for this as follows:

- **CORS.** Only the origins in `UMBRA_FRONTEND_ORIGINS` get CORS headers, with credentials, and only on `/api/`. The code is in `backend/apps/common/cors.py`.
- **Cookies.** When a frontend origin is set, the session and CSRF cookies are sent as `SameSite=None; Secure`, so they are only sent over HTTPS. You can override this with `UMBRA_COOKIE_SAMESITE`.
- **CSRF stays enforced.** The frontend can't read the API's cookie, so it gets the token from `GET /api/v1/auth/csrf` and sends it in `X-CSRFToken`. Django also checks the `Origin` header against `UMBRA_FRONTEND_ORIGINS`. A page on any other site is refused even if it has a token.
- **Downloads** (originals, reports, bundles) are links to the API URL. They use the same session cookie.

### Third-party cookie blocking: use a custom domain if you can

Because the frontend and API are on different sites, the session cookie counts as a third-party cookie. Chrome and Edge allow these by default. **Safari and Firefox's strict mode block them, so sign-in fails there**: the login succeeds, but the next request is not signed in.

The reliable fix is to put both on the same site with a custom domain:

1. Point `umbra.example.org` at GitHub Pages (Settings > Pages > Custom domain).
2. Point `api.umbra.example.org` at the Render service (Render > Settings > Custom domains).
3. Set `UMBRA_FRONTEND_ORIGINS=https://umbra.example.org` and set the GitHub variable `UMBRA_API_URL=https://api.umbra.example.org`.
4. Optionally set `UMBRA_COOKIE_SAMESITE=Lax`. The cookies are now first-party and every browser accepts them.

## Environment variables (Render)

| Variable | Set by | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | Render (`generateValue`) | Signing key. Changing it signs everyone out. |
| `DATABASE_URL` | You | PostgreSQL connection. `sslmode` in the URL is respected. |
| `REDIS_URL` | Blueprint (from `umbra-redis`) | Celery queue and Django cache. Set `REDIS_CACHE_URL` to separate the cache. |
| `UMBRA_FRONTEND_ORIGINS` | You | Comma-separated frontend origins allowed by CORS and CSRF. |
| `UMBRA_ADMIN_USERNAME` / `UMBRA_ADMIN_PASSWORD` | You | First administrator. Ignored once an administrator exists, so you can delete them afterwards. |
| `UMBRA_PROXY_HOPS` | Blueprint (`1`) | Number of proxies that append to `X-Forwarded-For`. |
| `UMBRA_COOKIE_SAMESITE` | Optional | `Strict`, `Lax` or `None`. Defaults to `None` when a frontend origin is set, `Strict` otherwise. |
| `WEB_CONCURRENCY` | Blueprint (`2`) | gunicorn worker processes. |
| `UMBRA_WORKER_CONCURRENCY` | Blueprint (`1`) | Parallel background jobs. Raise it only on a larger plan. |
| `UMBRA_WORKER_MAX_MEMORY_KB` | Optional (700000) | A worker child restarts after using this much memory. |
| `UMBRA_DB_APP_USER` / `UMBRA_DB_APP_PASSWORD` | Optional | Least-privilege runtime role (see below). |

The other `UMBRA_*` settings, such as limits, intervals and alert thresholds, work as in the local setup. See the feature documents in `docs/phases/`.

## Database roles

Locally, the app connects as a restricted role (`umbra_app`) that cannot change the audit log or the append-only tables. Neon database owners can create that role through the migrations if the role privileges are available.

To enable it, set `UMBRA_DB_APP_USER=umbra_app` and a strong `UMBRA_DB_APP_PASSWORD` (16 characters or more), then redeploy. The start script creates the role and grants it access. If role creation is refused, the start-up log says so. Remove the two variables to go back to the owner role.

The append-only database triggers on the audit log, custody and comments are installed by migrations either way.

## Backups and data

- **Database:** configure Neon backups and point-in-time recovery for the selected Neon plan and project retention policy.
- **Evidence files** are on the `umbra-store` disk. Render takes daily disk snapshots. You can also download each case's export bundle with originals as an off-site copy.
- Evidence integrity is re-checked every day by the scheduled re-verification job, and the results show in System Health.

## Limits of this setup

- **One instance.** A service with a disk cannot be scaled to more than one instance. For more capacity, move to a larger plan, or move file storage to object storage so the worker can run as a separate service. That is not implemented yet.
- **Deploys cause a short outage**, usually under a minute. A service with a disk is stopped before the new version starts.
- **Long jobs are interrupted by a deploy.** Celery acknowledges a job only after it finishes, so an interrupted job runs again after the restart.
- **GitHub Pages cannot send HTTP headers.** The Content-Security-Policy and referrer policy are set with `<meta>` tags. `frame-ancestors` (clickjacking protection) cannot be set that way, so the app can be framed by other sites. A custom domain behind a CDN that adds headers closes this gap.

## Local check of the production image

```bash
docker build -f infra/docker/render.Dockerfile -t umbra/render .
docker run --rm -p 10000:10000 \
  -e DJANGO_SECRET_KEY="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')" \
  -e DATABASE_URL=postgres://user:pass@host:5432/db -e REDIS_URL=redis://host:6379/0 \
  -e UMBRA_FRONTEND_ORIGINS=https://example.github.io \
  umbra/render
```
