# Umbra: Steganography, Steganalysis & Digital Media Forensics Platform

A platform for authorised users to hide encrypted data in digital media,
analyse suspicious media for hidden content, and manage the resulting forensic
evidence and reports.

> **Status:** Phase 0 (research & technical blueprint) complete. No application
> code yet. See the [Phase 0 report](docs/phase-0/00-phase-0-report.md).

## Documentation

| Document | Purpose |
|---|---|
| [Phase 0 report](docs/phase-0/00-phase-0-report.md) | Summary, key decisions, open questions |
| [Research](docs/phase-0/01-research.md) | Steganography & steganalysis technical study |
| [Requirements](docs/phase-0/02-requirements.md) | Functional / non-functional requirements |
| [Architecture](docs/phase-0/03-architecture.md) | System design, stack justification, repo layout |
| [Payload container spec](docs/phase-0/04-payload-container-spec.md) | Embedded binary format |
| [Database design](docs/phase-0/05-database-design.md) | Schema |
| [API design](docs/phase-0/06-api-design.md) | REST API |
| [Security & threat model](docs/phase-0/07-security-architecture-and-threat-model.md) | Threats, controls, crypto design |
| [Testing strategy](docs/phase-0/08-testing-strategy.md) | How correctness is established |
| [Roadmap](docs/phase-0/09-roadmap.md) | Phases and completion criteria |

## Planned stack
Python engine (NumPy, SciPy, Pillow, PyWavelets, cryptography, argon2-cffi) ·
Django + DRF · Celery + Redis · PostgreSQL · Angular · Nginx · Docker Compose.

## Responsible use
This platform is intended for education, research, authorised security testing
and digital forensics. All use requires an account, and operations are audited.
