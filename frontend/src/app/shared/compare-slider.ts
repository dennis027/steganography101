import { Component, computed, input, signal } from '@angular/core';

/** Before/after comparison: the cover is clipped over the stego image at the slider position. */
@Component({
  selector: 'app-compare-slider',
  template: `
    <div class="wrap" [class.zoom]="zoom()">
      <div class="stage">
        <img [src]="after()" alt="Stego image" class="img" [class.pixelated]="zoom()" />
        <img [src]="before()" alt="Original cover" class="img overlay" [class.pixelated]="zoom()"
             [style.clip-path]="clip()" />
        <div class="divider" [style.left.%]="pos()" aria-hidden="true"></div>
      </div>
      <span class="tag l">{{ beforeLabel() }}</span><span class="tag r">{{ afterLabel() }}</span>
    </div>
    <div class="row small">
      <label class="grow">
        <span class="sr-only">Comparison position</span>
        <input type="range" min="0" max="100" [value]="pos()" (input)="pos.set(+$any($event.target).value)" />
      </label>
      <label class="check"><input type="checkbox" [checked]="zoom()" (change)="zoom.set(!zoom())" /> 4× zoom</label>
    </div>
  `,
  styles: `
    .wrap { position: relative; overflow: hidden; border: 1px solid var(--line); border-radius: var(--radius);
      background: repeating-conic-gradient(var(--bg-3) 0 25%, var(--bg-2) 0 50%) 0 0/16px 16px; }
    .wrap.zoom { overflow: auto; max-height: 440px; }
    .stage { position: relative; width: 100%; }
    .zoom .stage { width: 400%; }
    .img { display: block; width: 100%; height: auto; }
    .overlay { position: absolute; inset: 0; }
    .divider { position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px; background: var(--accent);
      pointer-events: none; }
    .tag { position: absolute; top: 8px; font-size: 11px; background: rgba(0,0,0,.65); color: #fff; padding: 2px 6px;
      border-radius: 4px; pointer-events: none; }
    .tag.l { left: 8px; } .tag.r { right: 8px; }
    .row { margin-top: 8px; } .grow { flex: 1; }
    input[type=range] { width: 100%; }
  `,
})
export class CompareSlider {
  readonly before = input.required<string>();
  readonly after = input.required<string>();
  readonly beforeLabel = input('Cover');
  readonly afterLabel = input('Stego');
  protected readonly pos = signal(50);
  protected readonly zoom = signal(false);
  protected readonly clip = computed(() => `inset(0 ${100 - this.pos()}% 0 0)`);
}
