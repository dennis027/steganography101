# Phase 3.5 Report: Vertical Slice (Integration)

**Status:** Complete · 2026-12-07

## Implemented
**Backend**
- Session auth: CSRF-protected login (including anonymous login, see below), lockout after 5 failures
  (15 min), generic error messages (no user enumeration), password change, demo user seeding.
- Role permissions (Admin / Investigator / Operator / Auditor) with object-level scoping.
- Hash-chained, append-only audit log: SHA-256 chain, advisory-locked appends, detail allow-list,
  Postgres trigger blocking UPDATE/DELETE/TRUNCATE, `/audit/verify`.
- Content-addressed blob store (paths from hashes only; integrity checked on read).
- Endpoints: `/auth/*`, `/algorithms`, `/stego/image/{capacity,embed,extract}`, `/operations`,
  `/files/{id}`, `/files/{id}/download`, `/audit`, `/audit/verify`.
- Safe downloads: `attachment`, `nosniff`, sandbox CSP, `application/octet-stream` for extracted payloads.

**Frontend**: login, shell with role-aware navigation and Planned badges, dashboard (recent activity),
embed, extract, operations history/detail, audit log with chain verification.

## Defects found and fixed by tests
1. **Login CSRF**: DRF only enforces CSRF for authenticated sessions; anonymous login accepted cross-site
   POSTs. Fixed with `csrf_protect` on the login view.
2. **Log scrubber crash**: redacting before `%`-formatting removed placeholders and broke `getMessage()`.
   Fixed by formatting first, then scrubbing.
3. **Angular guards (NG0203)**: `inject()` after `await` broke deep links to guarded routes.
4. Capacity overhead overstated for text payloads (filename TLV assumed).

## Tests & results
| Suite | Result |
|---|---|
| Engine (unit, property, golden, CLI) | 130 passed · 90% coverage · mypy --strict clean |
| Backend (API, authz matrix 8 endpoints × 6 roles, malicious uploads, secret canary, audit chain) | 89 passed · 93% coverage |
| Frontend unit (Vitest) | 11 passed |
| E2E (Playwright, real stack) | PASSED: login → encrypted embed → download → extract → wrong password → role denial → audit verify |

## Commands
```bash
make up
docker compose exec -e UMBRA_DEMO_PASSWORD='…' api python manage.py seed_users
docker compose --profile e2e run --rm e2e      # screenshots in e2e/artifacts/
```

## Known limitations
- Dashboard shows recent personal activity only; platform-wide aggregates arrive in Phase 11.
- Extracted payload blobs remain on disk after their 24 h download window until a sweeper exists (Phase 10/12).
- The Postgres trigger can be bypassed by a superuser (`session_replication_role=replica`); the hash chain
  then detects the change (tested). External anchoring of the head hash comes with reports (Phase 10).
