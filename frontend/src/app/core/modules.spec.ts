import { MODULES } from './modules';

describe('module registry', () => {
  it('has unique module paths', () => {
    expect(new Set(MODULES.map((m) => m.path)).size).toBe(MODULES.length);
  });
  it('marks unimplemented modules as planned with a phase', () => {
    for (const m of MODULES.filter((x) => x.status === 'planned')) expect(m.phase).toBeTruthy();
  });
});
