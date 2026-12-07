import { RobustnessCell, RobustnessReport, RobustnessRow } from '../../core/models';

export const ECC_LABEL: Record<string, string> = { none: 'No ECC', low: 'RS low', medium: 'RS medium', high: 'RS high' };

export function cellText(c: RobustnessCell): string {
  if (c.recovered) return c.ecc_corrections ? `✓ ${c.ecc_corrections} fixed` : '✓';
  return '✗';
}

export function berText(c: RobustnessCell): string {
  return c.ber === null ? 'positions lost' : `BER ${(c.ber * 100).toFixed(c.ber < 0.01 ? 2 : 1)} %`;
}

/** How many attacks each row survived, and which attacks nothing survived. */
export function summarise(rep: RobustnessReport): { perRow: Map<RobustnessRow, number>; unsurvived: string[] } {
  const perRow = new Map<RobustnessRow, number>();
  const survivedBy = new Set<string>();
  for (const r of rep.rows) {
    perRow.set(r, r.cells.filter((c) => c.recovered).length);
    r.cells.filter((c) => c.recovered).forEach((c) => survivedBy.add(c.attack));
  }
  return { perRow, unsurvived: Object.keys(rep.attacks).filter((a) => !survivedBy.has(a)) };
}

/**
 * Column order: the order the attacks ran in, taken from the cells. The `attacks` label map
 * comes back from a JSONB column, which does not preserve key order.
 */
export function attackOrder(rep: RobustnessReport): string[] {
  const ran = rep.rows.find((r) => r.cells.length)?.cells.map((c) => c.attack) ?? [];
  return [...ran, ...Object.keys(rep.attacks).filter((a) => !ran.includes(a))];
}
