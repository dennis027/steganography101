import { contributionBars } from './ml';

describe('contributionBars', () => {
  it('centres bars on an axis, sorted by magnitude', () => {
    const b = contributionBars({ a: 1, b: -2, c: 0.5 });
    expect(b.map((x) => x.name)).toEqual(['b', 'a', 'c']);
    expect(b[0]).toEqual({ name: 'b', value: -2, left: 0, width: 50 });
    expect(b[1]).toEqual({ name: 'a', value: 1, left: 50, width: 25 });
  });
  it('handles all-zero contributions', () => {
    expect(contributionBars({ a: 0 })[0].width).toBe(0);
  });
});
