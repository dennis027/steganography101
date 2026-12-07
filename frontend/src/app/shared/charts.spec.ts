import { compact, niceTicks } from './charts';

describe('chart helpers', () => {
  it('ticks always cover the maximum so bars are never clipped', () => {
    for (const max of [1, 7, 3674, 3769, 120_000]) {
      const t = niceTicks(max);
      expect(t[0]).toBe(0);
      expect(t[t.length - 1]).toBeGreaterThanOrEqual(max);
    }
  });
  it('formats compact counts', () => {
    expect(compact(950)).toBe('950');
    expect(compact(3674)).toBe('3.7k');
    expect(compact(2_500_000)).toBe('2.5M');
  });
});
