import { Component, computed, input, output, signal } from '@angular/core';
import { estimateStrength, generatePassphrase } from './passphrase';

/** Strength meter plus a "generate passphrase" action for any password field. */
@Component({
  selector: 'app-password-tools',
  template: `
    <div class="pt">
      <div class="meter" role="meter" aria-label="Password strength" [attr.aria-valuenow]="s().score" aria-valuemin="0"
           aria-valuemax="4" [attr.aria-valuetext]="s().label">
        @for (i of [0,1,2,3]; track i) { <span [class.on]="value() && s().score > i" [class]="'lv' + s().score"></span> }
      </div>
      <div class="row small">
        <span class="muted" data-testid="strength">{{ value() ? s().label + ' · about ' + s().bits + ' bits' + (exact() ? ' (exact)' : ' (estimate)') : 'No password yet' }}</span>
        <span class="spacer"></span>
        <button type="button" class="link" (click)="generate()" data-testid="generate">Generate passphrase</button>
      </div>
      @if (value() && !exact() && s().hints.length) { <div class="muted small">{{ s().hints[0] }}</div> }
    </div>
  `,
  styles: `
    .pt { display: flex; flex-direction: column; gap: 6px; }
    .meter { display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px; }
    .meter span { height: 5px; border-radius: 3px; background: var(--bg-3); }
    .meter span.on.lv0, .meter span.on.lv1 { background: var(--danger); }
    .meter span.on.lv2 { background: var(--warn); }
    .meter span.on.lv3, .meter span.on.lv4 { background: var(--ok); }
    .link { background: none; border: 0; padding: 0; color: var(--accent-text); cursor: pointer; font: inherit; }
  `,
})
export class PasswordTools {
  readonly value = input('');
  readonly context = input<string[]>([]);
  readonly generated = output<string>();
  private readonly last = signal<{ value: string; bits: number } | null>(null);
  readonly exact = computed(() => this.last()?.value === this.value());
  readonly s = computed(() => {
    const est = estimateStrength(this.value(), this.context());
    const g = this.last();
    if (g && g.value === this.value()) {
      const bits = Math.round(g.bits);
      return { ...est, bits, score: (bits >= 80 ? 4 : 3) as 3 | 4, label: bits >= 80 ? 'Very strong' : 'Strong' };
    }
    return est;
  });

  generate(): void {
    const p = generatePassphrase(5);
    this.last.set(p);
    this.generated.emit(p.value);
  }
}
