# Feature pack 2: ten more features

These features were added after the first feature pack ([features-pack.md](features-pack.md)). Each one has backend tests and an end-to-end test. The end-to-end tests are `e2e/features2_tools_test.py`, `features2_cases_test.py` and `features2_admin_test.py`.

The project rules still hold. Nothing extracted or carved is executed. No password or code is stored or logged. Every statistical result is reported as an indication, not as proof.

## Features

| # | Feature | Where | What it does |
|---|---|---|---|
| 1 | File profile | Forensic Tools › File profile | Works on any file. It finds the real file type from the content and flags an extension that doesn't match. It maps entropy block by block, with a bias correction so small blocks of random data read close to 8 bits. It lists high- and low-entropy regions, a byte histogram, and printable ASCII and UTF-16 strings. URLs, e-mail addresses, IP addresses, keys, keywords and base64 runs are tagged as notable. Investigators also see any hash-set matches. |
| 2 | JPEG analysis | Forensic Tools › JPEG | Reads the quantization tables and estimates the quality. A table that matches the libjpeg reference tables exactly at one quality gives an exact estimate; other tables are labelled approximate. It also reports chroma subsampling, the coding process (baseline or progressive), the APP and COM segments, and any bytes after the end-of-image marker. Pixels are never decoded. |
| 3 | Spectrogram | Forensic Tools › Spectrogram | A short-time Fourier transform (Hann window, FFT size 256–2048) of a PCM WAV file. It also reports peak and RMS level in dBFS, DC offset, and how the energy splits across frequency bands. A note appears when more than 5 % of the energy is above 16 kHz. For long recordings, each column averages up to 8 windows, and the page shows how much of the audio was analysed. |
| 4 | Hash sets | Hash Sets | Known-bad, watch-list and known-good lists of SHA-256 values. Import accepts plain lists, `sha256sum` output and CSV; MD5 and SHA-1 lines are counted and skipped. Every newly registered evidence item is checked against active sets. Importing into a set, or resuming a paused one, re-checks existing evidence in the background. A known-bad or watch-list match alerts the case lead and analysts; a known-good match is recorded silently. Sets can be exported to CSV, and hashes can be looked up in batches. |
| 5 | Case tasks | Case › Tasks; Dashboard › My open tasks | Tasks have a title, details, priority, due date, an optional evidence item and an assignee. The assignee must be a lead or analyst on the case. Assignment and completion send notifications. An hourly job sends one reminder per task per day when a task is due or overdue. |
| 6 | Case discussion | Case › Discussion | Comments are append-only, enforced by a database trigger and by the runtime role's grants. `@username` mentions are suggested as you type and notify only members of the case. Mentions are rendered as text segments, never as HTML. |
| 7 | Activity timeline | Case › Timeline | One newest-first feed with ten event types: case status, members, evidence, custody, analyses, findings, reports, tasks, discussion and hash-set matches. It is built from the existing records, so nothing is stored twice. |
| 8 | Case export bundle | Case header › Export bundle | A ZIP containing the case record, the evidence register (CSV and JSON), custody, findings with corrections, tasks, discussion, timeline, hash-set matches, reports and a README. `SHA256SUMS` covers every file. Case members can include the originals: each is re-hashed before it is added, and each inclusion is written to custody. Auditors get the bundle without originals. |
| 9 | Sign-in activity and alerts | My Account › Sign-in activity | Shows the last 50 sign-in attempts from the audit log and a list of known devices, which can be forgotten. A device is a browser/OS label plus network (/24 for IPv4, /48 for IPv6). Three alerts are sent: the user is told about a sign-in from a new device, except on their first sign-in. The user and all admins are told when an account is locked. Admins are told, once per hour, when one IP address reaches 20 failed attempts within 15 minutes. |
| 10 | System health | System Health (admin) | Nine live checks: database, cache and queue depths, background workers, scheduled jobs (heartbeats show overdue or failed runs), disk space, jobs from the last 24 hours (including stuck ones), evidence integrity, security posture (debug mode, insecure cookies, admins without 2FA, locked accounts) and the audit log. A failing check is reported, never raised. The page refreshes every 15 s while it is visible. |

## New API endpoints

- **Tools:**
  - `POST /api/v1/tools/profile`
  - `POST /api/v1/tools/jpeg`
  - `POST /api/v1/tools/spectrogram`
- **Hash sets:**
  - `GET|POST /api/v1/hashsets`
  - `GET|PATCH|DELETE /api/v1/hashsets/{id}`
  - `GET|POST /api/v1/hashsets/{id}/entries`
  - `DELETE /api/v1/hashsets/{id}/entries/{sha256}`
  - `GET /api/v1/hashsets/{id}/export.csv`
  - `POST /api/v1/hashsets/lookup`
  - `GET /api/v1/hashsets/matches`
- **Cases:**
  - `GET|POST /api/v1/cases/{id}/tasks`
  - `PATCH|DELETE /api/v1/tasks/{id}`
  - `GET /api/v1/tasks/mine`
  - `GET|POST /api/v1/cases/{id}/comments`
  - `GET /api/v1/cases/{id}/timeline?kinds=`
  - `GET /api/v1/cases/{id}/bundle.zip[?originals=1]`
- **Account:**
  - `GET /api/v1/auth/signins`
  - `DELETE /api/v1/auth/devices/{id}`
- **Admin:**
  - `GET /api/v1/admin/health`

## New settings (environment)

| Variable | Default | Purpose |
|---|---|---|
| `UMBRA_HASHSET_MAX_ENTRIES` | 2,000,000 | Maximum entries per hash set |
| `UMBRA_HASHSET_MAX_IMPORT_LINES` | 500,000 | Maximum lines per import |
| `UMBRA_HASHSET_MAX_IMPORT_BYTES` | 64 MiB | Maximum size of an import file |
| `UMBRA_BUNDLE_MAX_BYTES` | 1 GiB | Maximum total size of originals in one bundle |
| `UMBRA_TASK_REMINDER_INTERVAL_SECONDS` | 3600 | How often due-task reminders are checked |
| `UMBRA_LOGIN_IP_ALERT_THRESHOLD` | 20 | Failed sign-ins from one IP before admins are alerted |
| `UMBRA_LOGIN_IP_ALERT_WINDOW_SECONDS` | 900 | Window for that count |

## Migrations

- `hashsets.0001_initial`
- `cases.0004_casecomment_casetask`
- `cases.0005_comment_append_only` adds triggers. `setup_db_roles` now also revokes UPDATE, DELETE and TRUNCATE on `cases_casecomment` from the runtime role. The api container runs it at start-up.
- `accounts.0003_logindevice`

## Limitations

- **Hash sets:**
  - Matching needs an exact SHA-256 match. A re-saved, resized or re-encoded copy will not match. That needs perceptual hashing, which is not implemented.
  - Only SHA-256 is accepted. NSRL-style MD5 or SHA-1 lists need SHA-256 values.
  - Evidence is matched at registration and when a set is imported or resumed. A file uploaded to batch analysis is not matched, because it is not evidence.
- **JPEG quality** is exact only for encoders that use the libjpeg reference tables. For camera, phone and Photoshop tables it is the closest libjpeg quality. Double-compression detection is not included.
- **Spectrogram:** channels are mixed to mono, so content placed in only one channel, in opposite phase, is weakened.
- **New-device alerts:**
  - The device key includes the network, so moving between networks (home, office, mobile) raises an alert on each new network.
  - Browsers are identified from the user-agent string, which a client can set to anything.
  - Lock-out and per-IP alerts depend on the cache, so they are skipped while Redis is down. The sign-in itself still works.
- **System health:**
  - Scheduled jobs report "no run recorded yet" until each job has run once after an upgrade or a cache flush.
  - The worker check waits up to 1 s for replies.
- **Bundles:** the bundle is built in the request into a temporary file, so a case with very large originals takes as long as reading them. The size cap applies.
