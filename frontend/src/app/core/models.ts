// API contract types (see docs/phase-0/06-api-design.md).

export type Role = 'ADMIN' | 'INVESTIGATOR' | 'OPERATOR' | 'AUDITOR';

export interface User {
  id: string;
  username: string;
  full_name: string;
  email: string;
  roles: Role[];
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
  media?: 'image' | 'audio';
  sample_rate?: number | null;
  duration_s?: number | null;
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
