import { groupAlgorithms } from './algorithm-groups';
import { AlgorithmInfo } from '../../core/models';

const a = (id: string, domain: string, status: 'available' | 'planned' = 'available'): AlgorithmInfo =>
  ({ id, code: 0, name: id, summary: '', domain, keyed: false, requires_password: false, status, media: 'image' });

describe('groupAlgorithms', () => {
  it('groups by domain, merges transform domains, and puts planned last', () => {
    const g = groupAlgorithms([a('ecc', 'any', 'planned'), a('dct', 'dct'), a('seq', 'spatial'), a('haar', 'dwt')]);
    expect(g.map((x) => x.label)).toEqual(['Spatial domain (LSB family)', 'Transform domain', 'Planned']);
    expect(g[1].items.map((x) => x.id)).toEqual(['dct', 'haar']);
  });
});
