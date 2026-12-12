# Umbra: Steganography, Steganalysis & Digital Media Forensics Platform

A platform for authorised users to hide encrypted data in digital media,
analyse suspicious media for hidden content, and manage the resulting forensic
evidence and reports.

## Status

| Phase | Scope | Status |
|---|---|---|
| 0 | Research, requirements, architecture, container spec, threat model | ✅ [report](docs/phase-0/00-phase-0-report.md) |
| 0.5 | Monorepo, Docker stack, settings, logging, CI | ✅ [report](docs/phases/phase-0.5.md) |
| 1 | Image LSB engine, container v1, capacity, quality metrics, CLI | ✅ [report](docs/phases/phase-1.md) |
| 2 | Argon2id + AES-256-GCM, stealth profile, compression | ✅ [report](docs/phases/phase-2.md) |
| 3 | File payloads, type detection, payload policy | ✅ [report](docs/phases/phase-3.md) |
| 3.5 | Vertical slice: auth, roles, audit chain, API, web UI, E2E | ✅ [report](docs/phases/phase-3.5.md) |
| 4 | Keyed/matching/k-bit/adaptive LSB, DCT & DWT QIM, comparison dashboard | ✅ [report](docs/phases/phase-4.md) |
| 5 | Audio (WAV) steganography, media-neutral pipeline | ✅ [report](docs/phases/phase-5.md) |
| 6 | Statistical steganalysis (chi-square, RS, SPA), async analysis jobs, detectability | ✅ [report](docs/phases/phase-6.md) |
| 7 | ML steganalysis: hash-pinned calibrated classifier, model card | ✅ [report](docs/phases/phase-7.md) |
| 8 | Reed–Solomon ECC, container v2, robust luma QIM, robustness matrix | ✅ [report](docs/phases/phase-8.md) |
| 9 | Video steganography: frame LSB with lossless FFV1 output, hardened ffmpeg handling | ✅ [report](docs/phases/phase-9.md) |
| 10 | Cases, evidence, append-only chain of custody, typed findings, PDF/JSON reports | ✅ [report](docs/phases/phase-10.md) |
| 11 | Analytics dashboard, user & role administration, effective-limits view | ✅ [report](docs/phases/phase-11.md) |
| 12 | Hardening: CSP, retention sweeper, least-privilege DB role, mypy, security probe, perf baseline | ✅ [report](docs/phases/phase-12.md) |
| F | Feature pack: forensic tools, text stego, batch analysis, 2FA, API tokens, exports, search, notifications, landing page | ✅ [report](docs/phases/features-pack.md) |
| F2 | Feature pack 2: file profile, JPEG analysis, spectrogram, hash sets, case tasks, discussion, timeline, export bundle, sign-in alerts, system health | ✅ [report](docs/phases/features-pack-2.md) |
| 13 | Deployment, backups, demo data, user guide | 🚧 Hosted deployment ready: [GitHub Pages + Render](docs/deployment.md); user guide planned |

Features that are not built yet appear in the UI with a **Planned** label and are never simulated.

## Quick start (development)
```bash
make env                 # generates .env with random secrets
make up                  # http://localhost:8080
docker compose exec -e UMBRA_DEMO_PASSWORD='choose-one' api python manage.py seed_users
```
Tests: `make test-engine`, `make test-backend`, `docker compose exec frontend npx ng test --watch=false`,
`docker compose --profile e2e run --rm e2e` (Phase 3.5 flow) and
`docker compose --profile e2e run --rm e2e python phase4_test.py` (and `phase5_test.py` … `phase11_test.py`, `security_probe.py`, `perf_smoke.py`).

The engine also works standalone: `pip install -e engine && umbra --help` (PNG/BMP and WAV covers)
(`algorithms`, `capacity`, `embed`, `extract`, `compare`).

## Deployment

The frontend deploys to GitHub Pages (`.github/workflows/deploy-frontend.yml`). The API and background jobs deploy to Render, PostgreSQL uses Neon, and Redis deploys to Render's Key Value service from the `render.yaml` Blueprint. See [Render + Neon deployment guide](docs/render-neon.md) or the [full deployment documentation](docs/deployment.md).

## Documentation

| Document | Purpose |
|---|---|
| [Requirements](docs/phase-0/02-requirements.md) | Functional / non-functional requirements |
| [Architecture](docs/phase-0/03-architecture.md) | System design, stack justification, repo layout |
| [Payload container spec](docs/phase-0/04-payload-container-spec.md) | Embedded binary format |
| [API design](docs/phase-0/06-api-design.md) | REST API |
| [Security & threat model](docs/phase-0/07-security-architecture-and-threat-model.md) | Threats, controls, crypto design |
| [Testing strategy](docs/phase-0/08-testing-strategy.md) | How correctness is established |
| [ADRs](docs/adr/README.md) | Architecture decisions |
| [Algorithms](docs/algorithms/) | One note per algorithm, with measured results |
| [Render + Neon deployment](docs/render-neon.md) | Deploy the API and Redis on Render with PostgreSQL on Neon |

## Stack
Python engine (NumPy, SciPy, Pillow, PyWavelets, cryptography, argon2-cffi) ·
Django + DRF · Celery + Redis · PostgreSQL · Angular · Nginx · Docker Compose.

## Responsible use
This platform is intended for education, research, authorised security testing
and digital forensics. All use requires an account, and operations are audited.
# steganography101
