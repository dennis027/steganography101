// API contract types (see docs/phase-0/06-api-design.md).

export type Role = 'ADMIN' | 'INVESTIGATOR' | 'OPERATOR' | 'AUDITOR';

export interface User {
  id: string;
  username: string;
  full_name: string;
  email: string;
  roles: Role[];
  two_factor?: boolean;
}

export interface Problem {
  type: string;
  title: string;
  status: number;
  code: string;
  detail: string;
  request_id?: string;
  errors?: Record<string, unknown>;
}

export interface AlgorithmInfo {
  id: string;
  code: number;
  name: string;
  summary: string;
  domain: string;
  keyed: boolean;
  requires_password: boolean;
  status: 'available' | 'planned';
  media: string;
}

export interface CapacityReport {
  algorithm: string;
  width: number;
  height: number;
  channels_used: string[];
  bits_per_channel: number;
  theoretical_bits: number;
  carrier_bytes: number;
  overhead_bytes: Record<string, number>;
  usable_bytes: number;
  payload_bytes: number | null;
  utilisation_pct: number | null;
  embedding_rate_bpc: number | null;
  fits: boolean | null;
  warnings: string[];
  media?: 'image' | 'audio' | 'video';
  sample_rate?: number | null;
  duration_s?: number | null;
  frames?: number | null;
}

/** Image metrics; audio results carry snr_db instead of ssim/changed_pixels. */
export interface ImageQuality {
  mse: number;
  psnr_db: number | null;
  ssim?: number | null;
  snr_db?: number | null;
  changed_values: number;
  changed_pixels?: number;
  total_values: number;
  max_abs_change: number;
}

export interface FileRef {
  id: string;
  sha256: string;
  size_bytes?: number;
  filename?: string;
}

export interface EmbedResponse {
  ecc_nsym?: number;
  operation_id: string;
  algorithm: string;
  capacity: CapacityReport;
  quality: ImageQuality;
  frame_bytes: number;
  payload_bytes: number;
  payload_sha256: string;
  payload_type: string;
  compressed: boolean;
  encrypted: boolean;
  profile: 'marked' | 'stealth';
  warnings: string[];
  stego_file: FileRef;
  cover_file: FileRef;
}

export type RunStatus = 'ok' | 'does_not_fit' | 'requires_password' | 'failed';

export interface AlgorithmRun {
  algorithm: string;
  name: string;
  domain: string;
  keyed: boolean;
  status: RunStatus;
  capacity: CapacityReport;
  quality: ImageQuality | null;
  embed_ms: number | null;
  extract_ms: number | null;
  roundtrip_verified: boolean | null;
  error_code: string | null;
  detectability: { verdict: Verdict; statistical_verdict: Verdict; estimated_rate: number | null; rs_rate: number | null;
    spa_rate: number | null; chi_square_p: number | null; signature: boolean } | null;
}

export interface CompareResponse {
  operation_id: string;
  payload_bytes: number;
  image: { width: number; height: number; channels: string[] };
  runs: AlgorithmRun[];
  previews: Record<string, string>;
}

export interface ExtractResponse {
  container_version?: number;
  ecc_corrections?: number;
  operation_id: string;
  algorithm: string;
  profile: 'marked' | 'stealth';
  content_type: 'TEXT' | 'FILE';
  encrypted: boolean;
  compressed: boolean;
  size_bytes: number;
  sha256: string;
  integrity_verified: boolean;
  text?: string;
  file?: {
    id: string;
    filename: string;
    detected_type: string;
    detected_label: string;
    category: string;
    declared_mime: string | null;
    expires_at: string | null;
  };
}

export interface OperationFile {
  use: string;
  name: string;
  file_id: string;
  sha256: string;
  filename: string;
  size_bytes: number;
  detected_mime: string;
}

export interface Operation {
  id: string;
  kind: string;
  algorithm_id: string;
  params: Record<string, unknown>;
  encrypted: boolean;
  status: 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'CANCELLED';
  progress: number;
  error_code: string;
  error_message: string;
  result_summary: Record<string, any>;
  user: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  files: OperationFile[];
}

export interface Page<T> {
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface AuditEntry {
  seq: number;
  at: string;
  actor_label: string;
  actor_ip: string | null;
  action: string;
  object_type: string;
  object_id: string;
  outcome: 'SUCCESS' | 'DENIED' | 'FAILURE';
  details: Record<string, unknown>;
  request_id: string;
  prev_hash: string;
  entry_hash: string;
}

export interface ChainVerification {
  valid: boolean;
  entries_checked: number;
  head_hash: string;
  first_broken_seq: number | null;
  reason: string;
}

export type Verdict = 'NO_EVIDENCE' | 'WEAK' | 'MODERATE' | 'STRONG' | 'INCONCLUSIVE';

export interface ChannelAnalysis {
  channel: string;
  chi_square: { statistic: number; dof: number; p_value: number; curve: [number, number][];
    sequential_fraction: number; applicable: boolean };
  smooth_fraction: number;
  rates_applicable: boolean;
  rs: { rate: number | null; raw: number | null; rm: number; sm: number; r_neg_m: number; s_neg_m: number;
    groups: number; saturated: boolean };
  spa: { rate: number | null; raw: number | null; pairs: number };
  pair_imbalance: number;
  lsb_ones: number;
  histogram: number[];
  histogram_start: number;
}

export interface AnalysisReport {
  media: 'image' | 'audio';
  verdict: Verdict;
  estimated_rate: number | null;
  reasons: string[];
  signature: { algorithm: string; format: string; [k: string]: unknown } | null;
  overall: ChannelAnalysis;
  channels: ChannelAnalysis[];
  properties: Record<string, unknown>;
  limitations: string[];
  warnings: string[];
  file?: { id: string; sha256: string; filename: string };
  artefacts?: { lsb_plane?: string };
}

export interface ModelMetrics {
  held_out_samples: number; auc: number; accuracy: number; false_positive_rate: number;
  true_positive_rate: number; brier_score: number; threshold_selection: string;
  per_algorithm: Record<string, { n: number; detection_rate: number; mean_probability: number;
    by_rate: Record<string, { n: number; detection_rate: number }> }>;
  calibration: { bin: string; n: number; mean_predicted: number; observed_stego: number }[];
}

export interface ModelCard {
  model_id: string; sha256: string; threshold: number; n_features: number; n_trees: number;
  kind: string; feature_set: string; calibration: string; intended_use: string;
  limitations: string[]; metrics: ModelMetrics;
  training: { dataset: string; covers: number; samples: number; train_samples: number; split: string;
    rates: string; algorithms: string[]; min_side: number; max_side: number };
}

export interface Classification {
  model_id: string; model_sha256: string; probability: number; threshold: number;
  label: 'above threshold' | 'below threshold';
  contributions: Record<string, number>;
  top_features: { feature: string; contribution: number }[];
  warnings: string[]; limitations: string[];
  file?: { id: string; sha256: string; filename: string };
}

export interface RobustnessCell { attack: string; recovered: boolean; error_code: string | null; ber: number | null;
  ecc_corrections: number }
export interface RobustnessRow { algorithm: string; name: string; ecc: string;
  status: 'ok' | 'does_not_fit' | 'not_applicable' | 'failed'; frame_bytes: number | null; psnr_db: number | null;
  cells: RobustnessCell[]; error_code: string | null }
export interface RobustnessReport { payload_bytes: number; attacks: Record<string, string>; rows: RobustnessRow[];
  warnings: string[]; image: { width: number; height: number; channels: string[] } }

// ---- Phase 10: cases, evidence, custody, findings, reports ----
export type CaseStatus = 'OPEN' | 'ON_HOLD' | 'CLOSED';
export type CaseRole = 'LEAD' | 'ANALYST' | 'VIEWER';
export type FindingKind = 'OBSERVED_FACT' | 'ANALYST_INTERPRETATION' | 'AUTOMATED_RESULT';
export interface UserRef { id: string; username: string; display_name: string }
export interface CaseSummary {
  id: string; case_number: string; title: string; description: string; status: CaseStatus;
  created_by: UserRef; created_at: string; closed_at: string | null; evidence_count: number; my_role: CaseRole | null;
}
export interface CaseMember { user: UserRef; role_in_case: CaseRole; added_by: UserRef; added_at: string }
export interface CaseDetail extends CaseSummary { members: CaseMember[] }
export interface EvidenceItem {
  id: string; evidence_number: string; case_id: string; case_number: string; registered_sha256: string;
  source_description: string; acquired_at: string | null; registered_by: UserRef; registered_at: string;
  last_verified_at: string | null; integrity_status: 'VERIFIED' | 'MISMATCH' | 'UNVERIFIED';
  file: { filename: string; size_bytes: number; md5: string; detected_mime: string; media_kind: string };
  hashset_matches?: (HashMatch & { matched_at: string })[];
}
export interface EvidenceOperation {
  id: string; kind: string; status: string; created_at: string; user: string; error_code: string;
  verdict?: Verdict; probability?: number; label?: string; evidence_id?: string; evidence_number?: string;
}
export interface EvidenceDetail extends EvidenceItem {
  operations: EvidenceOperation[]; my_role: CaseRole | null; case_status: CaseStatus;
}
export interface CustodyEvent {
  id: number; action: string; actor: UserRef; at: string; sha256_at_event: string;
  operation_id: string | null; report_id: string | null; notes: string;
}
export interface Finding {
  id: string; kind: FindingKind; text: string; evidence_item_id: string | null; evidence_number: string | null;
  operation_id: string | null; author: UserRef; created_at: string; superseded_by_id: string | null; supersedes_id: string | null;
}
export interface CaseReport {
  id: string; report_number: string; case_id: string; case_number: string; template_version: string;
  status: 'QUEUED' | 'READY' | 'FAILED'; operation_id: string; analyst_conclusion: string; sha256_pdf: string;
  sha256_json: string; audit_head_hash: string; generated_by: string; generated_at: string; evidence_numbers: string[];
}

// ---- Phase 11: dashboard & administration ----
export interface KeyCount { key: string; count: number; failed?: number }
export interface DailyCount { date: string; count: number; failed: number }
export interface DashboardData {
  scope: 'own' | 'platform';
  window_days: number;
  generated_at: string;
  operations: { total: number; window: number; failed_window: number; by_kind: KeyCount[]; daily: DailyCount[];
    errors: KeyCount[]; algorithms: KeyCount[] };
  analysis: { verdicts: KeyCount[]; ml_labels: KeyCount[] };
  cases: { open: number; on_hold: number; closed: number; evidence: number; integrity_mismatches: number;
    current_findings: number; reports: number } | null;
}
export interface AdminUser {
  id: string; username: string; full_name: string; email: string; roles: Role[]; is_active: boolean;
  last_login: string | null; date_joined: string; locked: boolean; two_factor?: boolean;
}
export interface SystemInfo {
  engine_version: string; algorithms: number; ffmpeg: boolean;
  models: { model_id: string; sha256: string }[];
  limits: { name: string; value: number; unit: string }[];
  security: { login_max_failures: number; login_lockout_seconds: number; extracted_retention_hours: number;
    throttles: Record<string, string>; session_cookie_secure: boolean; debug: boolean };
}

// ---- Forensic toolkit & text steganography ----
export interface ToolFinding { level: 'ok' | 'info' | 'medium' | 'high'; text: string }
export interface MetadataResult {
  format: string; width: number; height: number; mode: string;
  exif: Record<string, unknown>; gps: Record<string, unknown>;
  location: { latitude: number; longitude: number } | null; text: Record<string, unknown>;
  icc_profile: boolean; xmp: boolean; findings: ToolFinding[];
}
export interface ElaResult { image: string; max_error: number; mean_error: number; scale: number; quality: number;
  format: string; notes: string[] }
export interface BitPlaneResult { image: string; channel: string; bit: number; ones_ratio: number; channels: string[];
  width: number; height: number }
export interface HiddenFinding { offset: number; length: number; kind: string; label: string;
  where: 'inside' | 'trailing'; note: string }
export interface HiddenResult { format: string; size: number; structural_end: number | null; verdict: string;
  findings: HiddenFinding[] }
export interface DiffResult { image: string; mask: string; changed_pixels: number; total_pixels: number;
  changed_ratio: number; max_diff: number; psnr_db: number | null; gain: number; identical: boolean;
  width: number; height: number }
export interface ProfileString { offset: number; encoding: 'ascii' | 'utf-16le'; length: number; text: string;
  tag: string | null }
export interface Region { offset: number; length: number }
export interface ProfileResult {
  size: number; filename: string; extension: string; sha256: string;
  type: { mime: string; label: string; category: string };
  extension_mismatch: boolean; expected_for_extension: string[];
  entropy: number; entropy_reading: string; block_size: number; block_entropy: number[];
  high_entropy_regions: Region[]; low_entropy_regions: Region[]; byte_histogram: number[];
  printable_ratio: number; null_ratio: number; notes: string[];
  strings: { total: number; truncated: boolean; strings: ProfileString[]; interesting: ProfileString[] };
  hashset_matches?: HashMatch[];
}
export interface JpegTable { id: number; precision_bits: number; values: number[]; quality: number; standard: boolean;
  mean_abs_diff: number; kind: 'luminance' | 'chrominance' }
export interface JpegResult {
  frame: { process: string; precision_bits: number; width: number; height: number;
    components: { id: number; h: number; v: number; table: number }[] };
  subsampling: string; progressive: boolean; restart_interval: number; estimated_quality: number | null;
  quality_exact: boolean; tables: JpegTable[]; segments: { marker: string; label: string; offset: number; length: number }[];
  comments: string[]; trailing_bytes: number; notes: string[];
}
export interface SpectrumResult {
  image: string; width: number; height: number; fft_size: number; sample_rate: number; channels: number;
  bits_per_sample: number; duration_s: number; frames: number; max_frequency_hz: number; coverage: number;
  peak_dbfs: number | null; rms_dbfs: number | null; dc_offset: number;
  bands: { label: string; from_hz: number; to_hz: number; share: number }[]; warnings: string[]; notes: string[];
}
export interface SignInRecord { at: string; outcome: 'SUCCESS' | 'FAILURE' | 'DENIED'; ip: string | null; device: string;
  method: string | null; step: string | null; reason: string | null }
export interface LoginDeviceInfo { id: number; label: string; network: string; last_ip: string | null; first_seen_at: string;
  last_seen_at: string; sign_ins: number }
export interface SignInActivity { history: SignInRecord[]; devices: LoginDeviceInfo[]; locked_until: string | null;
  failed_login_count: number }
export type HealthState = 'ok' | 'warn' | 'error';
export interface HealthCheck { name: string; label: string; status: HealthState; summary: string; latency_ms: number;
  details: Record<string, any> }
export interface HealthReport { status: HealthState; checked_at: string; checks: HealthCheck[];
  versions: { python: string; django: string; engine: string } }
export type TaskStatus = 'OPEN' | 'IN_PROGRESS' | 'DONE';
export type TaskPriority = 'LOW' | 'NORMAL' | 'HIGH';
export interface PersonRef { username: string; display_name: string }
export interface CaseTask {
  id: string; case_id: string; case_number: string; title: string; details: string; status: TaskStatus;
  priority: TaskPriority; assignee: PersonRef | null; evidence: { id: string; evidence_number: string } | null;
  due_date: string | null; created_by: PersonRef; created_at: string; updated_at: string; completed_at: string | null;
  completed_by: PersonRef | null;
}
export interface CaseComment { id: string; author: PersonRef; body: string; mentions: string[]; created_at: string }
export interface TimelineEvent { at: string; kind: string; title: string; actor: string | null; link: string; detail: string }
export type HashSetCategory = 'KNOWN_BAD' | 'KNOWN_GOOD' | 'WATCH';
export interface HashSet { id: string; name: string; description: string; category: HashSetCategory; active: boolean;
  entry_count: number; created_by: string; created_at: string; updated_at: string; can_edit: boolean }
export interface HashImportResult { lines: number; parsed: number; added: number; duplicates: number; invalid: number;
  other_algorithms: number; invalid_lines: number[]; entry_count: number }
export interface HashEntryRow { sha256: string; label: string; added_at: string }
export interface EvidenceHashMatch { hashset_id: string; hashset: string; category: HashSetCategory; label: string;
  sha256: string; matched_at: string; evidence_id: string; evidence_number: string; case_id: string; case_number: string }
export interface HashMatch { hashset_id: string; hashset: string; category: 'KNOWN_BAD' | 'KNOWN_GOOD' | 'WATCH';
  label: string }
export interface TextEmbedResult { operation_id: string; stego_text: string; hidden_chars: number; encrypted: boolean;
  payload_bytes: number; payload_sha256: string; visible_chars: number }
export interface TextExtractResult { operation_id: string; message: string | null; is_text: boolean; encrypted: boolean;
  integrity_verified: boolean; payload_sha256: string; payload_bytes: number }

export interface AppNotification {
  id: string; level: 'info' | 'success' | 'warning' | 'critical'; category: string; title: string; body: string;
  link: string; created_at: string; read_at: string | null;
}

export interface SearchHit { type: 'case' | 'evidence' | 'operation'; id: string; title: string; subtitle: string; link: string }

export interface UserSessionInfo { id: number; created_at: string; last_seen_at: string; ip: string | null;
  user_agent: string; current: boolean }
export interface TwoFactorStatus { enabled: boolean; confirmed_at: string | null; recovery_codes_left: number;
  recovery_codes?: string[] }
export interface TwoFactorSetup { secret: string; otpauth_uri: string; issuer: string; digits: number; period: number }
export interface ApiTokenInfo { id: string; name: string; prefix: string; created_at: string; expires_at: string;
  last_used_at: string | null; revoked_at: string | null; state: 'active' | 'expired' | 'revoked'; token?: string }

export interface BatchItem { id: string; status: string; media: 'image' | 'audio'; filename: string; sha256: string;
  verdict: Verdict | null; estimated_rate: number | null; error_code: string }
export interface BatchScan { id: string; name: string; status: string; sealed: boolean; progress: number; created_at: string;
  finished_at: string | null; max_files: number; items: BatchItem[];
  summary: { total: number; succeeded: number; failed: number; pending: number; flagged: number; verdicts: Record<string, number> } }

export interface EmbedPreset { id: string; name: string; media: 'image' | 'audio' | 'video'; algorithm_id: string;
  profile: 'marked' | 'stealth'; encrypt: boolean; compress: boolean; ecc: 'none' | 'low' | 'medium' | 'high'; created_at: string }
