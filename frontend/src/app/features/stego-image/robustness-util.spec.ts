import { RobustnessReport } from '../../core/models';
import { attackOrder, berText, cellText, summarise } from './robustness-util';

const cell = (attack: string, recovered: boolean, ber: number | null = 0, fixed = 0) =>
  ({ attack, recovered, error_code: recovered ? null : 'PAYLOAD_CORRUPT', ber, ecc_corrections: fixed });

describe('robustness utilities', () => {
  it('labels cells in text, not only colour', () => {
    expect(cellText(cell('a', true))).toBe('✓');
    expect(cellText(cell('a', true, 0.01, 7))).toBe('✓ 7 fixed');
    expect(cellText(cell('a', false))).toBe('✗');
    expect(berText(cell('a', false, null))).toBe('positions lost');
    expect(berText(cell('a', false, 0.0034))).toBe('BER 0.34 %');
    expect(berText(cell('a', false, 0.25))).toBe('BER 25.0 %');
  });

  it('summarises survival', () => {
    const rep = {
      payload_bytes: 32, attacks: { none: 'n', jpeg: 'j', crop: 'c' }, warnings: [],
      image: { width: 1, height: 1, channels: [] },
      rows: [
        { algorithm: 'a', name: 'A', ecc: 'none', status: 'ok', frame_bytes: 1, psnr_db: 1, error_code: null,
          cells: [cell('none', true), cell('jpeg', false), cell('crop', false, null)] },
        { algorithm: 'b', name: 'B', ecc: 'high', status: 'ok', frame_bytes: 1, psnr_db: 1, error_code: null,
          cells: [cell('none', true), cell('jpeg', true), cell('crop', false, null)] },
      ],
    } as RobustnessReport;
    const s = summarise(rep);
    expect([...s.perRow.values()]).toEqual([1, 2]);
    expect(s.unsurvived).toEqual(['crop']);
  });

  it('orders columns by the cells, not by the (JSONB-sorted) label map', () => {
    const rep = {
      payload_bytes: 32, attacks: { crop: 'c', jpeg: 'j', none: 'n' }, warnings: [],
      image: { width: 1, height: 1, channels: [] },
      rows: [
        { algorithm: 'k', name: 'K', ecc: 'high', status: 'ecc_unavailable', frame_bytes: 0, psnr_db: null,
          error_code: 'X', cells: [] },
        { algorithm: 'a', name: 'A', ecc: 'none', status: 'ok', frame_bytes: 1, psnr_db: 1, error_code: null,
          cells: [cell('none', true), cell('jpeg', false), cell('crop', false, null)] },
      ],
    } as unknown as RobustnessReport;
    expect(attackOrder(rep)).toEqual(['none', 'jpeg', 'crop']);
  });
});
