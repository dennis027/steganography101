import { Injectable, signal } from '@angular/core';

export type Theme = 'light' | 'dark';
const KEY = 'umbra.theme';

/** Light/dark theme: a saved choice wins, otherwise the OS preference. Applied as <html data-theme>. */
@Injectable({ providedIn: 'root' })
export class ThemeService {
  readonly theme = signal<Theme>(this.initial());

  constructor() {
    this.apply(this.theme());
  }

  toggle(): void {
    this.set(this.theme() === 'dark' ? 'light' : 'dark');
  }

  set(t: Theme): void {
    this.theme.set(t);
    try { localStorage.setItem(KEY, t); } catch { /* storage unavailable: still applies for this session */ }
    this.apply(t);
  }

  private initial(): Theme {
    try {
      const saved = localStorage.getItem(KEY);
      if (saved === 'light' || saved === 'dark') return saved;
    } catch { /* ignore */ }
    return typeof matchMedia !== 'undefined' && matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
  }

  private apply(t: Theme): void {
    document.documentElement.dataset['theme'] = t;
  }
}
