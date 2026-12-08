import { STATE_UI, every } from './health';

describe('health page', () => {
  it('formats schedule intervals', () => {
    expect(every(86400)).toBe('1 d');
    expect(every(3600)).toBe('1 h');
    expect(every(900)).toBe('15 min');
    expect(every(45)).toBe('45 s');
  });
  it('has a label for every state', () => {
    expect(Object.keys(STATE_UI).sort()).toEqual(['error', 'ok', 'warn']);
  });
});
