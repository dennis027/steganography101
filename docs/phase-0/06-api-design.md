# 06 — REST API Design

Status: Phase 0 deliverable · Last updated: 2026-12-07

The authoritative contract will be the generated OpenAPI 3.1 schema
(drf-spectacular) at `/api/schema/`, for signed-in users only. (Phase 12 removed the hosted
Swagger UI: it loads scripts from a CDN, which the Content-Security-Policy forbids.) This document fixes the conventions and the
endpoint inventory.

---

## 1. Conventions

| Topic | Convention |
|---|---|
| Base path | `/api/v1/` |
| Auth | Session cookie + `X-CSRFToken` header on unsafe methods |
| Content types | `application/json`; uploads `multipart/form-data` |
| IDs | UUIDs in paths |
| Pagination | Cursor pagination (`?cursor=…&page_size=…`, max 100) for logs/lists; stable under inserts |
| Filtering | Explicit query params per endpoint (no generic filter passthrough) |
| Async | Long jobs return **202 Accepted** + `Location: /api/v1/operations/{id}`; the client polls |
| Errors | RFC 7807 `application/problem+json` (below) |
| Downloads | Always `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, auth-checked per request |
| Rate limits | DRF throttles: per-user on embed/extract (Argon2 cost), login per IP+username |
| Versioning | URL major version. Additive changes are non-breaking |

### 1.1 Error format
```json
{
  "type": "https://umbra.local/problems/capacity-exceeded",
  "title": "Payload exceeds cover capacity",
  "status": 422,
  "code": "CAPACITY_EXCEEDED",
  "detail": "Payload needs 18 432 bytes; cover provides 12 288 usable bytes.",
  "instance": "/api/v1/stego/image/embed",
  "request_id": "01JF…",
  "errors": { "payload": ["..."] }
}
```
Messages are templated from structured values. Raw exception text or user input
is never echoed into errors.

---

## 2. Endpoint inventory

Columns: **Phase** = first available. **Roles** use A=Admin, I=Investigator,
O=Operator, U=Auditor. **Mode** is S (sync) or A (async, 202).

### 2.1 Auth & users
| Method | Path | Purpose | Roles | Phase |
|---|---|---|---|---|
| GET | `/auth/csrf` | Set CSRF cookie | public | 3.5 |
| POST | `/auth/login` | Username + password → session | public (throttled) | 3.5 |
| POST | `/auth/logout` | End session | any | 3.5 |
| GET | `/auth/me` | Current user + roles + feature flags | any | 3.5 |
| POST | `/auth/password` | Change own password | any | 3.5 |
| GET/POST | `/users` | List / create users | A | 11 |
| PATCH | `/users/{id}` | Roles, activation, unlock | A | 11 |

### 2.2 Algorithms & capabilities
| Method | Path | Purpose | Roles | Phase |
|---|---|---|---|---|
| GET | `/algorithms` | Registered algorithms: id, media, params schema, status (`available`/`planned`) | any | 3.5 |

The UI builds forms and "Planned" badges from this endpoint, so features cannot
be faked on the front end.

### 2.3 Image steganography
| Method | Path | Body | Response | Mode | Roles | Phase |
|---|---|---|---|---|---|---|
| POST | `/stego/image/capacity` | cover file, algorithm, params, payload_size? encrypt? | CapacityReport | S | O,I | 3.5 |
| POST | `/stego/image/embed` | cover, algorithm, params, `text` **or** `payload_file`, `password?`, `profile` (marked/stealth), `compress` | operation + stego file id + metrics + capacity | S | O | 3.5 (text), 3 (file engine) |
| POST | `/stego/image/extract` | stego file, algorithm, params, `password?`, `profile` | `{content_type, text?}` or `{file_id, filename, size, sha256, integrity_verified}` | S | O,I | 3.5 |
| POST | `/stego/image/compare` | cover + stego | MSE/PSNR/SSIM + diff-map artefact id | A | O,I | 4 |
| POST | `/stego/benchmark` | cover set id/files, algorithms, payload grid | comparison table | A | O,I | 4 |
| POST | `/stego/robustness` | stego + transformations list | BER/recovery matrix | A | O,I | 8 |

### 2.4 Audio & video
| Method | Path | Mode | Phase |
|---|---|---|---|
| POST | `/stego/audio/capacity` · `/embed` · `/extract` | S | 5 |
| POST | `/stego/audio/compare` | A | 5 |
| POST | `/stego/video/probe` | S | 9 |
| POST | `/stego/video/embed` | A (encrypted container pre-sealed in API, see architecture C9) | 9 |
| POST | `/stego/video/extract` | A (returns ciphertext artefact) + POST `/stego/video/extract/{op}/open` S (decrypt with password) | 9 |

### 2.5 Analysis
| Method | Path | Purpose | Mode | Roles | Phase |
|---|---|---|---|---|---|
| POST | `/analysis/image` | Run detector suite on a file or evidence item (`detectors?`, `evidence_id?`) | A | I,O | 6 |
| POST | `/analysis/audio` | Audio detector suite | A | I | 6 |
| POST | `/analysis/compare` | Original vs suspect | A | I | 6 |
| GET | `/analysis/{operation_id}` | Detector results + assessment | S | owner, case members, U | 6 |
| GET | `/analysis/{operation_id}/artefacts/{name}` | LSB plane PNG, heatmap, chart PNG | S | same | 6 |
| POST | `/ml/classify` | Classify with active (or given) model | A | I | 7 |
| GET | `/ml/models` · `/ml/models/{id}` | Registry + model card + metrics | S | I,U,A | 7 |

### 2.6 Operations (generic job tracking)
| Method | Path | Purpose | Phase |
|---|---|---|---|
| GET | `/operations` | Own operations (all, for A/U), filters: kind, status, date | 3.5 |
| GET | `/operations/{id}` | Status, progress, result summary, error code | 3.5 |
| POST | `/operations/{id}/cancel` | Revoke queued/running job | 6 |

### 2.7 Files
| Method | Path | Purpose | Phase |
|---|---|---|---|
| GET | `/files/{id}` | Metadata (hash, size, type, lineage) | 3.5 |
| GET | `/files/{id}/download` | Attachment download. Extracted payloads are always `application/octet-stream` | 3.5 |
| GET | `/files/{id}/preview` | Server-generated thumbnail/preview, **images only**, re-encoded PNG | 3.5 |

### 2.8 Cases, evidence, findings, reports
| Method | Path | Purpose | Roles | Phase |
|---|---|---|---|---|
| GET/POST | `/cases` | List (membership-scoped) / create | I (A,U read) | 10 |
| GET/PATCH | `/cases/{id}` | Detail / status | members | 10 |
| POST/DELETE | `/cases/{id}/members` | Assign analysts | case lead, A | 10 |
| POST | `/cases/{id}/evidence` | Register evidence (multipart + source description) | members | 10 |
| GET | `/evidence/{id}` | Metadata + integrity status | members, U | 10 |
| POST | `/evidence/{id}/verify` | Recompute hash vs registered | members | 10 |
| GET | `/evidence/{id}/custody` | Chain-of-custody events | members, U | 10 |
| GET/POST | `/cases/{id}/findings` | Typed findings | members | 10 |
| POST | `/cases/{id}/reports` | Generate report (A) | members | 10 |
| GET | `/reports/{id}` · `/reports/{id}/download?format=pdf|json` | | members, U | 10 |

Evidence and findings are never deleted through the API. Cases can be closed,
not removed.

### 2.9 Audit, dashboard, settings
| Method | Path | Roles | Phase |
|---|---|---|---|
| GET | `/audit` (filters: actor, action, object, outcome, date range) | A, U | 3.5 (basic) / 10 |
| GET | `/audit/verify` (chain verification result + head hash) | A, U | 10 |
| GET | `/dashboard/summary` · `/dashboard/activity` | any (scoped to own data unless A/U) | 11 |
| GET/PATCH | `/settings` | A | 11 |

### 2.10 Ops
| GET | `/healthz` (liveness), `/readyz` (DB+Redis+storage) | internal network only via Nginx | 3.5 |

---

## 3. Key payload shapes

### CapacityReport
```json
{
  "algorithm": "image.lsb.sequential.v1",
  "width": 1920, "height": 1080, "channels_used": ["R","G","B"], "bits_per_channel": 1,
  "theoretical_bits": 6220800,
  "overhead_bytes": { "container": 24, "crypto": 50, "inner": 45, "ecc": 0 },
  "usable_bytes": 777481,
  "payload_bytes": 1024,
  "utilisation_pct": 0.13,
  "embedding_rate_bpc": 0.0013,
  "fits": true,
  "warnings": []
}
```

### Analysis result (abridged)
```json
{
  "operation_id": "…",
  "file": { "sha256": "…", "detected_mime": "image/png", "width": 512, "height": 512 },
  "integrity_verified": true,
  "detectors": [
    { "detector": "chi_square.v1", "channel": "ALL", "statistic": 231.4, "p_value": 0.998,
      "threshold": 0.95, "indicator": "STRONG",
      "evidence": "Pairs-of-values are equalised over the first 38% of pixels in raster order, then diverge.",
      "limitations": "Targets LSB replacement in sequential order; insensitive to LSB matching." }
  ],
  "assessment": { "verdict": "STRONG_EVIDENCE", "pattern": "SEQUENTIAL_LSB_REPLACEMENT",
                  "rule_set_version": "1.0", "rationale": "…" },
  "disclaimer": "Statistical indicators are not proof that hidden data is present."
}
```

---

## 4. Upload handling contract

1. Nginx `client_max_body_size` (per location) rejects oversized bodies early.
2. Django `FILE_UPLOAD_MAX_MEMORY_SIZE` is small, so uploads stream to a temp
   dir, with `DATA_UPLOAD_MAX_NUMBER_FIELDS` and `DATA_UPLOAD_MAX_NUMBER_FILES`
   set.
3. Magic-byte sniffing via an allow-list per endpoint. Extension and client MIME
   are ignored for decisions.
4. A full decode under limits (Pillow `MAX_IMAGE_PIXELS`, explicit frame/sample
   caps) verifies that the file is what it claims.
5. Hash while streaming, then move into the content-addressed store.
6. Payload files (Phase 3) are **not** decoded or parsed. They are treated as
   opaque bytes with a size cap and type allow-list (by magic) for policy only.
