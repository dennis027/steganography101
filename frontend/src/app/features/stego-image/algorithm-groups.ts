import { AlgorithmInfo } from '../../core/models';

const DOMAIN_LABELS: Record<string, string> = {
  spatial: 'Spatial domain (LSB family)',
  dct: 'Transform domain',
  dwt: 'Transform domain',
};

/** Group algorithms for a select: available first within each group, stable order otherwise. */
export function groupAlgorithms(algos: AlgorithmInfo[]): { label: string; items: AlgorithmInfo[] }[] {
  const groups = new Map<string, AlgorithmInfo[]>();
  for (const a of algos) {
    const label = a.status === 'available' ? (DOMAIN_LABELS[a.domain] ?? 'Other') : 'Planned';
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label)!.push(a);
  }
  const order = [...new Set(Object.values(DOMAIN_LABELS)), 'Other', 'Planned'];
  return order.filter((l) => groups.has(l)).map((label) => ({ label, items: groups.get(label)! }));
}
