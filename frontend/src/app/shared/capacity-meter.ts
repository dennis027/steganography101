import { DecimalPipe } from '@angular/common';
import { Component, computed, input } from '@angular/core';
import { CapacityReport } from '../core/models';

/** Visual capacity meter: payload vs overhead vs free space, with exact numbers. */
@Component({
  selector: 'app-capacity-meter',
  imports: [DecimalPipe],
  template: `
    @if (report(); as r) {
      <div class="meter" role="img"
           [attr.aria-label]="'Capacity: ' + (payloadPct() | number:'1.0-2') + ' percent used by payload'">
        <div class="seg overhead" [style.width.%]="overheadPct()" title="Container and crypto overhead"></div>
        <div class="seg payload" [class.over]="r.fits === false" [style.width.%]="payloadPct()" title="Payload"></div>
      </div>
      <div class="legend small">
        <span><i class="sw overhead"></i>Overhead {{ overhead() | number }} B</span>
        <span><i class="sw payload" [class.over]="r.fits === false"></i>Payload {{ (r.payload_bytes ?? 0) | number }} B</span>
        <span><i class="sw free"></i>Carrier {{ r.carrier_bytes | number }} B</span>
        <span class="spacer"></span>
        @if (r.fits === true) { <span class="badge ok">Fits</span> }
        @if (r.fits === false) { <span class="badge danger">Exceeds capacity</span> }
      </div>
      <dl class="kv small">
        @if (r.media === 'audio') {
          <dt>Audio</dt><dd>{{ r.duration_s | number:'1.0-2' }} s · {{ r.sample_rate | number }} Hz · {{ r.width | number }} frames · {{ r.channels_used.join('/') }}</dd>
          <dt>Theoretical capacity</dt><dd>{{ r.theoretical_bits | number }} bits ({{ r.bits_per_channel }} bit/sample)</dd>
        } @else if (r.media === 'video') {
          <dt>Video</dt><dd>{{ r.frames | number }} frames × {{ r.width }} × {{ r.height }} · {{ r.channels_used.join('') }} · {{ r.duration_s | number:'1.0-2' }} s</dd>
          <dt>Theoretical capacity</dt><dd>{{ r.theoretical_bits | number }} bits ({{ r.bits_per_channel }} bit/channel)</dd>
        } @else {
          <dt>Dimensions</dt><dd>{{ r.width }} × {{ r.height }} · {{ r.channels_used.join('') }}</dd>
          <dt>Theoretical capacity</dt><dd>{{ r.theoretical_bits | number }} bits ({{ r.bits_per_channel }} bit/channel)</dd>
        }
        <dt>Usable payload</dt><dd>{{ r.usable_bytes | number }} bytes</dd>
        @if (r.utilisation_pct !== null) {
          <dt>Utilisation</dt><dd>{{ r.utilisation_pct | number:'1.0-2' }} %</dd>
          <dt>Embedding rate</dt><dd>{{ r.embedding_rate_bpc | number:'1.0-4' }} bpc</dd>
        }
      </dl>
      @for (w of r.warnings; track w) { <div class="alert warn small">{{ w }}</div> }
    } @else {
      <div class="muted small">Select a cover file to compute capacity.</div>
    }
  `,
  styles: `
    .meter { display: flex; height: 14px; background: var(--bg-0); border: 1px solid var(--line-strong);
      border-radius: 999px; overflow: hidden; margin: 6px 0 8px; }
    .seg { height: 100%; transition: width .25s; }
    .overhead, .sw.overhead { background: var(--info); }
    .payload, .sw.payload { background: var(--accent); }
    .payload.over, .sw.over { background: var(--danger); }
    .sw.free { background: var(--bg-0); border: 1px solid var(--line-strong); }
    .legend { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; color: var(--text-1); margin-bottom: 10px; }
    .sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; vertical-align: -1px; }
    .spacer { flex: 1; }
    .alert { margin-top: 8px; }
  `,
})
export class CapacityMeter {
  readonly report = input<CapacityReport | null>(null);

  protected readonly overhead = computed(() => {
    const r = this.report();
    return r ? Object.values(r.overhead_bytes).reduce((a, b) => a + b, 0) : 0;
  });
  protected readonly overheadPct = computed(() => {
    const r = this.report();
    return r && r.carrier_bytes ? Math.min(100, (100 * this.overhead()) / r.carrier_bytes) : 0;
  });
  protected readonly payloadPct = computed(() => {
    const r = this.report();
    if (!r || !r.carrier_bytes) return 0;
    return Math.min(100 - this.overheadPct(), (100 * (r.payload_bytes ?? 0)) / r.carrier_bytes);
  });
}
