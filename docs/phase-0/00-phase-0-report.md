# Phase 0 Report: Research, Requirements & Technical Planning

Status: **Complete, pending your review of the open decisions below**
Date: 2026-12-07

## What was produced

| # | Document | Covers (brief §4 Phase 0) |
|---|---|---|
| 01 | [Research](01-research.md) | Research topics 1–10, references |
| 02 | [Requirements](02-requirements.md) | Functional & non-functional requirements (traceable IDs), scope |
| 03 | [Architecture](03-architecture.md) | System architecture, technology justification, architecture challenges, repository structure, deployment topology |
| 04 | [Payload container spec](04-payload-container-spec.md) | Binary format shared by Phases 1–3, 4 and 8 |
| 05 | [Database design](05-database-design.md) | Schema, audit chain, migrations |
| 06 | [API design](06-api-design.md) | REST conventions, endpoint inventory, error format, upload contract |
| 07 | [Security & threat model](07-security-architecture-and-threat-model.md) | Assets, adversaries, STRIDE table, authz matrix, crypto design + limitations |
| 08 | [Testing strategy](08-testing-strategy.md) | Test pyramid, statistical validation, traceability, phase exit checklist |
| 09 | [Roadmap](09-roadmap.md) | Phases with completion criteria |

## Key findings that changed the plan

1. **Passwords must not go through Celery/Redis.** Encrypted operations run
   synchronously, and async video uses a pre-sealed container (C1, C9).
2. **A plaintext format marker is a detection signature.** Two container
   profiles were added: `marked` and `stealth` (C8).
3. **Pillow/OpenCV cannot reach JPEG DCT coefficients.** The DCT work is
   DCT-QIM on lossless output with measured JPEG robustness, and JPEG-native
   embedding is a stretch goal (C4).
4. **PyWavelets was missing.** librosa, OpenCV and Celery Beat are deferred
   until needed (C3, C6).
5. **Session cookies instead of JWT** (C2).
6. **A vertical slice (Phase 3.5)** avoids big-bang integration in Phase 11 (C7).
7. **Host has no Node or FFmpeg, and Python is 3.10.** The toolchain is fully
   containerised, and the engine stays 3.10-compatible for host-side tests.

## Open decisions (need your input)

| # | Decision | Recommendation |
|---|---|---|
| D1 | Accept the Phase 3.5 vertical slice (C7)? | Yes |
| D2 | Phase order 9 ⇄ 10 (C13) | Forensics before Video |
| D3 | Project / package name | "Umbra" / `umbra` (placeholder; any name works) |
| D4 | Hosting for the repo + CI | GitHub (private until demo-ready) |

## Known limitations of this phase
- Research is literature-based. Detector accuracy numbers cited (e.g. RS false
  positives) will be re-measured on our own corpus in Phase 6 before any claim
  appears in the UI.
- The container spec is a draft until the end of Phase 2.
- The `jpeglib` and `reedsolo` package choices must be re-verified
  (maintenance, licence, wheel availability) when their phases start.

## Commands
None yet. No code is written in Phase 0.

## Recommended next phase
**Phase 0.5 Foundation**: repository skeleton, Docker Compose stack, Django and
Angular scaffolds, CI. Then **Phase 1**.
