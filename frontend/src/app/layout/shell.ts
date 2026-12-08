import { Component, DestroyRef, ElementRef, HostListener, computed, inject, signal, viewChild } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter } from 'rxjs';
import { ApiService } from '../core/api.service';
import { AuthService } from '../core/auth.service';
import { SearchHit } from '../core/models';
import { MODULES, ModuleDef } from '../core/modules';
import { ThemeService } from '../core/theme.service';
import { Icon } from '../shared/icon';
import { NotificationBell } from './notification-bell';

const COLLAPSED_KEY = 'umbra.sidebar.collapsed';
const GROUPS: ModuleDef['group'][] = ['Overview', 'Steganography', 'Analysis', 'Forensics', 'Administration'];
/** Detail routes that belong to a module in the navigation. */
const PARENT: Record<string, string> = { evidence: 'cases' };

@Component({
  selector: 'app-shell',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, FormsModule, Icon, NotificationBell],
  template: `
    <div class="shell" [class.collapsed]="collapsed()">
      <aside class="side">
        <a routerLink="/dashboard" class="brand" aria-label="Umbra home">
          <span class="logo" aria-hidden="true">U</span>
          <span class="brand-text">Umbra</span>
        </a>
        <nav aria-label="Modules">
          @for (g of groups(); track g.name) {
            <div class="group">{{ g.name }}</div>
            @for (m of g.items; track m.path) {
              <a [routerLink]="'/' + m.path" routerLinkActive="active" [routerLinkActiveOptions]="{ exact: hasChildModule(m) }"
                 class="item" [class.planned]="m.status === 'planned'" [attr.title]="collapsed() ? m.label : null">
                <app-icon [name]="m.icon" [size]="19" />
                <span class="label">{{ m.label }}</span>
                @if (m.status === 'planned') { <span class="badge planned" title="Planned for phase {{ m.phase }}">Planned</span> }
              </a>
            }
          }
        </nav>
        <div class="notice" title="Authorised use only. All actions are audited.">
          <app-icon name="lock" [size]="15" />
          <span class="label">Authorised use only · all actions audited</span>
        </div>
      </aside>

      <div class="main">
        <header class="top">
          <button class="btn icon" type="button" (click)="toggleSidebar()"
                  [attr.aria-label]="collapsed() ? 'Expand sidebar' : 'Collapse sidebar'">
            <app-icon [name]="collapsed() ? 'expand' : 'collapse'" />
          </button>
          <div class="title" data-testid="page-title">{{ title() }}</div>
          <button class="search" type="button" (click)="openPalette()" aria-label="Search (Ctrl+K)">
            <app-icon name="search" [size]="17" />
            <span>Search modules and records…</span>
            <kbd>Ctrl K</kbd>
          </button>
          <span class="spacer"></span>
          <app-notification-bell />
          <button class="btn icon" type="button" (click)="theme.toggle()"
                  [attr.aria-label]="theme.theme() === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'"
                  [attr.title]="theme.theme() === 'dark' ? 'Light theme' : 'Dark theme'">
            <app-icon [name]="theme.theme() === 'dark' ? 'sun' : 'moon'" />
          </button>
          @if (auth.user(); as u) {
            <a class="user" routerLink="/account" title="My Account">
              <span class="avatar" aria-hidden="true">{{ initials() }}</span>
              <span class="who"><strong>{{ u.full_name || u.username }}</strong>
                <span>{{ roleText() }}</span></span>
            </a>
            <button class="btn icon" type="button" (click)="auth.logout()" aria-label="Sign out" title="Sign out">
              <app-icon name="logout" />
            </button>
          }
        </header>
        <main class="content"><router-outlet /></main>
      </div>
    </div>

    @if (paletteOpen()) {
      <div class="overlay" (click)="closePalette()"></div>
      <div class="palette" role="dialog" aria-modal="true" aria-label="Search">
        <div class="pal-input">
          <app-icon name="search" />
          <input #paletteInput type="search" [ngModel]="query()" (ngModelChange)="onQuery($event)"
                 (keydown)="paletteKey($event)" placeholder="Search modules and records…" aria-label="Search"
                 role="combobox" aria-controls="palette-list" [attr.aria-activedescendant]="'pal-' + cursor()" />
          <kbd>Esc</kbd>
        </div>
        <ul id="palette-list" role="listbox">
          @if (results().length) { <li class="sect" role="presentation">Modules</li> }
          @for (m of results(); track m.path; let i = $index) {
            <li [id]="'pal-' + i" role="option" [attr.aria-selected]="i === cursor()" [class.on]="i === cursor()"
                (mouseenter)="cursor.set(i)" (click)="go(m)">
              <span class="pal-icon"><app-icon [name]="m.icon" /></span>
              <span class="cell"><strong>{{ m.label }}</strong><span>{{ m.description }}</span></span>
              <span class="muted small">{{ m.group }}</span>
            </li>
          }
          @if (hits().length) { <li class="sect" role="presentation">Records</li> }
          @for (h of hits(); track h.type + h.id; let j = $index) {
            <li [id]="'pal-' + (results().length + j)" role="option" [attr.aria-selected]="results().length + j === cursor()"
                [class.on]="results().length + j === cursor()" (mouseenter)="cursor.set(results().length + j)"
                (click)="goHit(h)" [attr.data-testid]="'hit-' + h.type">
              <span class="pal-icon"><app-icon [name]="hitIcon[h.type]" /></span>
              <span class="cell"><strong>{{ h.title }}</strong><span>{{ h.subtitle }}</span></span>
              <span class="muted small">{{ hitLabel[h.type] }}</span>
            </li>
          }
          @if (!results().length && !hits().length) {
            <li class="none muted">{{ searching() ? 'Searching…' : 'Nothing matches “' + query() + '”.' }}</li>
          }
        </ul>
        <div class="pal-foot muted small">Search modules, case and evidence numbers, titles, filenames, operation ids and SHA-256 prefixes.</div>
      </div>
    }
  `,
  styles: `
    .shell { display: grid; grid-template-columns: 264px minmax(0, 1fr); min-height: 100vh; transition: grid-template-columns .2s; }
    .shell.collapsed { grid-template-columns: 76px minmax(0, 1fr); }
    .side { background: var(--bg-1); border-right: 1px solid var(--line); padding: 18px 14px; position: sticky; top: 0;
      height: 100vh; overflow-y: auto; display: flex; flex-direction: column; }
    .brand { display: flex; gap: 12px; align-items: center; color: var(--text-0); padding: 4px 8px 22px; text-decoration: none; }
    .logo { display: grid; place-items: center; width: 38px; height: 38px; border-radius: 10px; flex: none;
      background: linear-gradient(135deg, var(--accent), #6d5cf6); color: #fff; font-weight: 700; font-size: 19px; }
    .brand-text { font-size: 21px; font-weight: 600; letter-spacing: -0.01em; }
    .group { color: var(--text-2); font-size: 12px; text-transform: uppercase; letter-spacing: .08em; margin: 18px 12px 8px; }
    nav .group:first-child { margin-top: 4px; }
    .item { display: flex; align-items: center; gap: 12px; padding: 10px 12px; margin: 2px 0;
      border-radius: 9px; color: var(--text-1); text-decoration: none; font-size: 14px; font-weight: 500; }
    .item:hover { background: var(--bg-2); color: var(--text-0); text-decoration: none; }
    .item.active { background: var(--accent-dim); color: var(--accent-text); }
    .item.planned { color: var(--text-2); }
    .item .badge { font-size: 10px; padding: 1px 6px; margin-left: auto; }
    .notice { display: flex; gap: 10px; align-items: center; margin-top: auto; padding: 16px 12px 4px;
      color: var(--text-2); font-size: 12px; line-height: 1.3; }
    .collapsed .label, .collapsed .brand-text, .collapsed .group, .collapsed .item .badge { display: none; }
    .collapsed .item, .collapsed .notice { justify-content: center; padding-left: 0; padding-right: 0; }
    .collapsed .brand { justify-content: center; padding-left: 0; padding-right: 0; }
    .collapsed nav .group + .item { margin-top: 14px; }

    .main { display: flex; flex-direction: column; min-width: 0; }
    .top { display: flex; align-items: center; gap: 12px; padding: 12px 24px; border-bottom: 1px solid var(--line);
      background: var(--bg-1); position: sticky; top: 0; z-index: 5; min-height: 70px; }
    .title { font-size: 18px; font-weight: 600; white-space: nowrap; margin-right: 12px; }
    .search { display: flex; align-items: center; gap: 10px; flex: 0 1 420px; min-width: 0; height: 40px; padding: 0 10px 0 14px;
      background: var(--bg-2); border: 1px solid var(--line); border-radius: 9px; color: var(--text-2); font: inherit; cursor: text; }
    .search:hover { border-color: var(--line-strong); }
    .search span { flex: 1; text-align: left; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    kbd { font: 500 11px var(--font-ui); color: var(--text-2); border: 1px solid var(--line-strong); border-radius: 5px; padding: 2px 6px; }
    .user { display: flex; align-items: center; gap: 10px; padding: 4px 12px 4px 4px; border: 1px solid var(--line); border-radius: 999px;
      color: var(--text-0); text-decoration: none; }
    .user:hover { border-color: var(--line-strong); text-decoration: none; }
    .who { display: flex; flex-direction: column; line-height: 1.2; }
    .who strong { font-size: 13.5px; }
    .who span { font-size: 11.5px; color: var(--text-2); }
    .user .avatar { width: 34px; height: 34px; background: var(--accent); color: var(--on-accent); }
    .content { padding: 28px 32px 40px; max-width: 1480px; width: 100%; }

    .overlay { position: fixed; inset: 0; background: var(--overlay); z-index: 40; }
    .palette { position: fixed; z-index: 41; top: 12vh; left: 50%; transform: translateX(-50%); width: min(620px, 92vw);
      background: var(--bg-1); border: 1px solid var(--line-strong); border-radius: 14px; box-shadow: var(--shadow-pop); overflow: hidden; }
    .pal-input { display: flex; align-items: center; gap: 10px; padding: 12px 16px; border-bottom: 1px solid var(--line); color: var(--text-2); }
    .pal-input input { border: 0; box-shadow: none; padding: 6px 0; font-size: 15px; background: transparent; }
    .pal-input input:focus { box-shadow: none; }
    ul { list-style: none; margin: 0; padding: 8px; max-height: 56vh; overflow-y: auto; }
    li { display: flex; align-items: center; gap: 12px; padding: 10px 12px; border-radius: 9px; cursor: pointer; }
    li.on { background: var(--accent-dim); }
    li .cell { flex: 1; min-width: 0; }
    li .cell span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .pal-icon { display: grid; place-items: center; width: 34px; height: 34px; border-radius: 9px; background: var(--bg-3); color: var(--accent-text); flex: none; }
    li.none { cursor: default; padding: 16px; }
    li.sect { cursor: default; padding: 10px 12px 4px; font-size: 11.5px; text-transform: uppercase; letter-spacing: .07em; color: var(--text-2); }
    .pal-foot { padding: 8px 16px 10px; border-top: 1px solid var(--line); }

    @media (max-width: 1100px) { .who, .search span, .search kbd { display: none; } .search { flex: 0 0 40px; padding: 0; justify-content: center; } }
    @media (max-width: 900px) {
      .shell, .shell.collapsed { grid-template-columns: 1fr; }
      .side { position: static; height: auto; }
      .content { padding: 20px 16px; }
    }
  `,
})
export class Shell {
  protected readonly auth = inject(AuthService);
  protected readonly theme = inject(ThemeService);
  private readonly router = inject(Router);
  protected readonly collapsed = signal(this.readCollapsed());
  protected readonly paletteOpen = signal(false);
  protected readonly query = signal('');
  protected readonly cursor = signal(0);
  private readonly url = signal(this.router.url);
  private readonly paletteInput = viewChild<ElementRef<HTMLInputElement>>('paletteInput');
  private readonly api = inject(ApiService);
  protected readonly hits = signal<SearchHit[]>([]);
  protected readonly searching = signal(false);
  protected readonly hitIcon: Record<SearchHit['type'], string> = { case: 'cases', evidence: 'file', operation: 'history' };
  protected readonly hitLabel: Record<SearchHit['type'], string> = { case: 'Case', evidence: 'Evidence', operation: 'Operation' };
  private searchTimer: ReturnType<typeof setTimeout> | undefined;
  private searchSeq = 0;

  constructor() {
    this.router.events.pipe(filter((e) => e instanceof NavigationEnd), takeUntilDestroyed(inject(DestroyRef)))
      .subscribe((e) => this.url.set((e as NavigationEnd).urlAfterRedirects));
  }

  /** e.g. stego/audio must not stay active on stego/audio/extract; others still match their detail pages. */
  protected hasChildModule(m: ModuleDef): boolean {
    return MODULES.some((o) => o.path.startsWith(m.path + '/'));
  }

  protected readonly visible = computed(() => {
    this.auth.user();
    return MODULES.filter((m) => m.roles === 'any' || this.auth.hasRole(...m.roles));
  });

  protected readonly groups = computed(() =>
    GROUPS.map((name) => ({ name, items: this.visible().filter((m) => m.group === name) })).filter((g) => g.items.length));

  protected readonly title = computed(() => {
    const path = this.url().split(/[?#]/)[0].replace(/^\//, '');
    const first = path.split('/')[0];
    const mod = [...MODULES].sort((a, b) => b.path.length - a.path.length)
      .find((m) => path === m.path || path.startsWith(m.path + '/')) ?? MODULES.find((m) => m.path === PARENT[first]);
    return mod?.label ?? 'Umbra';
  });

  protected readonly initials = computed(() => {
    const u = this.auth.user();
    const name = (u?.full_name || u?.username || '?').trim();
    const parts = name.split(/\s+/);
    return (parts.length > 1 ? parts[0][0] + parts[parts.length - 1][0] : name.slice(0, 2)).toUpperCase();
  });

  protected readonly roleText = computed(() =>
    (this.auth.user()?.roles ?? []).map((r) => r[0] + r.slice(1).toLowerCase()).join(' · '));

  protected readonly results = computed(() => {
    const q = this.query().trim().toLowerCase();
    const all = this.visible().filter((m) => m.status === 'available');
    if (!q) return all;
    return all.filter((m) => `${m.label} ${m.description} ${m.group}`.toLowerCase().includes(q));
  });

  toggleSidebar(): void {
    this.collapsed.update((c) => !c);
    try { localStorage.setItem(COLLAPSED_KEY, this.collapsed() ? '1' : '0'); } catch { /* ignore */ }
  }

  @HostListener('document:keydown', ['$event'])
  protected onKey(e: KeyboardEvent): void {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      if (this.paletteOpen()) this.closePalette(); else this.openPalette();
    }
  }

  onQuery(q: string): void {
    this.query.set(q);
    this.cursor.set(0);
    clearTimeout(this.searchTimer);
    const term = q.trim();
    if (term.length < 2) { this.hits.set([]); this.searching.set(false); return; }
    this.searching.set(true);
    const seq = ++this.searchSeq;
    this.searchTimer = setTimeout(() => this.api.search(term).subscribe({
      next: (r) => { if (seq === this.searchSeq) { this.hits.set(r.results); this.searching.set(false); } },
      error: () => { if (seq === this.searchSeq) { this.hits.set([]); this.searching.set(false); } },
    }), 220);
  }

  openPalette(): void {
    this.hits.set([]);
    this.query.set('');
    this.cursor.set(0);
    this.paletteOpen.set(true);
    setTimeout(() => this.paletteInput()?.nativeElement.focus());
  }

  closePalette(): void {
    this.paletteOpen.set(false);
  }

  paletteKey(e: KeyboardEvent): void {
    const n = this.results().length + this.hits().length;
    if (e.key === 'Escape') { this.closePalette(); return; }
    if (e.key === 'ArrowDown') { e.preventDefault(); this.cursor.set(n ? (this.cursor() + 1) % n : 0); }
    if (e.key === 'ArrowUp') { e.preventDefault(); this.cursor.set(n ? (this.cursor() - 1 + n) % n : 0); }
    if (e.key === 'Enter') {
      const i = this.cursor(), mods = this.results();
      if (i < mods.length) this.go(mods[i]);
      else if (this.hits()[i - mods.length]) this.goHit(this.hits()[i - mods.length]);
    }
  }

  go(m: ModuleDef): void {
    this.closePalette();
    this.router.navigate(['/' + m.path]);
  }

  goHit(h: SearchHit): void {
    this.closePalette();
    this.router.navigateByUrl(h.link);
  }

  private readCollapsed(): boolean {
    try { return localStorage.getItem(COLLAPSED_KEY) === '1'; } catch { return false; }
  }
}
