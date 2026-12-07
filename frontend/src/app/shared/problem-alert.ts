import { Component, computed, input } from '@angular/core';
import { Problem } from '../core/models';
import { problemMessages } from '../core/problem';

@Component({
  selector: 'app-problem',
  template: `
    @if (problem(); as p) {
      <div class="alert danger" role="alert">
        <strong>{{ p.title }}</strong>
        @if (p.detail && p.detail !== p.title) { <div>{{ p.detail }}</div> }
        @for (m of messages(); track m) { <div class="small">{{ m }}</div> }
        <div class="code">{{ p.code }}@if (p.request_id) { · request {{ p.request_id }} }</div>
      </div>
    }
  `,
})
export class ProblemAlert {
  readonly problem = input<Problem | null>(null);
  protected readonly messages = computed(() => {
    const p = this.problem();
    return p ? problemMessages(p) : [];
  });
}
