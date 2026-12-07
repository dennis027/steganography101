import { CaseRole, CaseStatus, CustodyEvent, Finding, FindingKind, Role } from '../../core/models';

export const STATUS_UI: Record<CaseStatus, { label: string; cls: string }> = {
  OPEN: { label: 'Open', cls: 'ok' },
  ON_HOLD: { label: 'On hold', cls: 'warn' },
  CLOSED: { label: 'Closed', cls: 'planned' },
};

export const KIND_UI: Record<FindingKind, { label: string; cls: string; hint: string }> = {
  OBSERVED_FACT: { label: 'Observed fact', cls: 'info', hint: 'Something directly observed and reproducible, without interpretation.' },
  ANALYST_INTERPRETATION: { label: 'Interpretation', cls: 'warn', hint: 'Your reading of the facts and results. State your confidence.' },
  AUTOMATED_RESULT: { label: 'Automated result', cls: 'accent', hint: 'A detector or model output. It must cite the analysis that produced it.' },
};

export const CUSTODY_UI: Record<string, string> = {
  REGISTERED: 'Registered', VIEWED: 'Viewed', DOWNLOADED: 'Original downloaded', ANALYSED: 'Analysed',
  VERIFIED: 'Integrity verified', EXPORTED_IN_REPORT: 'Included in report',
};

/** Lead and analysts add to an open (or on-hold) case; viewers and closed cases are read-only. */
export function canWrite(role: CaseRole | null, status: CaseStatus, userRoles: Role[]): boolean {
  return (role === 'LEAD' || role === 'ANALYST') && status !== 'CLOSED' && userRoles.includes('INVESTIGATOR');
}

export function canManage(role: CaseRole | null, userRoles: Role[]): boolean {
  return role === 'LEAD' || userRoles.includes('ADMIN');
}

export interface FindingThread { current: Finding; history: Finding[] }

/** Current findings, each with the chain of earlier versions it corrected (newest first). */
export function findingThreads(all: Finding[]): FindingThread[] {
  const byId = new Map(all.map((f) => [f.id, f]));
  return all
    .filter((f) => !f.superseded_by_id)
    .map((current) => {
      const history: Finding[] = [];
      let prev = current.supersedes_id ? byId.get(current.supersedes_id) : undefined;
      while (prev && history.length < 50) {
        history.push(prev);
        prev = prev.supersedes_id ? byId.get(prev.supersedes_id) : undefined;
      }
      return { current, history };
    });
}

/** Custody events whose recorded hash differs from the registered one (should be none). */
export function custodyBreaks(events: CustodyEvent[], registered: string): CustodyEvent[] {
  return events.filter((e) => e.sha256_at_event !== registered);
}
