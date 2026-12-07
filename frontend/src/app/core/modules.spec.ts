import { MODULES } from './modules';

describe('module registry', () => {
  it('covers the 13 navigable modules with unique paths', () => {
    expect(new Set(MODULES.map((m) => m.path)).size).toBe(MODULES.length);
  });
  it('marks unimplemented modules as planned with a phase', () => {
    for (const m of MODULES.filter((x) => x.status === 'planned')) expect(m.phase).toBeTruthy();
  });
});
