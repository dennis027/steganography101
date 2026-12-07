# 03 — System Architecture & Technology Justification

Status: Phase 0 deliverable · Last updated: 2026-12-07

Working name: **Umbra** (*Steganography, Steganalysis & Media Forensics Platform*).
The engine package is `umbra`. Rename freely; nothing depends on it.

---

## 1. Architectural principles

1. **Engine first, framework second.** All media, crypto, steganalysis and ML
   logic lives in a framework-free Python package (`engine/`). Django is an
   *adapter*: it handles auth, validation, storage, persistence and
   orchestration, and calls engine interfaces.
2. **Pure functions over bytes and arrays.** Engine functions take
   `numpy.ndarray`/`bytes` and return typed result objects. They touch no
   filesystem, network or database. This makes them trivially testable and
   safe to run in a sandboxed worker.
3. **Immutable evidence.** Originals are stored once, content-addressed by
   SHA-256, read-only. Everything else is a *derived artefact* linked to its
   parent.
4. **Secrets never travel through infrastructure.** Passwords are used
   in-process during one request and then discarded. They are never written to
   the DB, logs, Redis or Celery messages.
5. **Async for heavy, sync for secret.** Long analysis jobs go to Celery.
   Password-bearing operations (embed/extract with a password) run synchronously
   in the API worker with bounded input sizes (see §5.3).
6. **Honest outputs.** Every analytical result carries method, parameters,
   statistic, threshold, confidence level and limitations.

---

## 2. Challenges to the proposed architecture

The brief invites pushback. These are the changes I recommend, each with its
reason. Items marked ✅ need no decision from you; items marked ❓ are open
questions for you to confirm.

| # | Proposed | Concern | Recommendation |
|---|---|---|---|
| C1 ✅ | Celery handles "expensive processing", implicitly including encrypted embed/extract | Celery serialises task arguments into Redis. **Passwords would sit in the broker** (and in result backends, retries and monitoring tools) | Password operations run synchronously in the API process (bounded size, Argon2 concurrency semaphore). Celery only gets secret-free jobs (analysis, ML, robustness tests, video without password, report rendering). For encrypted *video*, see C9 |
| C2 ✅ | JWT implied by "Angular + REST" conventions | JWT in `localStorage` is XSS-exfiltrable; revocation is awkward; we are same-origin behind Nginx anyway | **Django session cookie** (`HttpOnly`, `Secure`, `SameSite=Strict`) + CSRF token header. Simpler, revocable, ASVS-friendly |
| C3 ✅ | OpenCV, scikit-image, SciPy **and** librosa all in the core stack | Large overlapping dependencies; librosa pulls numba/llvmlite (~150 MB) for features we do not need early | Core: Pillow (I/O), NumPy (bit ops), SciPy (DCT, stats), scikit-image (SSIM only), soundfile (WAV), **PyWavelets** (DWT, missing from the brief). OpenCV-headless and librosa are added **only** when a phase demonstrates a need |
| C4 ✅ | DCT steganography (implied: on JPEG) | Pillow/OpenCV cannot access JPEG quantised coefficients | Phase 4: DCT-QIM on lossless output, robustness *measured* against JPEG recompression. JPEG-native (JSteg/F5) is a stretch goal via `jpeglib`, after verifying the package |
| C5 ✅ | PyTorch in the stack | About 2 GB image; GPU unlikely on target hardware | Separate optional `ml-worker` image with its own queue. Core ML is scikit-learn; the CNN is an experiment |
| C6 ✅ | Celery Beat listed | No scheduled requirement exists yet | Omit until needed. The first plausible use is temp-file sweeping or nightly audit-chain verification, which a management command plus cron could also do |
| C7 ❓ | Full-stack integration in Phase 11 | Twelve phases of engine work before any UI/API integration is a **big-bang integration risk**, and the portfolio is not demoable until the very end | Insert a thin **vertical slice (Phase 3.5)**: Docker stack, auth, one embed/extract/capacity flow end to end in Angular. Later phases each add API + UI for their engine. Phase 11 becomes polish/dashboard, not first integration |
| C8 ✅ | Plaintext "format marker" in payload | A fixed magic number is a perfect detection signature: any warden can grep LSBs for it | Two container profiles: **marked** (magic in clear; good for teaching and for forensic self-identification) and **stealth** (password required; no plaintext structure; all bits look random). See [04](04-payload-container-spec.md) |
| C9 ✅ | Video encryption with Celery (follows from C1) | Video embedding is slow and must be async, yet needs the key | API derives the key synchronously (Argon2), encrypts the payload in-process, and stores the **already-encrypted container** as a short-lived temp blob. The Celery task receives only the blob ID, embeds the opaque bytes and deletes the blob. Extraction is the reverse: the worker extracts ciphertext, and the API decrypts it synchronously on request |
| C10 ✅ | "Security: authentication and authorization" | Dual-use risk: a hiding tool for exfiltration | Authenticated use only, full audit of embed operations, per-user quotas, admin-controlled self-registration (off by default). Documented in the threat model |
| C11 ✅ | PDF reports (unspecified tooling) | Needs a deterministic renderer | **WeasyPrint** (HTML/CSS → PDF) with charts rendered server-side by **matplotlib** (static PNG/SVG). The same HTML template feeds the UI preview |
| C12 ✅ | Storage unspecified | Object storage (S3/MinIO) adds a service | Local Docker volume behind Django's `Storage` API with a content-addressed layout. Swapping to S3 later is a settings change |
| C13 ❓ | Phase 9 video before Phase 10 forensics | Video is the lowest-value and highest-cost module for a forensics portfolio | Option: swap to do **Phase 10 (forensics) before Phase 9 (video)**. The full investigation demo then exists earlier. See roadmap |

---

## 3. High-level architecture

```mermaid
flowchart LR
  subgraph Client
    A[Angular SPA]
  end
  subgraph Edge
    N[Nginx<br/>TLS, static, upload size limits,<br/>security headers]
  end
  subgraph App["Django API (gunicorn)"]
    API[DRF views<br/>validation, authz]
    SVC[Application services<br/>orchestration]
    ENG1[umbra engine<br/>sync ops: capacity, small embed/extract, crypto]
  end
  subgraph Workers
    W1[Celery worker: analysis<br/>steganalysis, metrics, robustness, reports]
    W2[Celery worker: media<br/>audio/video, large images]
    W3[Celery worker: ml<br/>optional image with PyTorch]
  end
  R[(Redis<br/>broker + result meta)]
  P[(PostgreSQL)]
  S[(Evidence store<br/>content-addressed volume)]
  T[(Scratch tmpfs<br/>per-job temp dirs)]

  A -- HTTPS JSON/multipart --> N --> API --> SVC
  SVC --> ENG1
  SVC -- enqueue job id only --> R --> W1 & W2 & W3
  SVC <--> P
  W1 & W2 & W3 <--> P
  SVC <--> S
  W1 & W2 & W3 <--> S
  W1 & W2 & W3 --- T
```

### 3.1 Component responsibilities

| Component | Responsibility | Must NOT |
|---|---|---|
| Angular SPA | UX, visualisation, client-side pre-checks, polling job status | Hold secrets beyond the form submit; perform authoritative validation |
| Nginx | TLS termination, static files, `client_max_body_size`, rate limiting, security headers, proxy to API | Serve uploaded/extracted files directly (always via Django authz) |
| Django API | AuthN/Z, input validation, file sniffing, evidence registration, operation records, audit log, orchestration, job dispatch | Contain algorithm logic |
| umbra engine | Algorithms, containers, crypto, metrics, steganalysis, ML features/inference | Import Django; do I/O beyond `bytes`/arrays (except explicit `io` helpers for CLI) |
| Celery workers | Run engine functions on stored artefacts by ID, write results back | Receive passwords or keys |
| PostgreSQL | Metadata, operations, results, cases, audit chain | Store file bytes |
| Redis | Broker, short-lived task metadata, rate-limit counters | Hold anything sensitive; persist long-term |
| Evidence store | Write-once blobs at `sha256/ab/cd/<hash>` | Be web-served directly |

---

## 4. Engine (`umbra`) internal design

```
engine/src/umbra/
├── core/            # framework-free primitives
│   ├── bits.py          # bytes <-> bit arrays (NumPy, vectorised)
│   ├── container.py     # payload container encode/decode (spec 04)
│   ├── errors.py        # typed exception hierarchy with stable error codes
│   ├── types.py         # dataclasses: CoverInfo, CapacityReport, EmbedResult...
│   └── registry.py      # algorithm registry by stable ID
├── crypto/
│   ├── kdf.py           # Argon2id wrapper, parameter bounds
│   ├── aead.py          # AES-256-GCM seal/open
│   └── keys.py          # HKDF key separation (enc key, PRNG seed, length mask)
├── codec/
│   ├── compression.py   # zlib (zstd optional later)
│   └── ecc.py           # Hamming(7,4), Reed–Solomon (reedsolo), interleaver
├── image/
│   ├── io.py            # safe load (limits, mode normalisation), save PNG
│   ├── algorithms/
│   │   ├── base.py      # EmbeddingAlgorithm protocol
│   │   ├── lsb_sequential.py
│   │   ├── lsb_random.py
│   │   ├── lsb_adaptive.py
│   │   ├── lsb_matching.py
│   │   ├── dct_qim.py
│   │   └── dwt.py
│   └── transforms.py    # attacks for robustness tests (JPEG, resize, crop, noise)
├── audio/
│   ├── io.py · algorithms/lsb.py · algorithms/echo.py
├── video/
│   ├── ffmpeg.py        # subprocess wrapper: probe, decode to rawvideo, encode FFV1
│   └── frames.py        # frame selection + per-frame framing
├── metrics/
│   ├── image.py         # MSE, PSNR, SSIM, diff maps
│   └── audio.py         # SNR, segSNR, MSE
├── analysis/            # steganalysis
│   ├── base.py          # Detector protocol, DetectorResult, IndicatorLevel
│   ├── histogram.py · lsb_stats.py · chi_square.py · rs.py · spa.py
│   ├── correlation.py · structure.py (container/trailing-data checks)
│   ├── compare.py       # original vs suspect
│   └── verdict.py       # versioned aggregation rules
├── ml/
│   ├── features/ (spam.py, srm_lite.py, lsb_feats.py)
│   ├── dataset.py       # manifest-driven generator
│   ├── train.py · evaluate.py · infer.py
├── forensics/
│   ├── hashing.py       # streaming SHA-256/MD5
│   └── metadata.py      # format sniffing, EXIF/PNG chunks, media properties
└── cli.py               # `umbra` command (Typer or argparse)
```

### 4.1 Core interface (sketch; finalised in Phase 1)

```python
class EmbeddingAlgorithm(Protocol):
    id: ClassVar[str]                 # e.g. "image.lsb.sequential.v1"
    media: ClassVar[MediaKind]        # IMAGE | AUDIO | VIDEO_FRAME

    def capacity(self, cover: np.ndarray, params: AlgoParams) -> CapacityReport: ...
    def embed(self, cover: np.ndarray, bits: np.ndarray, params: AlgoParams,
              key: PositionKey | None) -> np.ndarray: ...
    def extract(self, stego: np.ndarray, n_bits: int, params: AlgoParams,
                key: PositionKey | None) -> np.ndarray: ...
```

Algorithms deal **only in bits**. The `Pipeline` composes:

```
payload bytes
  → InnerPayload (metadata TLV + data)
  → compress?            (codec.compression)
  → encrypt?             (crypto.aead, key from crypto.kdf)
  → ECC?                 (codec.ecc, + interleave)
  → container framing    (core.container)
  → bits → algorithm.embed
```

Extraction runs the reverse, and the **container header tells the pipeline what
to undo**. The algorithm ID is a stable, versioned string, so old stego files
stay decodable after algorithm improvements.

### 4.2 Error model
`UmbraError(code, message, details)`, with subclasses such as
`CapacityExceeded`, `NoPayloadFound`, `CorruptPayload`, `UnsupportedVersion`,
`AuthenticationFailed`, `UnsupportedMedia` and `ResourceLimitExceeded`. Django
maps the codes to RFC 7807 problem responses. Messages are static strings, so
user data is never interpolated (no leaks through errors).

---

## 5. Backend (Django) design

### 5.1 Django apps
| App | Responsibility |
|---|---|
| `accounts` | Custom user, roles, login/lockout, password policy |
| `media_store` | `StoredFile` model, content-addressed storage, upload sniffing/validation, safe download responses |
| `operations` | Embed/extract/capacity/compare operation records + sync services + Celery tasks |
| `analysis` | Steganalysis jobs, detector results, verdicts, ML inference jobs |
| `ml_registry` | Model metadata, model cards, active model selection |
| `cases` | Cases, evidence items, custody events, findings |
| `reports` | Report generation (WeasyPrint), report records |
| `audit` | Append-only hash-chained audit log, middleware/helpers, chain verification |
| `dashboard` | Aggregated read-only statistics endpoints |
| `common` | Error mapping (problem+json), pagination, permissions base classes, structured logging |

### 5.2 Request lifecycle (sync embed with password)
1. Nginx enforces body-size limit and forwards to gunicorn.
2. DRF auth: session + CSRF; role permission check.
3. The upload streams to a **per-request temp dir** (`0700`, on tmpfs) and is
   sniffed by magic bytes, then decoded under pixel/frame limits.
4. The cover is registered as a `StoredFile` (hash computed while streaming).
5. The service calls the engine pipeline. The password is held as a local
   variable only.
6. The stego output is stored as a derived `StoredFile` and the `Operation` row
   written (parameters without secrets).
7. An audit entry is appended, the temp dir removed (`finally`), and the
   response returned with the stego file ID, metrics and capacity report.

### 5.3 Async job lifecycle (analysis)
1. `POST /analysis/image` → validate → register file → create `Operation(status=QUEUED)`.
2. Enqueue `run_image_analysis.delay(operation_id)`. **Only the ID** crosses Redis.
3. The worker loads the file from the evidence store, **verifies its hash**, runs
   the detectors, writes `DetectorResult` rows plus the verdict, and sets
   `status=SUCCEEDED/FAILED`.
4. The client polls `GET /operations/{id}`. Progress is stored in the DB
   (`progress` field), not a Celery result backend, so it is visible in the
   audit and survives Redis flushes.

Worker hardening: `task_acks_late`, `worker_prefetch_multiplier=1`, soft/hard
time limits per queue, `worker_max_memory_per_child`, separate queues
(`analysis`, `media`, `ml`).

### 5.4 Synchronous size limits
Password-bearing sync operations are capped (default: images ≤ 25 MP, audio
≤ 100 MB) so API workers cannot be pinned. Argon2 runs behind a process-local
semaphore, plus per-user rate limits in Redis.

---

## 6. Frontend (Angular) design

- **Angular (current LTS at implementation time), standalone components,
  signals**, strict TypeScript, SCSS design tokens.
- Feature-sliced structure:

```
frontend/src/app/
├── core/        # auth guard, CSRF interceptor, error interceptor, API client (generated from OpenAPI)
├── shared/      # ui kit: dropzone, capacity-meter, image-compare-slider, verdict-badge, job-progress
├── features/
│   ├── dashboard/  ├── stego-image/  ├── stego-file/   ├── stego-audio/
│   ├── algorithms/ ├── analysis/     ├── ml/           ├── video/
│   ├── cases/      ├── evidence/     ├── reports/      ├── audit/   └── settings/
└── layout/      # shell, role-aware nav ("Planned" badges for unreleased modules)
```

- **API client generated** from the drf-spectacular OpenAPI schema
  (`openapi-typescript` or `ng-openapi-gen`) so types cannot drift.
- Charts: **Chart.js** (via `ng2-charts`) for histograms, curves and bars. The
  LSB plane and difference maps are server-rendered PNGs shown in `<img>`, which
  is cheaper than pushing megapixel arrays to the browser.
- Visual direction: dark "analysis console" theme, monospace for hashes and
  offsets, a colour-coded verdict system with text labels (not colour alone),
  and dense but readable tables.

---

## 7. Technology justification (final stack)

| Layer | Choice | Why | Alternatives rejected |
|---|---|---|---|
| Language (engine/backend) | Python 3.12 (containers); engine kept 3.10-compatible for host dev | Scientific ecosystem; brief requirement | — |
| Web framework | Django 5.x + DRF | Mature auth, ORM, migrations, admin for ops | FastAPI: faster to start, but we would rebuild auth/admin/migrations |
| API docs | drf-spectacular (OpenAPI 3.1) | Generates schema + Swagger/Redoc; feeds the TS client | drf-yasg (OpenAPI 2 only) |
| Tasks | Celery 5 + Redis | Brief requirement; mature; per-queue limits | RQ/Dramatiq: simpler but fewer controls |
| DB | PostgreSQL 16 | JSONB for metrics, row-level triggers for append-only audit | — |
| Image I/O | Pillow | Safe-ish decoders, `MAX_IMAGE_PIXELS` bomb guard | OpenCV for I/O (silent BGR/format quirks) |
| Numerics | NumPy, SciPy | Vectorised bit ops, `scipy.fft.dctn`, `scipy.stats.chi2` | — |
| Wavelets | PyWavelets | Standard DWT, lifting-friendly | Hand-rolled only for the integer 5/3 lifting |
| SSIM | scikit-image | Reference SSIM implementation | — |
| Audio | soundfile (libsndfile) | Exact PCM integer access | librosa (deferred), scipy.io.wavfile (weaker format support) |
| Video | FFmpeg CLI via subprocess | Exact control of codec/pix_fmt | OpenCV VideoCapture (format ambiguity) |
| Crypto | `cryptography` (AESGCM, HKDF), `argon2-cffi` (low-level `hash_secret_raw`) | Audited, maintained; no custom primitives | PyCryptodome (fine, but redundant) |
| ECC | `reedsolo` + own Hamming(7,4) | Pure-Python RS; Hamming is a teaching implementation | — |
| ML | scikit-learn; PyTorch (optional worker) | See C5 | — |
| Reports | WeasyPrint + Jinja2 templates + matplotlib | Same HTML for preview and PDF; deterministic | ReportLab (imperative layout code) |
| Frontend | Angular + TypeScript + SCSS + Chart.js | Brief requirement | — |
| Edge | Nginx | TLS, limits, static | — |
| Tooling | uv (Python deps/lock), ruff, mypy, pytest, hypothesis, pytest-django, Playwright | Fast, reproducible, strict | pip-tools/poetry (slower) |
| CI | GitHub Actions | Free for public repos; runs compose-based tests | — |

---

## 8. Repository structure

Monorepo with independent build units:

```
steganography/
├── README.md
├── docker-compose.yml            # dev stack
├── docker-compose.prod.yml       # overrides: no bind mounts, gunicorn, built SPA
├── .env.example
├── Makefile                      # make up / test / lint / migrate / demo-data
├── .github/workflows/ci.yml
├── docs/
│   ├── phase-0/                  # this blueprint
│   ├── algorithms/               # one doc per algorithm (template from NFR-MAINT-03)
│   ├── adr/                      # architecture decision records (C1–C13 become ADRs)
│   ├── api/                      # exported OpenAPI + usage examples
│   ├── phases/                   # end-of-phase reports
│   └── guides/                   # install, user, demo script
├── engine/                       # framework-free Python package `umbra`
│   ├── pyproject.toml
│   ├── src/umbra/...
│   └── tests/
│       ├── unit/ · property/ · golden/ · statistical/ · robustness/
│       └── fixtures/             # tiny generated images/audio (no large binaries)
├── backend/                      # Django project
│   ├── pyproject.toml            # depends on ../engine (path dependency)
│   ├── manage.py
│   ├── config/ (settings/{base,dev,prod,test}.py, urls.py, celery.py, asgi/wsgi)
│   ├── apps/ (accounts, media_store, operations, analysis, ml_registry, cases, reports, audit, dashboard, common)
│   └── tests/ (api/, security/, tasks/)
├── frontend/                     # Angular workspace
│   ├── package.json · angular.json
│   └── src/app/...
├── ml/                           # experiments, NOT runtime code
│   ├── configs/ · scripts/ (download_datasets.py, generate_stego_set.py)
│   ├── notebooks/ · results/ (metrics JSON, plots, model cards)
├── demo/                         # demo scenario scripts + small public-domain covers + known payloads
├── infra/
│   ├── docker/ (engine.Dockerfile, backend.Dockerfile, ml-worker.Dockerfile, frontend.Dockerfile)
│   └── nginx/ (nginx.conf, security-headers.conf)
└── scripts/                      # dev utilities
```

`datasets/`, `media/`, `.env` and model binaries are git-ignored.

---

## 9. Deployment topology (Docker Compose)

| Service | Image | Notes |
|---|---|---|
| `nginx` | nginx:alpine + built SPA | Only service with published ports |
| `api` | backend image | gunicorn; read-only root FS; tmpfs `/tmp` |
| `worker` | backend image | `celery -Q analysis,media`; `mem_limit`, `pids_limit` |
| `ml-worker` | ml-worker image (profile `ml`) | `celery -Q ml`; started only with `--profile ml` |
| `postgres` | postgres:16 | Named volume; not published |
| `redis` | redis:7 | `requirepass`, no persistence needed |
| `frontend-dev` | node LTS (profile `dev`) | `ng serve` with proxy; dev only (host has no Node) |

Networks: `edge` (nginx↔api) and `internal` (api, workers, db, redis). The
database and Redis are never on the edge network.

---

## 10. Architecture decision records to create

ADR-001 engine/framework separation · ADR-002 session auth over JWT (C2) ·
ADR-003 no secrets on broker (C1/C9) · ADR-004 container profiles (C8) ·
ADR-005 dependency minimisation (C3) · ADR-006 DCT strategy (C4) ·
ADR-007 ML worker isolation (C5) · ADR-008 vertical slice (C7) ·
ADR-009 content-addressed evidence store (C12) · ADR-010 report rendering (C11).
