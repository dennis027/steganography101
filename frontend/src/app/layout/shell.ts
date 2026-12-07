import { Component, computed, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { AuthService } from '../core/auth.service';
import { MODULES, ModuleDef } from '../core/modules';

@Component({
  selector: 'app-shell',
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  template: `
    <div class="shell">
      <aside class="side">
        <a routerLink="/dashboard" class="brand" aria-label="Umbra home">
          <span class="logo" aria-hidden="true">◐</span>
          <span><strong>UMBRA</strong><small>Stego · Steganalysis · Forensics</small></span>
        </a>
        <nav aria-label="Modules">
          @for (g of groups(); track g.name) {
            <div class="group">{{ g.name }}</div>
            @for (m of g.items; track m.path) {
              <a [routerLink]="'/' + m.path" routerLinkActive="active" [routerLinkActiveOptions]="{ exact: hasChildModule(m) }" class="item" [class.planned]="m.status === 'planned'">
                <span>{{ m.label }}</span>
                @if (m.status === 'planned') { <span class="badge planned" title="Planned for phase {{ m.phase }}">Planned</span> }
              </a>
            }
          }
        </nav>
      </aside>
      <div class="main">
        <header class="top">
          <span class="env badge accent">Authorised use only · all actions audited</span>
          <span class="spacer"></span>
          @if (auth.user(); as u) {
            <span class="who"><strong>{{ u.full_name || u.username }}</strong>
              <span class="muted small">{{ u.roles.join(' · ') }}</span></span>
            <button class="btn ghost" (click)="auth.logout()">Sign out</button>
          }
        </header>
        <main class="content"><router-outlet /></main>
      </div>
    </div>
  `,
  styles: `
    .shell { display: grid; grid-template-columns: 250px 1fr; min-height: 100vh; }
    .side { background: var(--bg-1); border-right: 1px solid var(--line); padding: 16px 12px; position: sticky; top: 0;
      height: 100vh; overflow-y: auto; }
    .brand { display: flex; gap: 10px; align-items: center; color: var(--text-0); padding: 4px 8px 16px;
      border-bottom: 1px solid var(--line); margin-bottom: 8px; text-decoration: none; }
    .brand small { display: block; color: var(--text-2); font-size: 11px; }
    .logo { font-size: 26px; color: var(--accent); }
    .group { color: var(--text-2); font-size: 11px; text-transform: uppercase; letter-spacing: .1em; margin: 14px 8px 6px; }
    .item { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 7px 10px;
      border-radius: var(--radius); color: var(--text-1); text-decoration: none; font-size: 13.5px; }
    .item:hover { background: var(--bg-2); color: var(--text-0); text-decoration: none; }
    .item.active { background: var(--accent-dim); color: var(--text-0); }
    .item.planned { color: var(--text-2); }
    .item .badge { font-size: 9px; padding: 1px 6px; }
    .main { display: flex; flex-direction: column; min-width: 0; }
    .top { display: flex; align-items: center; gap: 14px; padding: 10px 24px; border-bottom: 1px solid var(--line);
      background: var(--bg-1); position: sticky; top: 0; z-index: 5; }
    .who { display: flex; flex-direction: column; align-items: flex-end; line-height: 1.2; }
    .spacer { flex: 1; }
    .content { padding: 24px; max-width: 1400px; width: 100%; }
    @media (max-width: 900px) { .shell { grid-template-columns: 1fr; } .side { position: static; height: auto; } }
  `,
})
export class Shell {
  protected readonly auth = inject(AuthService);

  /** e.g. stego/audio must not stay active on stego/audio/extract; others still match their detail pages. */
  protected hasChildModule(m: ModuleDef): boolean {
    return MODULES.some((o) => o.path.startsWith(m.path + '/'));
  }

  protected readonly groups = computed(() => {
    this.auth.user();
    const visible = MODULES.filter((m) => m.roles === 'any' || this.auth.hasRole(...m.roles));
    const names: ModuleDef['group'][] = ['Overview', 'Steganography', 'Analysis', 'Forensics', 'Administration'];
    return names
      .map((name) => ({ name, items: visible.filter((m) => m.group === name) }))
      .filter((g) => g.items.length);
  });
}
