# 05 — Database Design (PostgreSQL 16)

Status: Phase 0 deliverable · Last updated: 2026-12-07

Conventions: UUIDv4 primary keys for externally visible entities (no
enumeration via sequential IDs); `timestamptz` everywhere (UTC); `JSONB` only
for genuinely variable data (metrics, parameters). Anything queried or
aggregated gets real columns.

Tables are introduced across phases. The *Phase* column says when each first
appears; earlier phases never create tables for later features.

---

## 1. Entity-relationship overview

```mermaid
erDiagram
  USER ||--o{ USER_ROLE : has
  USER ||--o{ OPERATION : performs
  STORED_FILE ||--o{ OPERATION_FILE : used_in
  OPERATION ||--o{ OPERATION_FILE : has
  OPERATION ||--o{ DETECTOR_RESULT : produces
  OPERATION ||--o| ASSESSMENT : concludes
  OPERATION }o--o| ML_MODEL : uses
  CASE ||--o{ EVIDENCE_ITEM : contains
  CASE ||--o{ CASE_MEMBER : assigns
  USER ||--o{ CASE_MEMBER : member
  EVIDENCE_ITEM }o--|| STORED_FILE : references
  EVIDENCE_ITEM ||--o{ CUSTODY_EVENT : logs
  EVIDENCE_ITEM ||--o{ OPERATION : analysed_by
  CASE ||--o{ FINDING : records
  FINDING }o--o| DETECTOR_RESULT : cites
  CASE ||--o{ REPORT : generates
  REPORT }o--|| STORED_FILE : rendered_as
  STORED_FILE ||--o{ STORED_FILE : derived_from
  AUDIT_LOG_ENTRY }o--o| USER : actor
```

---

## 2. Tables

### 2.1 Accounts (Phase 3.5)

**`accounts_user`** (custom Django user, created *before* the first migration;
it cannot be swapped later)

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| username | varchar(150) unique | |
| email | citext unique | |
| password | varchar | Django PBKDF2/Argon2 hasher (use `Argon2PasswordHasher`) |
| full_name | varchar(200) | Shown as "Analyst" in reports |
| is_active, is_staff | bool | `is_staff` only for Django admin |
| failed_login_count | int | Lockout support |
| locked_until | timestamptz null | |
| date_joined, last_login | timestamptz | |

**`accounts_user_role`**: (`user_id`, `role` enum: ADMIN, INVESTIGATOR,
OPERATOR, AUDITOR) with a unique pair. Kept separate from Django Groups for
explicitness, and mapped to DRF permission classes in code.

### 2.2 Media storage (Phase 3.5)

**`media_store_storedfile`**: one row per unique blob *per logical use*

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| sha256 | char(64) indexed | Content address; blob path `sha256/ab/cd/<hash>` |
| md5 | char(32) | Interoperability with other forensic tools only |
| size_bytes | bigint | |
| detected_mime | varchar(100) | From magic-byte sniffing, never from the client |
| client_filename | varchar(255) | Sanitised; display only |
| media_kind | enum | IMAGE, AUDIO, VIDEO, DOCUMENT, ARCHIVE, OTHER |
| media_props | jsonb | width/height/mode/bit_depth or sample_rate/channels/duration or fps/frames/codec |
| role | enum | ORIGINAL_UPLOAD, STEGO_OUTPUT, EXTRACTED_PAYLOAD, ANALYSIS_ARTEFACT (charts, LSB planes), REPORT |
| parent_id | uuid FK self null | Derivation lineage |
| created_by_id | uuid FK user | |
| created_at | timestamptz | |
| retention_until | timestamptz null | Non-evidence artefacts can expire; evidence cannot |

Blobs are immutable. Deduplication happens at the blob level (same hash → same
file on disk), while rows stay separate so each upload has its own provenance.

### 2.3 Operations (Phase 3.5; grows each phase)

**`operations_operation`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| kind | enum | CAPACITY, EMBED, EXTRACT, ANALYZE_IMAGE, ANALYZE_AUDIO, COMPARE, ML_CLASSIFY, ROBUSTNESS_TEST, VIDEO_EMBED, VIDEO_EXTRACT, REPORT_RENDER |
| algorithm_id | varchar(64) null | e.g. `image.lsb.sequential.v1` |
| params | jsonb | **Secret-free.** Validated by a schema; keys like `password` rejected at the serializer *and* model `clean()` |
| encrypted | bool | Whether a password was used (never the password) |
| status | enum | QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELLED |
| progress | smallint 0–100 | |
| error_code | varchar(64) null | Engine error code |
| result_summary | jsonb | Capacity report, metrics (PSNR/SSIM…), payload size |
| evidence_item_id | uuid FK null | When run in a case context |
| user_id | uuid FK | |
| celery_task_id | varchar(64) null | |
| created_at, started_at, finished_at | timestamptz | `duration_ms` derived |

Indexes: `(user_id, created_at desc)`, `(kind, created_at)`, `(status)`.

**`operations_operationfile`**: (`operation_id`, `stored_file_id`, `role` enum:
COVER, PAYLOAD_SOURCE, STEGO, SUSPECT, REFERENCE, EXTRACTED, ARTEFACT).

### 2.4 Analysis (Phase 6)

**`analysis_detectorresult`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| operation_id | uuid FK | |
| detector | varchar(64) | `chi_square.v1`, `rs.v1`, `spa.v1`, `lsb_stats.v1`, `structure.v1`… |
| channel | varchar(8) null | R/G/B/L/ALL |
| statistic | double null | |
| p_value | double null | |
| estimated_rate | double null | bpc, for RS/SPA |
| threshold | double null | |
| indicator | enum | NONE, WEAK, MODERATE, STRONG, NOT_APPLICABLE, ERROR |
| evidence | text | Generated plain-language explanation |
| limitations | text | |
| data | jsonb | Curves (chi-square prefix series), histograms, block heatmap refs |

**`analysis_assessment`** (1:1 with operation)

| Column | Type |
|---|---|
| operation_id | uuid PK/FK |
| verdict | enum NO_SIGNIFICANT_INDICATORS, SUSPICIOUS, STRONG_EVIDENCE, INCONCLUSIVE |
| pattern | varchar(64) null — e.g. `SEQUENTIAL_LSB_REPLACEMENT` |
| rule_set_version | varchar(16) |
| rationale | text |

### 2.5 ML registry (Phase 7)

**`ml_registry_mlmodel`**: id, name, version, algorithm (RF/SVM/LR/CNN),
feature_set, target_classes (jsonb), training_manifest_sha256, metrics (jsonb),
model_card (text, markdown), artefact_file_id (FK StoredFile), is_active,
created_at. Unique (name, version). The `ML_CLASSIFY` operation references the
model used, and its result_summary stores the probabilities.

### 2.6 Cases & evidence (Phase 10)

**`cases_case`**: id, case_number (unique, `CASE-2026-0001`, generated in a
transaction from a sequence), title, description, status (OPEN, ON_HOLD,
CLOSED), created_by, created_at, closed_at.

**`cases_casemember`**: case_id, user_id, role_in_case (LEAD, ANALYST, VIEWER).
Object-level authorisation: investigators see only cases they are members of.

**`cases_evidenceitem`**

| Column | Type | Notes |
|---|---|---|
| id | uuid PK | |
| evidence_number | varchar unique | `EV-2026-000042` |
| case_id | uuid FK | |
| stored_file_id | uuid FK | Must have role ORIGINAL_UPLOAD |
| registered_sha256 | char(64) | Copied at registration; the reference for all verifications |
| source_description | text | Where/how acquired |
| acquired_at | timestamptz null | Analyst-supplied |
| registered_by_id, registered_at | | |
| last_verified_at | timestamptz null | |
| integrity_status | enum | VERIFIED, MISMATCH, UNVERIFIED |

**`cases_custodyevent`**: id, evidence_item_id, action (REGISTERED, VIEWED,
DOWNLOADED, ANALYSED, VERIFIED, EXPORTED_IN_REPORT), actor_id, at, sha256_at_event,
operation_id null, notes. **Append-only** (trigger).

**`cases_finding`**: id, case_id, evidence_item_id null, kind
(OBSERVED_FACT, ANALYST_INTERPRETATION, AUTOMATED_RESULT), text,
detector_result_id null, operation_id null, author_id, created_at, superseded_by
null. Findings are never edited in place; corrections create a new row and
link it via `superseded_by`.

### 2.7 Reports (Phase 10)

**`reports_report`**: id, case_id, report_number, template_version, status,
pdf_file_id (FK StoredFile), json_file_id (FK StoredFile), sha256_pdf,
generated_by, generated_at, included_evidence (M2M via table), analyst_conclusion
(text, snapshot at generation time).

### 2.8 Audit log (basic in 3.5, chain hardening in 10)

**`audit_auditlogentry`**

| Column | Type | Notes |
|---|---|---|
| seq | bigint PK (identity) | Strictly increasing |
| at | timestamptz | `clock_timestamp()` default |
| actor_id | uuid null | Null for system |
| actor_ip | inet null | |
| user_agent | varchar(256) | Truncated |
| action | varchar(64) | `auth.login.success`, `stego.embed`, `evidence.register`… |
| object_type, object_id | varchar | |
| outcome | enum | SUCCESS, DENIED, FAILURE |
| details | jsonb | Secret-free (scrubbed by an allow-list serializer) |
| prev_hash | char(64) | `entry_hash` of seq−1 |
| entry_hash | char(64) | SHA-256 over canonical JSON of (seq, at, actor, action, object, outcome, details, prev_hash) |

Integrity controls:
1. **DB trigger** rejects `UPDATE`/`DELETE` on `audit_auditlogentry` and
   `cases_custodyevent` (raises an exception). The app's DB role additionally
   lacks those privileges; migrations run as a separate owner role.
2. Appends take `pg_advisory_xact_lock` so `prev_hash` is computed serially.
3. `GET /audit/verify` recomputes the chain. A nightly job (Phase 10) records
   the head hash.
4. Honest limitation: a DB superuser can rewrite the chain *consistently*. True
   tamper evidence needs the head hash anchored externally (e.g. printed in
   each report, or exported to WORM storage). Reports include the head hash at
   generation time.

### 2.9 Settings (Phase 11)

**`common_setting`**: key (PK), value (jsonb), updated_by, updated_at. Covers
upload limits (≤ the hard env caps), default Argon2 parameters (≥ floor), and
retention for non-evidence artefacts.

---

## 3. Dashboard queries (Phase 11)

All dashboard figures are aggregates over `operations_operation`,
`analysis_assessment`, `cases_case` and `cases_evidenceitem`. There are no
separate counters to drift. Add materialised views only if profiling shows a
need.

---

## 4. Migration policy

- Every schema change is a Django migration, committed and reviewed.
- Triggers and DB roles are created in `RunSQL` migrations with reverse SQL.
- Enum values are stored as `varchar` with `CHECK` constraints (Django
  `TextChoices`). This is easier to evolve than PG enums.
