# Feature pack: 20 product features

Added after Phase 12. Each feature has backend tests, and the user-facing ones have an end-to-end
test in `e2e/features_*_test.py`. None of them executes extracted content, stores or logs a
password, or reports a statistical indication as certain.

## Features

| # | Feature | Where | Notes |
|---|---|---|---|
| 1 | Metadata inspector | Forensic Tools › Metadata | EXIF, GPS (decimal and map link), PNG text chunks, XMP and ICC; privacy findings |
| 2 | Metadata scrubber | Forensic Tools › Scrub | Byte-level for PNG and JPEG, so pixels and JPEG quality are unchanged; lists what was removed |
| 3 | Error level analysis | Forensic Tools › ELA | Adjustable resave quality; warns when the source is not JPEG |
| 4 | Bit-plane viewer | Forensic Tools › Bit planes | Any channel and bit, with the ones ratio |
| 5 | Hidden-data scanner and carving | Forensic Tools › Hidden data | Data after the format's end marker plus embedded signatures; carved bytes download as inert binary (`Content-Security-Policy: sandbox`) |
| 6 | Image diff | Forensic Tools › Diff | Amplified difference, changed-pixel mask, PSNR |
| 7 | Hash calculator | Forensic Tools › Hashes | MD5, SHA-1, SHA-256 and SHA-512 computed in the browser; pure-TS fallback where WebCrypto is unavailable (plain HTTP on a LAN) |
| 8 | Text steganography | Text Steganography | `text.zerowidth.v1` (code 96): zero-width characters, 2 bits each, with the same encrypted container as the other media |
| 9 | Batch steganalysis | Batch Steganalysis | One file per request, so the 4-files-per-request upload limit is unchanged; at most 50 per batch; results ranked by verdict |
| 10 | CSV exports | Operations, Audit Log, case evidence register | Streamed and capped at `UMBRA_EXPORT_MAX_ROWS`; formula-injection escaping; every export is audited; audit CSV includes both chain hashes |
| 11 | Notification centre | Bell in the top bar | Background jobs, batch completion, case membership and integrity alerts; deduplicated |
| 12 | Nightly integrity re-verification | Celery beat `cases.reverify_evidence` | Runs as the reserved, non-interactive `umbra-system` account; custody records only changes of result; a mismatch alerts case leads and admins. Manual run: `python manage.py verify_evidence` |
| 13 | Global search | Ctrl K palette | Cases, evidence and operations by number, title, filename, id or SHA-256 prefix (8+ hex characters), always within the caller's existing visibility |
| 14 | Getting-started checklist | Dashboard | Steps per role; each tick is read from real records |
| 15 | Passphrase generator and strength meter | Every password field | Random pronounceable words via `crypto.getRandomValues` with exact entropy (about 89 bits); typed passwords get a labelled estimate |
| 16 | Embedding presets | Embed pages › Protection | Algorithm, profile, encryption, compression and ECC; never a password |
| 17 | Two-factor sign-in | My Account › Two-factor | RFC 6238 TOTP with replay protection; secret AES-GCM encrypted at rest; 10 single-use, hashed recovery codes; admin reset for lost devices |
| 18 | Personal API tokens | My Account › API tokens | `Authorization: Bearer umb_…`; stored as SHA-256; expiry of 7, 30, 90 or 365 days; revocable; carry the user's roles but cannot reach account-security or admin endpoints |
| 19 | My Account | User chip in the top bar | Profile, password change (signs out other sessions), sessions list with sign-out |
| 20 | Public landing page | `/` for visitors | Lists only modules that are live; signed-in users are redirected to the dashboard |

## New API endpoints

- **Tools:**
  - `POST /api/v1/tools/{metadata,scrub,ela,bitplane,hidden,carve,diff}`
  - `POST /api/v1/stego/text/{embed,extract}`
- **Batch analysis:** `POST /api/v1/analysis/batch`, `GET /api/v1/analysis/batch/{id}`, `POST …/{id}/files`, `POST …/{id}/start`
- **Notifications and search:**
  - `GET /api/v1/notifications`, `POST /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/read-all`
  - `GET /api/v1/search?q=`
- **Exports:**
  - `GET /api/v1/operations/export.csv`
  - `GET /api/v1/audit/export.csv`
  - `GET /api/v1/cases/{id}/evidence.csv`
- **Presets:** `GET|POST /api/v1/presets`, `DELETE /api/v1/presets/{id}`
- **Account:**
  - `PATCH /api/v1/auth/me`, `GET /api/v1/auth/onboarding`, `POST /api/v1/auth/login/verify`
  - `/api/v1/auth/sessions[/revoke-others|/{id}]`
  - `/api/v1/auth/2fa[/setup|/confirm|/disable|/recovery-codes]`
  - `/api/v1/auth/tokens[/{id}]`
  - `POST /api/v1/admin/users/{id}/reset-2fa`

## New settings (environment)

| Variable | Default | Purpose |
|---|---|---|
| `UMBRA_REVERIFY_INTERVAL_SECONDS` | 86400 | Evidence re-verification interval |
| `UMBRA_BATCH_MAX_FILES` | 50 | Files per batch |
| `UMBRA_THROTTLE_SEARCH` | 120/min | Search rate limit |
| `UMBRA_THROTTLE_BATCH` | 120/min | Batch upload rate limit |

## Migrations

- `notifications.0001_initial`
- `accounts.0002_account_security`
- `operations.0003_operation_kind_text_batch`
- `operations.0004_embedpreset`

After migrating, run `setup_db_roles` again so the runtime role is granted access to the new tables. The default privileges already cover new tables, so this is a safety step.

## Limitations

- **2FA enrolment has no QR code.** No QR library is installed, so enrolment shows the setup key and an `otpauth://` link. Every TOTP app supports entering the key manually. A QR code would need a small dependency such as `segno`.
- **Invalid tokens return 403, not 401.** A revoked or invalid API token is rejected with 403 rather than 401 with `WWW-Authenticate`, because session authentication is listed first and DRF takes the challenge from it.
- **Notifications are polled, not pushed.** The bell checks every 30 seconds while the tab is visible.
- **Zero-width text steganography is fragile.** Many chat apps, mail clients and editors strip or normalise zero-width characters. The text page says so.
- **The password strength meter is an estimate.** The server-side password policy is what's enforced.
