import { mentionQuery, segments } from './case-discussion';
import { daysUntil, dueLabel } from './case-tasks';
import { KIND_META, byDay } from './case-timeline';

describe('case collaboration helpers', () => {
  it('renders only real mentions as mention segments', () => {
    const s = segments('hi @ana and @bob. mail x@ana.test', ['ana']);
    expect(s.filter((x) => x.mention).map((x) => x.text)).toEqual(['@ana']);
    expect(s.map((x) => x.text).join('')).toBe('hi @ana and @bob. mail x@ana.test');
    expect(segments('<b>x</b>', [])).toEqual([{ text: '<b>x</b>', mention: false }]);
  });
  it('detects a mention being typed', () => {
    expect(mentionQuery('ping @an')).toBe('an');
    expect(mentionQuery('@')).toBe('');
    expect(mentionQuery('mail a@b')).toBeNull();
    expect(mentionQuery('done')).toBeNull();
  });
  it('labels due dates', () => {
    const today = new Date(2026, 2, 10);
    expect(daysUntil('2026-03-12', today)).toBe(2);
    expect(dueLabel({ due_date: '2026-03-07', status: 'OPEN' }, today)).toEqual({ text: '3 d overdue', cls: 'danger' });
    expect(dueLabel({ due_date: '2026-03-10', status: 'OPEN' }, today)?.text).toBe('due today');
    expect(dueLabel({ due_date: '2026-03-11', status: 'OPEN' }, today)?.text).toBe('due tomorrow');
    expect(dueLabel({ due_date: '2026-03-07', status: 'DONE' }, today)?.cls).toBe('');
    expect(dueLabel({ due_date: null, status: 'OPEN' }, today)).toBeNull();
  });
  it('groups timeline events by day and knows every kind', () => {
    const ev = (at: string) => ({ at, kind: 'case', title: '', actor: null, link: '', detail: '' });
    const g = byDay([ev('2026-03-10T15:00:00'), ev('2026-03-10T09:00:00'), ev('2026-03-09T23:00:00')]);
    expect(g.map((x) => [x.day, x.events.length])).toEqual([['2026-03-10', 2], ['2026-03-09', 1]]);
    expect(Object.keys(KIND_META).length).toBe(10);
  });
});
