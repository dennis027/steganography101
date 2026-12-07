import { CustodyEvent, Finding } from '../../core/models';
import { canManage, canWrite, custodyBreaks, findingThreads } from './cases-util';

const f = (id: string, sup: string | null = null, by: string | null = null): Finding => ({
  id, kind: 'ANALYST_INTERPRETATION', text: id, evidence_item_id: null, evidence_number: null, operation_id: null,
  author: { id: 'u', username: 'u', display_name: 'U' }, created_at: '', superseded_by_id: by, supersedes_id: sup,
});

describe('case rules', () => {
  it('lets only lead/analyst investigators write to a non-closed case', () => {
    expect(canWrite('LEAD', 'OPEN', ['INVESTIGATOR'])).toBe(true);
    expect(canWrite('ANALYST', 'ON_HOLD', ['INVESTIGATOR'])).toBe(true);
    expect(canWrite('VIEWER', 'OPEN', ['INVESTIGATOR'])).toBe(false);
    expect(canWrite('LEAD', 'CLOSED', ['INVESTIGATOR'])).toBe(false);
    expect(canWrite(null, 'OPEN', ['ADMIN'])).toBe(false);
    expect(canManage(null, ['ADMIN'])).toBe(true);
    expect(canManage('ANALYST', ['INVESTIGATOR'])).toBe(false);
  });

  it('threads corrections behind the current finding', () => {
    const threads = findingThreads([f('a', null, 'b'), f('b', 'a', 'c'), f('c', 'b'), f('x')]);
    expect(threads.map((t) => t.current.id)).toEqual(['c', 'x']);
    expect(threads[0].history.map((h) => h.id)).toEqual(['b', 'a']);
  });

  it('flags custody events with a different hash', () => {
    const ev = (sha: string) => ({ sha256_at_event: sha } as CustodyEvent);
    expect(custodyBreaks([ev('h'), ev('h'), ev('x')], 'h').length).toBe(1);
  });
});
