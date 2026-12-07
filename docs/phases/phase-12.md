# Phase 12 Report: Hardening

**Status:** Complete · 2026-12-08

## Implemented
### Retention sweeper (`apps/media_store/sweeper.py`)
* Extracted payloads carried a `retention_until` (24 h by default) that only blocked downloads; the bytes
  stayed on disk. The sweeper now deletes them:
  * **Expired files:** the blob is deleted and `StoredFile.purged_at` is set. The row stays, so operations and
    audit entries keep hash, size and type.
  * Blobs are content-addressed, so the same bytes may back a still-live row (for example an evidence item
    identical to an extracted payload). Such a blob is kept and counted as `blobs_kept_shared`.
  * **Orphaned blobs:** left by requests that stored an upload and then rolled back, such as a wrong
    extraction password under atomic requests. They are removed after a 1-hour grace period. That is far
    longer than the 180 s request timeout and the 660 s task limit, so an upload in progress is never raced.
  * **Stale `.incoming-*` temp files** are removed after the same grace period.
  * Evidence originals carry no retention date and are never touched; a test asserts this across a
    simulated ten years.
* Runs hourly through a new **`beat`** service (`UMBRA_SWEEP_INTERVAL_SECONDS`). The `sweep_store` command
  runs it by hand, with `--dry-run` to count only.
* Every sweep that removes anything writes a `store.sweep` audit entry.
* **First real run on the dev store:** 50 orphaned blobs (1.3 MB) removed. All 134 live files re-verified
  intact against their hashes afterwards.

### Least-privilege database role (`manage.py setup_db_roles`)
* Runs as the owner after `migrate` and creates or updates `UMBRA_DB_APP_USER`:
  * The role can log in, but is not a superuser and has no CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS
    rights.
  * It owns nothing, so it cannot ALTER, DROP or add triggers.
  * It cannot CREATE in `public`.
* DML on application tables, except:
  * **SELECT and INSERT only** on `audit_auditlogentry` and `cases_custodyevent`. Append-only now holds by
    grant as well as by trigger: a compromised application cannot rewrite history even by first removing
    the trigger.
  * Read-only `django_migrations`.
* Default privileges cover tables from later migrations. The command is idempotent. The password goes
  through a raw cursor as a quoted literal, never through Django's query logging.
* API, worker and beat connect as this role when `UMBRA_DB_APP_USER` is set. Migrations and tests use the
  owner (`UMBRA_DB_ROLE=owner`). `make env` generates the role's password.
* Verified live: the API reports `current_user = umbra_app`. The slice, Phase 10 and Phase 11 E2Es pass
  under it (custody, audit, counters, worker-rendered reports, admin changes).

### HTTP surface
* **Content-Security-Policy** at the edge:
  `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:;
  media-src 'self' blob:; font-src 'self' data:; connect-src 'self' (+ ws: in dev); object-src 'none';
  base-uri 'self'; form-action 'self'; frame-ancestors 'none'`.
  * Scripts come only from this origin, with no inline code and no eval.
  * File downloads keep their own `default-src 'none'; sandbox`, and browsers enforce both policies.
  * All ten E2E suites run under the policy with zero console errors, so nothing in the UI violates it.
* `Cross-Origin-Resource-Policy: same-origin` and a wider `Permissions-Policy`.
* `Cross-Origin-Opener-Policy` is left to the TLS edge: browsers ignore it on plain-HTTP non-localhost
  origins and log an error.
* **Host validation at the edge:** a default server returns 400 for any Host other than the configured
  names. Previously Django validated Host lazily, so an anonymous request with a forged Host still reached
  the application.
* **API-format errors everywhere:** unknown `/api/` paths and server errors answer as problem+json, even with
  `DEBUG=True`. Before, the dev stack returned Django's debug 404 page, which lists every URL pattern.
* **OpenAPI schema requires sign-in.** The hosted Swagger UI was removed: it loads scripts from a CDN, which
  the CSP blocks, so it would have been a broken page.

### Static typing
* mypy now runs on the backend with django-stubs and djangorestframework-stubs:
  `disallow_untyped_defs`, `check_untyped_defs`, `warn_return_any`, `strict_equality`.
* **0 errors in 90 files.** It runs in CI and in `make typecheck`. The engine was already on `mypy --strict`.
* The 18 initial findings were:
  * 9 cases of `request.user` typed `User | AnonymousUser`, fixed by one `user_of(request)` helper that
    narrows the type and fails closed with 401;
  * 2 optional-relation dereferences;
  * a return-type issue in `client_ip`;
  * 5 stale `type: ignore` comments.

## Defects found and fixed
| Defect | Effect | Fix |
|---|---|---|
| Purged/missing blob → `FileNotFoundError` | A download of a swept file inside its nominal window returned 500 | `purged_at` check gives 410 `EXPIRED`; a missing blob is now an integrity failure everywhere |
| Unknown API path under DEBUG | Debug 404 page listed the URLconf | `/api/` catch-all with problem+json |
| Forged `Host` reached Django | Lazy validation: anonymous paths never checked it | Edge default server returns 400 |
| Anonymous OpenAPI schema | The full API inventory was public | `SERVE_PERMISSIONS = IsAuthenticated` |
| Swagger UI under CSP | Page could not load its CDN scripts | Removed (no broken pages) |
| COOP on HTTP origins | Console error in every browser session | Moved to the TLS edge |

## Security probe (`e2e/security_probe.py`)
23 black-box checks through Nginx, all passing:
* **CSP:** present; `script-src` is `'self'` only; `frame-ancestors` and `object-src` are `'none'`.
* **Headers:** nosniff, `DENY`, no-referrer, CORP. The Server header shows no version.
* **Unauthenticated and malformed requests:**
  * anonymous API calls are refused, with problem+json errors
  * API responses carry the CSP
  * unknown paths return a 404 without a URL dump
  * TRACE is refused
  * the schema needs sign-in
  * a forged Host gets 400
* **CSRF and session cookie:** login without a CSRF token is refused; the session cookie is HttpOnly with
  SameSite; state changes without a token are refused.
* **Deactivation:** it ends an already-open session, and the deactivated user cannot sign in again.

## Performance baseline (`e2e/perf_smoke.py`, dev stack)
The dev stack runs gunicorn with 3 workers and `--reload`. Each request goes through Nginx.

| Request | n | Concurrency | p50 ms | p95 ms | req/s |
|---|---|---|---|---|---|
| GET `/auth/me` | 200 | 8 | 14.2 | 16.3 | 563 |
| GET `/dashboard` (platform scope) | 40 | 4 | 30.0 | 51.1 | 105 |
| GET `/operations` (page) | 60 | 4 | 36.2 | 93.8 | 95 |
| POST embed, 512² PNG, 1 KiB, encrypted | 8 | 2 | 390 | 422 | 5.1 |
| POST extract (same) | 8 | 2 | 119 | 149 | 15.9 |

Embedding is dominated by Argon2id key derivation (64 MiB, deliberate) and the quality metrics. Throughput
for stego requests is capped by design: 30 per minute per user.

## Architecture changes
* New `beat` service (Celery beat). `CELERY_BEAT_SCHEDULE` holds `media_store.sweep`.
* Migration `media_store.0002` adds `StoredFile.purged_at`.
* Commands `setup_db_roles` and `sweep_store`.
* `apps.common.auth.user_of`, plus `handler404` and `handler500`.
* The Nginx dev configuration has a default server, the CSP, and the snippet's extra headers.

## Commands
```bash
docker compose exec api python manage.py sweep_store --dry-run
UMBRA_DB_ROLE=owner python manage.py setup_db_roles       # run automatically by the api service
make typecheck
docker compose --profile e2e run --rm e2e python security_probe.py
docker compose --profile e2e run --rm e2e python perf_smoke.py
```

## Tests & results
* **Backend: 287 passed.** New:
  * `test_retention.py` (4)
  * `test_db_roles.py` (3), which prove UPDATE, DELETE, TRUNCATE, DROP TRIGGER and CREATE TABLE are refused
    for the runtime role, and that the role can still do normal work
  * `test_http_surface.py` (7)
* **mypy (backend):** 0 errors in 90 files. **Ruff:** clean.
* **Engine:** 363 passed, 12 skipped on the host (video; those pass in the container).
* **Frontend:** 34 passed.
* **E2E:** all nine suites (slice, phases 4–11) and the security probe pass under the new CSP, the Host
  rules and the runtime DB role, with zero browser console errors.

## Limitations
* `style-src` still allows `'unsafe-inline'`, because Angular injects component styles. Moving to nonces
  (`ngCspNonce` set by the edge) is planned with the production edge in Phase 13.
* In the dev stack every container gets the owner credentials from the shared `.env`, so the role split
  protects against application compromise, not against a compromised container. Phase 13's production
  compose gives the owner credentials only to a one-shot migration job.
* The role password is a quoted literal inside `CREATE/ALTER ROLE`. It would appear in the server log if
  `log_statement = 'all'` were set; it is `none` by default.
* The performance numbers come from one dev machine; treat them as a regression baseline, not capacity
  planning.

## Recommended next phase
Phase 13, deployment:
* Production compose: static Angular build behind Nginx with TLS, HSTS, COOP and a style nonce; gunicorn
  without reload; owner credentials only in the migration job.
* Backups and restore, verified with the audit-chain check.
* Demo seed data.
* User guide and final report.
