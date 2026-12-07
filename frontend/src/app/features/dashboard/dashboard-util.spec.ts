import { dayBars, niceScale, share, topRounded } from './dashboard-util';

describe('dashboard-util', () => {
  it('niceScale picks 1-2-5 steps covering the value', () => {
    expect(niceScale(0)).toEqual({ max: 1, ticks: [0, 1] });
    expect(niceScale(3).max).toBe(3);
    expect(niceScale(7)).toEqual({ max: 8, ticks: [0, 2, 4, 6, 8] });
    expect(niceScale(37).max).toBe(40);
    expect(niceScale(37).ticks.at(-1)).toBe(40);
  });

  it('dayBars stacks failed above completed with a gap and keeps the baseline', () => {
    const [a, b, c] = dayBars([
      { date: '2026-12-01', count: 4, failed: 1 },
      { date: '2026-12-02', count: 0, failed: 0 },
      { date: '2026-12-03', count: 2, failed: 2 },
    ], 300, 100, 4);
    expect(a.yCompleted + a.hCompleted).toBe(100);
    expect(a.hCompleted).toBe(75);
    expect(a.yFailed + a.hFailed).toBe(a.yCompleted - 2);
    expect(b.hCompleted).toBe(0);
    expect(b.hFailed).toBe(0);
    expect(c.hCompleted).toBe(0);
    expect(c.yFailed + c.hFailed).toBe(100);
    expect(a.label).toBe('12-01');
  });

  it('topRounded draws nothing for empty bars', () => {
    expect(topRounded(0, 0, 10, 0)).toBe('');
    expect(topRounded(0, 0, 10, 20)).toContain('Q');
  });

  it('share guards division by zero', () => {
    expect(share(1, 0)).toBe(0);
    expect(share(1, 4)).toBe(0.25);
  });
});
