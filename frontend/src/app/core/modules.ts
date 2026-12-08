import { Role } from './models';

/** Single source of truth for navigation and feature availability (FR-WEB-02).
 *  A module that is not implemented is marked 'planned' and its route shows an
 *  honest status page instead of a non-working UI. */
export interface ModuleDef {
  path: string;
  label: string;
  group: 'Overview' | 'Steganography' | 'Analysis' | 'Forensics' | 'Administration';
  status: 'available' | 'planned';
  phase: string;
  roles: Role[] | 'any';
  description: string;
  icon: string;
}

export const MODULES: ModuleDef[] = [
  { path: 'dashboard', label: 'Dashboard', group: 'Overview', status: 'available', phase: '3.5', roles: 'any',
    description: 'Activity, failures, analysis outcomes and case figures, computed from records.', icon: 'dashboard' },
  { path: 'account', label: 'My Account', group: 'Overview', status: 'available', phase: 'F', roles: 'any',
    description: 'Profile, password, two-factor sign-in, active sessions and personal API tokens.', icon: 'user' },
  { path: 'stego/embed', label: 'Image Steganography', group: 'Steganography', status: 'available', phase: '1–3',
    roles: ['OPERATOR'], description: 'Hide encrypted text or files in PNG/BMP images: LSB, keyed, adaptive, DCT and DWT methods.', icon: 'image' },
  { path: 'stego/extract', label: 'Image Extraction', group: 'Steganography', status: 'available', phase: '1–3',
    roles: ['OPERATOR', 'INVESTIGATOR'], description: 'Recover and verify hidden payloads.', icon: 'extract' },
  { path: 'stego/compare', label: 'Algorithm Comparison', group: 'Steganography', status: 'available', phase: '4',
    roles: ['OPERATOR'], description: 'Run one payload through every algorithm: verified capacity, PSNR/SSIM, timing and difference maps.', icon: 'compare' },
  { path: 'stego/robustness', label: 'Robustness Matrix', group: 'Steganography', status: 'available', phase: '8',
    roles: ['OPERATOR'], description: 'Measure which algorithms and error-correction levels survive JPEG, noise, scaling and cropping.', icon: 'shield' },
  { path: 'stego/audio', label: 'Audio Steganography', group: 'Steganography', status: 'available', phase: '5',
    roles: ['OPERATOR'], description: 'Hide encrypted text or files in the sample LSBs of PCM WAV audio.', icon: 'audio' },
  { path: 'stego/audio/extract', label: 'Audio Extraction', group: 'Steganography', status: 'available', phase: '5',
    roles: ['OPERATOR', 'INVESTIGATOR'], description: 'Recover and verify payloads hidden in WAV audio.', icon: 'audio-extract' },
  { path: 'stego/video', label: 'Video Steganography', group: 'Steganography', status: 'available', phase: '9',
    roles: ['OPERATOR'], description: 'Hide encrypted text or files in the RGB LSBs of video frames, written as lossless FFV1 (MKV).', icon: 'video' },
  { path: 'stego/video/extract', label: 'Video Extraction', group: 'Steganography', status: 'available', phase: '9',
    roles: ['OPERATOR', 'INVESTIGATOR'], description: 'Recover and verify payloads hidden in FFV1 video.', icon: 'video-extract' },
  { path: 'stego/text', label: 'Text Steganography', group: 'Steganography', status: 'available', phase: 'F',
    roles: ['OPERATOR', 'INVESTIGATOR'], description: 'Hide an encrypted message in ordinary text as invisible zero-width characters, or reveal one.', icon: 'type' },
  { path: 'tools', label: 'Forensic Tools', group: 'Analysis', status: 'available', phase: 'F',
    roles: ['OPERATOR', 'INVESTIGATOR'], description: 'Metadata inspector and scrubber, ELA, bit planes, hidden-data carving, image diff and hashes.', icon: 'search' },
  { path: 'analysis', label: 'Steganalysis', group: 'Analysis', status: 'available', phase: '6',
    roles: ['INVESTIGATOR', 'OPERATOR'], description: 'Chi-square, RS and SPA tests for LSB replacement, with graded verdicts and stated limits.', icon: 'analysis' },
  { path: 'analysis/batch', label: 'Batch Steganalysis', group: 'Analysis', status: 'available', phase: 'F',
    roles: ['INVESTIGATOR', 'OPERATOR'], description: 'Screen up to 50 images and WAV files in one run, ranked by verdict.', icon: 'layers' },
  { path: 'ml', label: 'ML Analysis', group: 'Analysis', status: 'available', phase: '7',
    roles: ['INVESTIGATOR'], description: 'Calibrated probability from a hash-pinned classifier, with its model card and measured error rates.', icon: 'ml' },
  { path: 'cases', label: 'Cases & Evidence', group: 'Forensics', status: 'available', phase: '10',
    roles: ['INVESTIGATOR', 'AUDITOR', 'ADMIN'],
    description: 'Evidence with fixed hashes and an append-only chain of custody, typed findings, and PDF/JSON reports.', icon: 'cases' },
  { path: 'hashsets', label: 'Hash Sets', group: 'Forensics', status: 'available', phase: 'F2',
    roles: ['INVESTIGATOR', 'AUDITOR', 'ADMIN'],
    description: 'Known-bad, known-good and watch-list SHA-256 sets; evidence is matched automatically on registration.', icon: 'hash' },
  { path: 'operations', label: 'Operations History', group: 'Forensics', status: 'available', phase: '3.5',
    roles: 'any', description: 'Every embed/extract operation with hashes and outcomes.', icon: 'history' },
  { path: 'audit', label: 'Audit Log', group: 'Administration', status: 'available', phase: '3.5',
    roles: ['AUDITOR', 'ADMIN'], description: 'Hash-chained, append-only activity log.', icon: 'audit' },
  { path: 'health', label: 'System Health', group: 'Administration', status: 'available', phase: 'F2',
    roles: ['ADMIN'], description: 'Live status of the database, queues, workers, scheduled jobs, storage and security posture.', icon: 'pulse' },
  { path: 'settings', label: 'System Settings', group: 'Administration', status: 'available', phase: '11',
    roles: ['ADMIN'], description: 'User accounts and roles, and the resource limits in force.', icon: 'settings' },
];

export function moduleFor(path: string): ModuleDef | undefined {
  return MODULES.find((m) => m.path === path);
}
