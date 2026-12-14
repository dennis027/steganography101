# Render + Neon Deployment Guide

A copy-ready environment template is also available at [`env.render`](../env.render) in the project root.

```dotenv
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=replace-with-a-random-secret-of-at-least-40-characters
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require
REDIS_URL=redis://127.0.0.1:6379/0
REDIS_CACHE_URL=redis://127.0.0.1:6379/1
UMBRA_FRONTEND_ORIGINS=https://YOUR-USERNAME.github.io
UMBRA_PROXY_HOPS=1
UMBRA_COOKIE_SAMESITE=None
UMBRA_ADMIN_USERNAME=admin
UMBRA_ADMIN_PASSWORD=replace-with-a-strong-password-16-plus-characters
UMBRA_STORE_ROOT=/var/lib/umbra/store
UMBRA_TMP_ROOT=/tmp/umbra
UMBRA_LOG_LEVEL=INFO
WEB_CONCURRENCY=2
UMBRA_WORKER_CONCURRENCY=1
UMBRA_WORKER_MAX_MEMORY_KB=700000
UMBRA_SEED_DEMO_USERS=0
```

This guide deploys Umbra with:

- **Render**: API, Celery worker/beat, loopback Redis, and persistent evidence disk
- **Neon**: external PostgreSQL database
- **GitHub Pages**: Angular frontend

## 1. Create the Neon database

1. Create a Neon project and database.
2. Copy the **pooled** PostgreSQL connection string.
3. Ensure the URL includes SSL, for example:

   `postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require`

4. Keep the password secret. Never commit `DATABASE_URL` to Git.

## 2. Deploy with the Render Blueprint

1. Push the repository to GitHub.
2. In Render, select **New > Blueprint** and choose this repository.
3. When prompted, provide:

   | Variable | Value |
   |---|---|
   | `DATABASE_URL` | Neon pooled connection string |
   | `UMBRA_FRONTEND_ORIGINS` | Frontend origin, e.g. `https://username.github.io` |
   | `UMBRA_ADMIN_USERNAME` | Initial administrator username |
   | `UMBRA_ADMIN_PASSWORD` | Strong initial administrator password |

4. Apply the Blueprint. Render will create `umbra-api` with Redis bundled inside it.

The existing `render.yaml` does not create a Render PostgreSQL database. `DATABASE_URL` must point to Neon.

## 3. Deploy the frontend

In GitHub repository settings:

1. Enable Pages with **GitHub Actions** as the source.
2. Add repository variable `UMBRA_API_URL`, for example:
   `https://umbra-api.onrender.com`
3. Run **Deploy frontend to GitHub Pages**.

## 4. Verify deployment

Open:

- `https://YOUR-SERVICE.onrender.com/healthz`
- `https://YOUR-GITHUB-PAGES-SITE/`

The health endpoint should return `{"status":"ok"}`.

In the deployed application:

- Sign in with the initial administrator.
- Open **System Health**.
- Confirm database, cache, worker, and scheduled job status.
- Run a small hide/reveal round trip.

## Environment variables

| Variable | Required | Purpose |
|---|---:|---|
| `DJANGO_SETTINGS_MODULE` | Yes | Set to `config.settings.prod` |
| `DJANGO_SECRET_KEY` | Yes | Django signing key; Render generates this |
| `DATABASE_URL` | Yes | Neon PostgreSQL connection string |
| `REDIS_URL` | Yes | Loopback Redis broker URL (`redis://127.0.0.1:6379/0`) |
| `REDIS_CACHE_URL` | Yes | Loopback Redis cache URL |
| `UMBRA_FRONTEND_ORIGINS` | Yes | GitHub Pages or custom frontend origin |
| `UMBRA_ADMIN_USERNAME` | Yes | Initial administrator username |
| `UMBRA_ADMIN_PASSWORD` | Yes | Initial administrator password |
| `UMBRA_PROXY_HOPS` | Recommended | Usually `1` on Render |

Optional least-privilege database variables:

- `UMBRA_DB_APP_USER=umbra_app`
- `UMBRA_DB_APP_PASSWORD=<strong-neon-role-password>`

Neon database privileges must allow the migration role to create and grant the restricted role if least-privilege database setup is enabled.

## Local production-image check

```bash
docker build -f infra/docker/render.Dockerfile -t umbra/render .

docker run --rm -p 10000:10000 \
  -e DJANGO_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  -e DATABASE_URL='postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require' \
  -e REDIS_URL='redis://127.0.0.1:6379/0' \
  -e REDIS_CACHE_URL='redis://127.0.0.1:6379/1' \
  -e UMBRA_FRONTEND_ORIGINS='https://example.github.io' \
  umbra/render
```

## Neon notes

- For migrations, use a Neon role with database and schema privileges.
- Use the pooled connection string for normal application traffic.
- Configure Neon branch, backup, retention, and point-in-time recovery features according to your evidence policy.
- Neon is external to Render; Redis runs locally inside the Render web service container.

## Troubleshooting

- **Health check fails:** verify `DATABASE_URL`, `DJANGO_SECRET_KEY`, Redis connectivity, and Render logs.
- **Invalid or repeated user IP:** set `UMBRA_PROXY_HOPS=2` if Render reports an additional proxy hop.
- **CORS or CSRF failure:** verify `UMBRA_FRONTEND_ORIGINS` contains only the scheme and hostname, without a trailing slash.
- **Database role setup failure:** remove `UMBRA_DB_APP_USER` and `UMBRA_DB_APP_PASSWORD` temporarily, redeploy, and verify the Neon owner/migration role privileges.
