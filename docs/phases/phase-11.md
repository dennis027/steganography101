# Phase 11 Report: Analytics Dashboard and System Administration

**Status:** Complete · 2026-12-07

## Implemented
* **Dashboard aggregates** (`GET /api/v1/dashboard`, `apps/operations/dashboard.py`):
  * Computed from the records on every request. There are no counters that could drift from the data.
  * Scope follows object-level authorisation:
    * Operators and investigators see their own operations.
    * Auditors and admins see the whole platform.
    * Case figures cover only the cases the user can see.
  * Operation figures:
    * total, the 30-day window and failures in it
    * counts by operation type, with failures
    * a 14-day daily series, zero-filled
    * the top six failure codes
    * successful embeddings per algorithm
  * Analysis figures: statistical verdicts and ML labels.
  * Case figures (investigators, auditors, admins only):
    * open, on-hold and closed cases
    * evidence items and integrity mismatches
    * current (non-superseded) findings
    * finished reports
* **Dashboard UI:**
  * Four stat tiles. Investigators, auditors and admins see case tiles; operators see embedding and analysis
    tiles instead.
  * Daily operations chart: stacked bars with completed at the baseline and failed on top.
    * A 2px gap separates the segments; only the data end of each bar is rounded.
    * Each day has a hit target wider than its bar, with a tooltip.
    * A table view gives the same figures as text.
  * Breakdowns by operation type, algorithm and failure reason, plus steganalysis outcomes with their graded
    verdict badges.
  * The two chart colours (`#3aa6e8` completed, `#f85149` failed) pass the palette validator on the dark
    surface `#11161d`:
    * lightness band, chroma and contrast all pass
    * colour-blind separation ΔE 23.4 (deutan), normal vision 32.9
    * a legend names both series, so identity never depends on colour alone
* **User and role administration** (admin only):
  * `GET/POST /admin/users`: list users and create them. The password goes through Django's validators
    (minimum 12 characters, plus the common-password and similarity checks). Usernames are unique,
    ignoring case.
  * `PATCH /admin/users/{id}`: change full name, email, roles and active status. A user always keeps at
    least one role.
  * `POST /admin/users/{id}/password`: set a new password. This also clears the failure count and any
    lockout.
  * **Users are never deleted**, only deactivated, so operations, custody events and audit entries keep their
    author. Django rejects an inactive user's existing session on its next request.
  * **Last-admin guard:** the last active administrator cannot be deactivated or lose the ADMIN role, even
    by themselves. The API returns `LAST_ADMIN` (409).
  * Audited as `admin.user.create`, `admin.user.update` (changed fields, resulting roles and status) and
    `admin.user.password_reset`.
    * Passwords never reach the audit log; the tests assert this.
    * The views carry `sensitive_post_parameters`, so Django error reports leave out the password too.
* **Effective configuration** (`GET /admin/system`), read-only:
  * every `UMBRA_MAX_*` limit, with its unit
  * lockout policy, rate limits, retention, secure cookies and debug mode
  * engine version, algorithm count, whether ffmpeg is available, and the pinned ML model's hash

  Limits stay environment-only by design: a browser session, even an administrator's, cannot raise the
  resource limits that protect the workers.
* **System Settings page** (`/settings`, ADMIN): two tabs, "Users & roles" and "Limits & system". This
  replaces the last module labelled Planned; every module in the navigation is now built.

## Defects found and fixed
* **Chart bars swallowed hover:** the bar paths were drawn above the hit targets and blocked their pointer
  events, so hovering directly on a bar showed no tooltip. The E2E caught it. Marks now have
  `pointer-events: none`.
* **Chart text scaling:** the SVG viewBox was much narrower than the panel, so axis text rendered at about
  1.6× its size. The chart now uses a viewBox close to its rendered width.
* **Email field styling:** the global input style omitted `input[type=email]`.

## Architecture changes
* `apps.accounts.admin_views`, mounted at `/api/v1/admin/` through `admin_urlpatterns`.
* `apps.operations.dashboard`, mounted at `/api/v1/dashboard`.
* Frontend:
  * `features/dashboard/dashboard-util.ts`: pure chart geometry (nice scale, stacked bars, data-end
    rounding) with unit tests.
  * `features/settings/settings.ts`.

## API
| Method | Path | Roles |
|---|---|---|
| GET | `/dashboard` | any signed-in user (scope differs) |
| GET, POST | `/admin/users` | ADMIN |
| PATCH | `/admin/users/{id}` | ADMIN |
| POST | `/admin/users/{id}/password` | ADMIN |
| GET | `/admin/system` | ADMIN |

## Commands
```bash
docker compose exec -T api sh -c "pytest -q -p no:cacheprovider tests/api/test_phase11.py"
docker compose --profile e2e run --rm e2e python phase11_test.py
```

## Tests & results
* **Backend: 273 passed.** New:
  * `tests/api/test_phase11.py` (12 tests):
    * dashboard scope (own vs platform)
    * case figures following membership
    * admin-only access for every other role
    * create with policy validation and duplicate check, with no password in the audit log
    * role and active changes
    * the last-admin guard
    * password reset unlocking the account
    * system info
  * Three authorisation-matrix rows.
* **Frontend: 34 passed** (4 new, for the dashboard geometry); the production build succeeds.
* **E2E** `phase11_test.py` **passed**:
  * operator dashboard: chart tooltip, 14-row table view, no settings access
  * admin dashboard: platform scope
  * a weak password is rejected
  * a user is created, given a second role, deactivated, reactivated and given a new password
  * self-deactivation is refused with the last-admin message
  * the limits tab shows the limits
  * the new user signs in and sees both roles' modules
* The slice and Phase 10 E2Es still pass. The slice test's "Planned" assertion was replaced, because no module
  is Planned any more.

## Limitations
* The dashboard is computed on each request. That is fine for tens of thousands of operations; past that, the
  daily series would need a materialised rollup.
* An administrator sets passwords directly, and nothing forces a change at next sign-in. Users can change
  their own password from the API (`/auth/password`), but that has no UI yet.
* There is no email delivery, so invitations and resets are handed over out of band.

## Recommended next phase
Phase 12, hardening:
* Content-Security-Policy and other security headers.
* A sweeper for expired extracted files and orphaned blobs.
* Static typing (mypy) in the backend.
* A database role split, so the application cannot UPDATE or DELETE audit and custody rows even without the
  triggers.
* Security and performance tests.
