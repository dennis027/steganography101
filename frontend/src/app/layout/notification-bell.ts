import { DatePipe } from '@angular/common';
import { Component, DestroyRef, ElementRef, HostListener, inject, signal } from '@angular/core';
import { Router } from '@angular/router';
import { ApiService } from '../core/api.service';
import { AppNotification } from '../core/models';
import { Icon } from '../shared/icon';

const POLL_MS = 30_000;
const LEVEL_ICON: Record<AppNotification['level'], string> = {
  info: 'info', success: 'check', warning: 'alert', critical: 'alert' };

/** Top-bar inbox: polls while the tab is visible, opens a list, marks read on click. */
@Component({
  selector: 'app-notification-bell',
  imports: [DatePipe, Icon],
  template: `
    <button class="btn icon bell" type="button" (click)="toggle()" [attr.aria-expanded]="open()"
            [attr.aria-label]="unread() ? 'Notifications, ' + unread() + ' unread' : 'Notifications'" title="Notifications">
      <app-icon name="bell" />
      @if (unread()) { <span class="dot" data-testid="unread-count">{{ unread() > 99 ? '99+' : unread() }}</span> }
    </button>
    @if (open()) {
      <div class="pop" role="dialog" aria-label="Notifications">
        <div class="head">
          <strong>Notifications</strong>
          @if (unread()) { <button class="link" type="button" (click)="readAll()">Mark all read</button> }
        </div>
        <ul>
          @for (n of items(); track n.id) {
            <li [class.unread]="!n.read_at" [class]="'lv-' + n.level">
              <button type="button" (click)="openItem(n)">
                <span class="ic"><app-icon [name]="levelIcon[n.level]" [size]="16" /></span>
                <span class="txt"><strong>{{ n.title }}</strong>
                  @if (n.body) { <span>{{ n.body }}</span> }
                  <time class="muted">{{ n.created_at | date:'d MMM, HH:mm' }}</time></span>
              </button>
            </li>
          } @empty { <li class="empty muted">You're all caught up.</li> }
        </ul>
      </div>
    }
  `,
  styles: `
    :host { position: relative; }
    .bell { position: relative; }
    .dot { position: absolute; top: -5px; right: -5px; min-width: 18px; height: 18px; padding: 0 5px; border-radius: 999px;
      background: var(--danger); color: #fff; font-size: 10.5px; font-weight: 700; display: grid; place-items: center;
      border: 2px solid var(--bg-1); }
    .pop { position: absolute; right: 0; top: calc(100% + 8px); width: min(380px, 92vw); z-index: 30; background: var(--bg-1);
      border: 1px solid var(--line-strong); border-radius: 12px; box-shadow: var(--shadow-pop); overflow: hidden; }
    .head { display: flex; justify-content: space-between; align-items: center; padding: 12px 14px; border-bottom: 1px solid var(--line); }
    .link { background: none; border: 0; color: var(--accent-text); cursor: pointer; font: inherit; font-size: 12.5px; padding: 0; }
    ul { list-style: none; margin: 0; padding: 6px; max-height: 60vh; overflow-y: auto; }
    li > button { display: flex; gap: 10px; width: 100%; text-align: left; background: none; border: 0; padding: 10px;
      border-radius: 8px; cursor: pointer; color: var(--text-1); font: inherit; }
    li > button:hover { background: var(--bg-2); }
    li.unread > button { color: var(--text-0); }
    li.unread strong::after { content: ''; display: inline-block; width: 7px; height: 7px; border-radius: 50%;
      background: var(--accent); margin-left: 6px; vertical-align: middle; }
    .ic { flex: none; display: grid; place-items: center; width: 28px; height: 28px; border-radius: 8px; background: var(--bg-3); color: var(--info); }
    .lv-success .ic { color: var(--ok); } .lv-warning .ic { color: var(--warn); }
    .lv-critical .ic { color: var(--danger); background: color-mix(in srgb, var(--danger) 13%, transparent); }
    .txt { display: flex; flex-direction: column; gap: 2px; min-width: 0; font-size: 13px; }
    .txt span { color: var(--text-1); }
    time { font-size: 11.5px; }
    .empty { padding: 22px; text-align: center; }
  `,
})
export class NotificationBell {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly host = inject(ElementRef<HTMLElement>);
  protected readonly levelIcon = LEVEL_ICON;
  readonly open = signal(false);
  readonly unread = signal(0);
  readonly items = signal<AppNotification[]>([]);

  constructor() {
    this.refresh();
    const timer = setInterval(() => { if (document.visibilityState === 'visible') this.refresh(); }, POLL_MS);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }

  refresh(): void {
    this.api.notifications().subscribe({
      next: (r) => { this.unread.set(r.unread); this.items.set(r.results); },
      error: () => { /* transient: try again on the next tick */ },
    });
  }

  toggle(): void {
    this.open.update((o) => !o);
    if (this.open()) this.refresh();
  }

  openItem(n: AppNotification): void {
    if (!n.read_at) {
      this.api.markNotificationRead(n.id).subscribe(() => this.refresh());
    }
    this.open.set(false);
    if (n.link.startsWith('/')) this.router.navigateByUrl(n.link);
  }

  readAll(): void {
    this.api.markAllNotificationsRead().subscribe(() => this.refresh());
  }

  @HostListener('document:click', ['$event'])
  protected outside(e: MouseEvent): void {
    if (this.open() && !this.host.nativeElement.contains(e.target as Node)) this.open.set(false);
  }

  @HostListener('document:keydown.escape')
  protected esc(): void { this.open.set(false); }
}
