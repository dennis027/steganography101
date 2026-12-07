# Phase 10 Report: Cases, Evidence, Chain of Custody and Reports

**Status:** Complete · 2026-12-07

## Implemented
* **Cases** (`apps.cases`):
  * Gap-free yearly numbering: `CASE-2026-0001`, `EV-2026-000001`, `RPT-2026-0001`.
  * Status OPEN, ON_HOLD or CLOSED. A closed case is read-only until the lead reopens it.
  * Case roles LEAD, ANALYST and VIEWER.
    * Investigators see only the cases they belong to.
    * Auditors and admins see every case, read-only.
    * Only the lead or an admin manages members and status. A case always keeps at least one lead.
* **Evidence:**
  * The original file is stored unchanged as an immutable, content-addressed blob. Its SHA-256 (plus MD5 for
    legacy tools) is fixed at registration, together with a free-text source description and an optional
    acquisition time.
  * `POST /evidence/{id}/verify` recomputes the hash from storage.
  * Download and analysis re-check the hash first and refuse with `INTEGRITY_MISMATCH` (409) if it differs.
  * Auditors can verify evidence but cannot download it: oversight without taking copies.
* **Chain of custody:**
  * Events: REGISTERED, DOWNLOADED, ANALYSED, VERIFIED and EXPORTED_IN_REPORT. Each records the actor, the
    time, the SHA-256 at that moment, and a link to the operation or report.
  * **Append-only in the database:** a trigger rejects UPDATE, DELETE and TRUNCATE on `cases_custodyevent`.
    It reuses the audit log's `umbra_reject_mutation()`.
* **In-place analysis:**
  * `POST /evidence/{id}/analyze` with method `statistical` (Phase 6 detectors) or `ml` (Phase 7 model) runs
    on the registered original. No copy is made.
  * `Operation.evidence_item` links the result to the item.
* **Findings:**
  * Typed as OBSERVED_FACT, ANALYST_INTERPRETATION or AUTOMATED_RESULT.
  * An automated result must cite an analysis of evidence **in the same case**.
  * Findings are never edited in place. A correction is a new row, and the old row is linked through
    `superseded_by` and kept, so both the UI and the report show the history.
* **Reports** (`apps.reports`), generated as an asynchronous REPORT_RENDER job:
  * **JSON** (`umbra.case-report` v1) contains:
    * case, members and evidence, with the registered hash and the hash recomputed at report time
    * the full custody chain of each item
    * every analysis, with verdict, rates, model hash and probability
    * current and superseded findings
    * the analyst conclusion and standard interpretation limits
    * the audit-chain state (valid, entry count, head hash)
  * **PDF** rendered from the same snapshot with WeasyPrint:
    * a cover page with the integrity anchors
    * the SHA-256 of the JSON record in every page footer
    * evidence that fails its re-check is flagged in red
    * a "how to verify this report" section
  * Both files are stored immutably, their hashes are shown in the UI, and each included item gets an
    EXPORTED_IN_REPORT custody event.
* **Web:**
  * Cases list (filter by status) and create form.
  * Case page with tabs: Evidence, Findings (typed form; correction flow with history), Reports (choose
    evidence, conclusion, PDF/JSON download with hashes) and Members.
  * Evidence page: registration data, integrity badge, verify, download, analyses, and a custody timeline
    that marks any event whose hash differs from the registered one.

## Security defects found and fixed
1. **WeasyPrint turned off truncated-image rejection for the whole process.**
   * Importing WeasyPrint sets Pillow's global `ImageFile.LOAD_TRUNCATED_IMAGES = True`.
   * After the first report in a worker, truncated or corrupt uploads would have been padded and accepted.
   * The existing security test caught this when the suite ran in full.
   * Fixed in two places:
     * the engine's image loader forces strict mode before every decode, with a regression test that flips
       the flag;
     * the report renderer restores the flag after importing WeasyPrint.
2. **A corrupted blob was never repaired.**
   * The store is content-addressed and skipped writing when a path existed. A tampered or corrupted blob
     therefore stayed bad even when the authentic bytes were uploaded again, and new records would point at
     it.
   * `put_bytes` now checks an existing blob and replaces it if the hash does not match.
   * The earlier mismatch stays in custody and the audit log.
3. **`?format=pdf` returned 404.** DRF reserves `format` for renderer selection. The report download view
   forces negotiation, so the documented `?format=pdf|json` contract holds.

## Architecture changes
* New apps `cases` (Counter, Case, CaseMember, EvidenceItem, CustodyEvent, Finding) and `reports` (Report).
  Migrations are `cases 0001–0003` (0003 is the trigger) and `reports 0001`.
* `operations 0002` adds `Operation.evidence_item`.
* `analysis.services.submit` and `ml_registry.services.submit` accept an `evidence` item.
* WeasyPrint 70 was added. The backend image adds `libharfbuzz-subset0` for font subsetting.
* `UMBRA_MAX_EVIDENCE_BYTES` (default 200 MiB).
* The `fontTools` and `weasyprint` loggers are set to WARNING.

## API
| Method | Path | Who |
|---|---|---|
| GET / POST | `/cases` | read: investigators (own), auditors, admins · create: investigators |
| GET / PATCH | `/cases/{id}` | members, auditors, admins · status: lead or admin |
| GET / POST / DELETE | `/cases/{id}/members[/{username}]` | lead or admin manage |
| GET / POST | `/cases/{id}/evidence` | register: lead or analyst |
| GET | `/cases/{id}/operations` | analyses that findings can cite |
| GET / POST | `/cases/{id}/findings` | add: lead or analyst |
| GET / POST | `/cases/{id}/reports` | generate: lead or analyst (202) |
| GET | `/evidence/{id}`, `/evidence/{id}/custody` | members, auditors, admins |
| POST | `/evidence/{id}/verify` | members, auditors, admins |
| GET | `/evidence/{id}/download` | members only |
| POST | `/evidence/{id}/analyze` | lead or analyst (202) |
| GET | `/reports/{id}`, `/reports/{id}/download?format=pdf\|json` | members, auditors, admins |

## Commands
```
docker compose exec -T api sh -c "pytest -q -p no:cacheprovider tests/api/test_phase10.py"
docker compose --profile e2e run --rm e2e python phase10_test.py
```

## Tests & results
| Suite | Result |
|---|---|
| Backend `pytest` | 219 passed; ruff clean |
| Frontend `ng test` / `ng build` | 30 passed / clean |
| Engine | truncated-image regression test added; passing |
| E2E `phase10_test.py` | passed |

What the tests cover:
* **Backend (`test_phase10.py`):**
  * Case numbering and membership scoping, member roles and the last-lead rule.
  * Evidence registration, download and verify, and custody order.
  * A tampered blob is detected, never served or analysed, then repaired by re-registration.
  * Custody UPDATE and DELETE are rejected by the database.
  * In-place statistical and ML analysis.
  * Findings: citation rules, a cross-case citation is rejected, correction chains.
  * Closed cases.
  * The report: the JSON hash equals the stored hash, the PDF magic bytes, custody export, auditor access
    allowed and operator access denied.
  * A report on tampered evidence flags the mismatch.
  * The timestamp filter.
* **Authorisation matrix:** gains `/cases` rows.
* **E2E:**
  * An operator has no access to cases.
  * An investigator opens a case, registers an LSB-replaced image, runs statistical analysis (**Strong**) and
    verifies it.
  * The investigator records an automated finding that cites the analysis, records an interpretation and
    then corrects it (one earlier version is shown).
  * The investigator generates a report. The PDF and JSON are downloaded and their SHA-256 values match the
    UI. The JSON shows the registered hash equal to the hash at report time, one superseded finding and a
    valid audit chain.
  * An auditor sees the case read-only, can verify but not download, and sees "Included in report" in
    custody.

## Limitations
* **VIEWED is not recorded.** Opening metadata pages is not a custody event; only content access, analysis,
  verification and report inclusion are. The action exists in the schema for a future preview feature.
* **The append-only rule is a trigger.** A database owner can drop it. The production split between a
  migration-owner role and an application role without UPDATE/DELETE grants is scheduled for Phase 12.
* **No automatic external anchoring.** The audit head hash is anchored externally only through reports
  (printed on the PDF). A nightly anchoring job is not implemented.
* **Reports are not digitally signed.** Integrity rests on the published hashes.
* **Analysis on evidence is image or WAV statistical, and image-only ML.** Video arrives with Phase 9.
* **No notifications** to members.

## Recommended next phase
Phase 9 (video steganography with lossless FFV1). Its operations can then be registered and reported through
this case workflow. After that come Phases 11–13: dashboard aggregates over cases, settings,
hardening (including database roles) and deployment.
