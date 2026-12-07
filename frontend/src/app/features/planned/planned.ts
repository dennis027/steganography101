import { Component, computed, input } from '@angular/core';
import { RouterLink } from '@angular/router';
import { moduleFor } from '../../core/modules';

/** Honest placeholder for modules that are not implemented yet (no fake functionality). */
@Component({
  selector: 'app-planned',
  imports: [RouterLink],
  template: `
    <div class="panel narrow">
      <span class="badge planned">Planned · Phase {{ mod()?.phase }}</span>
      <h1>{{ mod()?.label ?? 'Module' }}</h1>
      <p class="muted">{{ mod()?.description }}</p>
      <p>This module is not available yet. It is scheduled for phase {{ mod()?.phase }} of the roadmap.
        No controls are shown, because nothing here works yet.</p>
      <a routerLink="/dashboard" class="btn">Back to dashboard</a>
    </div>
  `,
  styles: `.narrow { max-width: 640px; } h1 { margin-top: 10px; }`,
})
export class Planned {
  readonly modulePath = input<string>('');
  protected readonly mod = computed(() => moduleFor(this.modulePath()));
}
