import { TestBed } from '@angular/core/testing';
import { CapacityMeter } from './capacity-meter';
import { CapacityReport } from '../core/models';

const report = (over: Partial<CapacityReport> = {}): CapacityReport => ({
  algorithm: 'image.lsb.sequential.v1', width: 100, height: 100, channels_used: ['R', 'G', 'B'],
  bits_per_channel: 1, theoretical_bits: 30000, carrier_bytes: 3750,
  overhead_bytes: { container: 24, crypto: 50, inner: 55, ecc: 0 }, usable_bytes: 3621,
  payload_bytes: 1000, utilisation_pct: 27.6, embedding_rate_bpc: 0.3, fits: true, warnings: [], ...over,
});

describe('CapacityMeter', () => {
  it('renders fit state and segment widths from the report', () => {
    const f = TestBed.createComponent(CapacityMeter);
    f.componentRef.setInput('report', report());
    f.detectChanges();
    const el: HTMLElement = f.nativeElement;
    expect(el.textContent).toContain('Fits');
    const payload = el.querySelector('.seg.payload') as HTMLElement;
    expect(parseFloat(payload.style.width)).toBeCloseTo((100 * 1000) / 3750, 1);
  });

  it('flags payloads that exceed capacity and clamps the bar', () => {
    const f = TestBed.createComponent(CapacityMeter);
    f.componentRef.setInput('report', report({ payload_bytes: 10000, fits: false }));
    f.detectChanges();
    const el: HTMLElement = f.nativeElement;
    expect(el.textContent).toContain('Exceeds capacity');
    const o = parseFloat((el.querySelector('.seg.overhead') as HTMLElement).style.width);
    const p = parseFloat((el.querySelector('.seg.payload') as HTMLElement).style.width);
    expect(o + p).toBeLessThanOrEqual(100.0001);
  });
});
