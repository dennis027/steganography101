import { Component, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { AuthService } from '../../core/auth.service';
import { Icon } from '../../shared/icon';
import { API } from '../../core/api-base';

export interface OnboardingStep { key: string; title: string; text: string; link: string; done: boolean }
const HIDE_KEY = 'umbra.onboarding.hidden.';

/** Role-specific checklist; each tick comes from the server's records, never from local state. */
@Component({
  selector: 'app-getting-started',
  imports: [RouterLink, Icon],
  template: `
    @if (visible()) {
      <section class="panel gs" data-testid="getting-started" aria-labelledby="gs-title">
        <div class="panel-header">
          <div><h3 id="gs-title">Getting started</h3>
            <div class="muted small">{{ done() }} of {{ steps().length }} done</div></div>
          <button class="btn ghost small" type="button" (click)="hide()">Hide</button>
        </div>
        <div class="bar" role="progressbar" [attr.aria-valuenow]="done()" aria-valuemin="0" [attr.aria-valuemax]="steps().length">
          <span [style.width.%]="100 * done() / steps().length"></span></div>
        <ol>
          @for (s of steps(); track s.key) {
            <li [class.done]="s.done" [attr.data-step]="s.key">
              <span class="tick" aria-hidden="true">@if (s.done) { <app-icon name="check" [size]="14" [stroke]="2.5" /> }</span>
              <span class="txt"><strong>{{ s.title }}</strong><span class="muted small">{{ s.text }}</span></span>
              @if (!s.done) { <a [routerLink]="s.link" class="btn outline small">Start</a> }
              @else { <span class="sr-only">done</span> }
            </li>
          }
        </ol>
      </section>
    }
  `,
  styles: `
    .gs { margin-bottom: var(--gap); }
    .bar { height: 6px; border-radius: 3px; background: var(--bg-3); overflow: hidden; margin: 4px 0 10px; }
    .bar span { display: block; height: 100%; background: var(--accent); transition: width .3s; }
    ol { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 6px 18px; }
    li { display: flex; align-items: center; gap: 12px; padding: 10px 4px; border-bottom: 1px solid var(--line); }
    .tick { flex: none; width: 22px; height: 22px; border-radius: 50%; border: 1.5px solid var(--line-strong);
      display: grid; place-items: center; color: var(--on-accent); }
    li.done .tick { background: var(--ok); border-color: var(--ok); }
    li.done strong { color: var(--text-2); text-decoration: line-through; }
    .txt { flex: 1; display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  `,
})
export class GettingStarted {
  private readonly http = inject(HttpClient);
  private readonly auth = inject(AuthService);
  readonly steps = signal<OnboardingStep[]>([]);
  readonly done = signal(0);
  readonly visible = signal(false);
  private readonly key = HIDE_KEY + (this.auth.user()?.id ?? '');

  constructor() {
    let hidden = false;
    try { hidden = localStorage.getItem(this.key) === '1'; } catch { /* ignore */ }
    if (hidden) return;
    this.http.get<{ steps: OnboardingStep[]; done: number; total: number }>(`${API}/auth/onboarding`).subscribe({
      next: (r) => {
        this.steps.set(r.steps);
        this.done.set(r.done);
        this.visible.set(r.total > 0 && r.done < r.total);
      },
      error: () => this.visible.set(false),
    });
  }

  hide(): void {
    this.visible.set(false);
    try { localStorage.setItem(this.key, '1'); } catch { /* ignore */ }
  }
}
