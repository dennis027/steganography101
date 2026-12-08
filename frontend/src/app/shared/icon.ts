import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

/** Stroke icons drawn for Umbra (24×24 grid, currentColor). Decorative: always aria-hidden. */
const PATHS: Record<string, string> = {
  dashboard: 'M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z',
  image: 'M4 5h16v14H4zM4 16l5-5 4 4 2-2 5 5M15 9.5a1.5 1.5 0 1 0 0-.01',
  extract: 'M12 4v10M8 10l4 4 4-4M4 15v4h16v-4',
  compare: 'M4 5h7v14H4zM13 5h7v14h-7zM7.5 9v6M16.5 9v6',
  shield: 'M12 3l7 3v5c0 4.5-3 8-7 10-4-2-7-5.5-7-10V6zM9 12l2 2 4-4',
  audio: 'M3 12h2M7 8v8M11 5v14M15 9v6M19 11v2',
  'audio-extract': 'M3 12h2M7 9v6M11 6v8M14 16l3 3 3-3M17 9v10',
  video: 'M3 6h13v12H3zM16 10l5-3v10l-5-3',
  'video-extract': 'M3 6h11v12H3zM14 10l4-2.5M18 12v7M15.5 16.5L18 19l2.5-2.5',
  analysis: 'M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5L20 20M7.5 11h1.5l1-2 2 4 1-2h1',
  ml: 'M8 8h8v8H8zM10 4v4M14 4v4M10 16v4M14 16v4M4 10h4M4 14h4M16 10h4M16 14h4',
  cases: 'M3 7h7l2 2h9v10H3zM3 7V5h6l2 2',
  history: 'M4 12a8 8 0 1 0 2.4-5.7M4 4v4h4M12 8v4l3 2',
  audit: 'M6 3h9l4 4v14H6zM15 3v4h4M9 12l2 2 4-4M9 17h7',
  settings: 'M4 7h10M18 7h2M4 17h4M12 17h8M14 5v4M8 15v4M4 12h6M14 12h6M10 10v4',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l4 4',
  moon: 'M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z',
  sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
  collapse: 'M11 7l-5 5 5 5M18 7l-5 5 5 5',
  expand: 'M6 7l5 5-5 5M13 7l5 5-5 5',
  logout: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10',
  plus: 'M12 5v14M5 12h14',
  download: 'M12 4v11M8 11l4 4 4-4M5 19h14',
  activity: 'M3 12h4l3-7 4 14 3-7h4',
  alert: 'M12 4l9 16H3zM12 10v4M12 17v.01',
  folder: 'M3 7h7l2 2h9v10H3z',
  file: 'M7 3h7l4 4v14H7zM14 3v4h4',
  users: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 20c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5M16 4.5a3.3 3.3 0 0 1 0 6.3M18 14.8c1.8.7 3 2.5 3 5.2',
  lock: 'M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3',
  close: 'M6 6l12 12M18 6L6 18',
  info: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v6M12 7.5v.01',
  check: 'M5 12l5 5 9-10',
  menu: 'M4 7h16M4 12h16M4 17h16',
  arrow: 'M5 12h14M13 6l6 6-6 6',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20.5a2 2 0 0 0 4 0',
  key: 'M8 15a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM11.5 12.5L20 4M17 7l2 2M15 9l1.5 1.5',
  user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20c0-3.6 3.4-6 7.5-6s7.5 2.4 7.5 6',
  layers: 'M12 4l9 4.5-9 4.5-9-4.5zM3 12.5l9 4.5 9-4.5M3 16.5l9 4.5 9-4.5',
  type: 'M5 6V4h14v2M12 4v16M9 20h6',
  copy: 'M9 9h11v11H9zM5 15H4V4h11v1',
  hash: 'M9 4L7 20M17 4l-2 16M4 9h16M3 15h16',
  tasks: 'M4 6l1.5 1.5L8 5M4 12l1.5 1.5L8 11M4 18l1.5 1.5L8 17M11 6h9M11 12h9M11 18h9',
  chat: 'M4 5h16v11H9l-5 4zM8 9h8M8 12h5',
  pulse: 'M3 12h4l2-5 4 10 2-5h6',
  timeline: 'M6 4v16M6 7h.01M6 12h.01M6 17h.01M10 7h10M10 12h7M10 17h9',
  archive: 'M3 4h18v4H3zM5 8v12h14V8M10 12h4',
  refresh: 'M20 11a8 8 0 0 0-14.3-4.6M4 4v4h4M4 13a8 8 0 0 0 14.3 4.6M20 20v-4h-4',
};

@Component({
  selector: 'app-icon',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<svg [attr.width]="size()" [attr.height]="size()" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    [attr.stroke-width]="stroke()" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">
    <path [attr.d]="d()" /></svg>`,
  styles: `:host { display: inline-flex; line-height: 0; } svg { display: block; }`,
})
export class Icon {
  readonly name = input.required<string>();
  readonly size = input(18);
  readonly stroke = input(1.8);
  protected readonly d = computed(() => PATHS[this.name()] ?? PATHS['file']);
}

export const ICON_NAMES = Object.keys(PATHS);
