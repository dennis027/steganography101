# Phase 0.5 Report: Foundation

**Status:** Complete · 2026-12-07

## Implemented
- Monorepo layout: `engine/` (framework-free `umbra` package), `backend/` (Django 5.2 + DRF),
  `frontend/` (Angular 22), `infra/`, `e2e/`, `docs/`.
- Docker Compose dev stack: Nginx edge (only published port, bound to 127.0.0.1:8080),
  gunicorn API, Celery worker, PostgreSQL 16, Redis 7 (password, no persistence), Angular dev server.
- Hardened containers: non-root, `cap_drop: ALL`, `no-new-privileges`, tmpfs scratch, worker memory/PID limits.
- Settings split (base/dev/test/prod); secrets only from the environment; `make env` generates random secrets;
  prod settings refuse a weak `DJANGO_SECRET_KEY`.
- Custom `User` model created before the first migration; `/healthz`, `/readyz` (DB, Redis, storage).
- JSON structured logging with request IDs and secret scrubbing; RFC 7807 errors.
- CI workflow (engine lint/type/test, backend tests on Postgres, frontend build, gitleaks); ADR-001…010.

## Commands
```bash
make env && make up            # http://localhost:8080
curl localhost:8080/readyz     # {"status":"ok","checks":{"database":"ok","redis":"ok","storage":"ok"}}
make test-engine && make test-backend
```

## Deviations
- **uv → pip**: the network here is slow; plain pip with a BuildKit cache mount is used. A lockfile
  (`pip-compile`/`uv lock`) is an outstanding task.
- Host has no Node or FFmpeg; both run only in containers (by design).

## Known limitations / outstanding
- CI workflow is written but not yet exercised on GitHub (no remote configured).
- No production compose file yet (Phase 13).
