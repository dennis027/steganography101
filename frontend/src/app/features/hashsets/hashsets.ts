import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, computed, effect, inject, input, signal } from '@angular/core';
import { Router, RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import {
  EvidenceHashMatch, HashEntryRow, HashImportResult, HashSet, HashSetCategory, Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { ExportButton } from '../../shared/export-button';
import { Icon } from '../../shared/icon';
import { ProblemAlert } from '../../shared/problem-alert';

export const CATEGORY_UI: Record<HashSetCategory, { label: string; cls: string; help: string }> = {
  KNOWN_BAD: { label: 'Known bad', cls: 'danger', help: 'Contraband, malware or tools: a match alerts the case team.' },
  WATCH: { label: 'Watch list', cls: 'warn', help: 'Files of interest to an investigation: a match alerts the case team.' },
  KNOWN_GOOD: { label: 'Known good', cls: 'ok', help: 'Operating-system and vendor files: matches are recorded silently so they can be ruled out.' },
};

/** Count the lines that look like SHA-256 values, to preview an import before sending it. */
export function countSha256(text: string): number {
  return text.split(/\r?\n/).filter((l) => /^\s*"?[0-9a-fA-F]{64}"?(\s|,|;|\*|\||$)/.test(l)).length;
}

const PAGE = 200;

@Component({
  selector: 'app-hashsets',
  imports: [DatePipe, DecimalPipe, RouterLink, ExportButton, Icon, ProblemAlert],
  template: `
    @if (!id()) {
      <div class="panel-header"><div><h1>Hash Sets</h1>
        <div class="muted">Lists of SHA-256 values that every newly registered evidence item is checked against. A match means
          the bytes are identical to a listed file; it says nothing about edited or re-encoded copies.</div></div></div>

      <div class="grid-side">
        @if (canCreate()) {
          <div class="panel stack">
            <h3>New hash set</h3>
            <label class="field">Name <input type="text" maxlength="80" [value]="name()" (input)="name.set($any($event.target).value)"
                                            data-testid="hs-name" /></label>
            <label class="field">Category
              <select [value]="category()" (change)="category.set($any($event.target).value)" data-testid="hs-category">
                @for (c of categories; track c) { <option [value]="c">{{ ui[c].label }}</option> }
              </select></label>
            <p class="muted small">{{ ui[category()].help }}</p>
            <label class="field">Description (optional)
              <input type="text" maxlength="500" [value]="description()" (input)="description.set($any($event.target).value)" /></label>
            <button class="btn primary" (click)="create()" [disabled]="!name().trim() || busy()" data-testid="hs-create">
              <app-icon name="plus" [size]="16" /> Create</button>
            @if (problem(); as p) { <app-problem [problem]="p" /> }
          </div>
        }
        <div class="stack">
          <div class="panel">
            <h3>Sets ({{ sets().length }})</h3>
            @if (!sets().length) { <p class="muted">No hash sets yet.</p> }
            @else {
              <table class="data" data-testid="hs-table">
                <thead><tr><th>Name</th><th>Category</th><th>Entries</th><th>Owner</th><th>Status</th></tr></thead>
                <tbody>
                  @for (s of sets(); track s.id) {
                    <tr>
                      <td><a [routerLink]="['/hashsets', s.id]">{{ s.name }}</a>
                        @if (s.description) { <div class="muted small">{{ s.description }}</div> }</td>
                      <td><span class="badge" [class]="ui[s.category].cls">{{ ui[s.category].label }}</span></td>
                      <td class="mono">{{ s.entry_count | number }}</td>
                      <td>{{ s.created_by }}</td>
                      <td>{{ s.active ? 'active' : 'paused' }}</td>
                    </tr>
                  }
                </tbody>
              </table>
            }
          </div>
          <div class="panel">
            <h3>Recent matches</h3>
            @if (!matches().length) { <p class="muted small">No evidence you can see matches a hash set.</p> }
            @else {
              <table class="data small" data-testid="hs-matches">
                <thead><tr><th>Evidence</th><th>Case</th><th>Set</th><th>Label</th><th>When</th></tr></thead>
                <tbody>
                  @for (m of matches(); track m.hashset_id + m.evidence_id) {
                    <tr><td><a [routerLink]="['/evidence', m.evidence_id]">{{ m.evidence_number }}</a></td>
                      <td><a [routerLink]="['/cases', m.case_id]">{{ m.case_number }}</a></td>
                      <td><span class="badge" [class]="ui[m.category].cls">{{ m.hashset }}</span></td>
                      <td>{{ m.label || '–' }}</td><td>{{ m.matched_at | date:'short' }}</td></tr>
                  }
                </tbody>
              </table>
            }
          </div>
        </div>
      </div>
    } @else if (set(); as s) {
      <div class="panel-header"><div>
        <a routerLink="/hashsets" class="small">← Hash sets</a>
        <h1>{{ s.name }}</h1>
        <div class="muted">{{ s.description || ui[s.category].help }}</div></div>
        <div class="row">
          <span class="badge" [class]="ui[s.category].cls">{{ ui[s.category].label }}</span>
          <span class="badge" [class.ok]="s.active">{{ s.active ? 'active' : 'paused' }}</span>
        </div></div>

      <div class="grid-side">
        <div class="stack">
          <div class="panel stack">
            <div class="row stats"><span><strong data-testid="hs-count">{{ s.entry_count | number }}</strong> entries</span>
              <span class="muted small">by {{ s.created_by }} · updated {{ s.updated_at | date:'short' }}</span></div>
            <app-export-button [path]="'/hashsets/' + s.id + '/export.csv'" label="Export CSV" />
            @if (s.can_edit) {
              <div class="row">
                <button class="btn outline" (click)="toggle(s)" [disabled]="busy()">{{ s.active ? 'Pause matching' : 'Resume matching' }}</button>
                <button class="btn outline danger" (click)="remove(s)" [disabled]="busy()">Delete set</button>
              </div>
            }
          </div>
          @if (s.can_edit) {
            <div class="panel stack">
              <h3>Import hashes</h3>
              <p class="muted small">One SHA-256 per line, optionally followed by a label. <span class="mono">sha256sum</span> output
                and CSV (<span class="mono">sha256,label</span>) work too. MD5 and SHA-1 lines are counted and skipped.</p>
              <textarea rows="7" [value]="paste()" (input)="paste.set($any($event.target).value)" data-testid="hs-paste"
                        placeholder="e3b0c442…b855  empty.bin"></textarea>
              <div class="muted small">{{ pasteCount() | number }} SHA-256 line{{ pasteCount() === 1 ? '' : 's' }} detected</div>
              <div class="row">
                <button class="btn primary" (click)="importText(s)" [disabled]="!paste().trim() || busy()" data-testid="hs-import">Import pasted</button>
                <button class="btn outline" (click)="picker.click()" [disabled]="busy()">Import a file…</button>
                <input #picker type="file" class="sr-only" accept=".txt,.csv,.sha256,text/plain,text/csv" (change)="importFile(s, $event)" />
              </div>
              @if (imported(); as r) {
                <div class="alert small" [class]="r.added ? 'ok' : 'info'" data-testid="hs-import-result">
                  Added {{ r.added | number }} · already present {{ r.duplicates | number }} · invalid {{ r.invalid | number }}
                  @if (r.other_algorithms) { · {{ r.other_algorithms | number }} MD5/SHA-1/SHA-512 skipped }
                  @if (r.invalid_lines.length) { <div class="muted">Invalid lines: {{ r.invalid_lines.join(', ') }}</div> }
                  @if (r.added) { <div class="muted">Existing evidence is being checked against the new entries.</div> }
                </div>
              }
            </div>
          }
          @if (problem(); as p) { <app-problem [problem]="p" /> }
        </div>
        <div class="panel">
          <div class="panel-header"><h3>Entries</h3>
            <input type="search" placeholder="Hash prefix or label" [value]="q()" (input)="search($any($event.target).value)"
                   aria-label="Search entries" /></div>
          @if (!entries().length) { <p class="muted">{{ q() ? 'No entries match.' : 'This set is empty.' }}</p> }
          @else {
            <div class="scroll"><table class="data">
              <thead><tr><th>SHA-256</th><th>Label</th><th>Added</th>@if (s.can_edit) { <th></th> }</tr></thead>
              <tbody>
                @for (e of entries(); track e.sha256) {
                  <tr><td class="mono small">{{ e.sha256 }}</td><td>{{ e.label || '–' }}</td>
                    <td class="small">{{ e.added_at | date:'short' }}</td>
                    @if (s.can_edit) { <td><button class="btn icon sm" (click)="removeEntry(s, e)" [attr.aria-label]="'Remove ' + e.sha256">✕</button></td> }</tr>
                }
              </tbody></table></div>
            <div class="row pager">
              <span class="muted small">{{ offset() + 1 | number }}–{{ offset() + entries().length | number }} of {{ total() | number }}</span>
              <button class="btn outline sm" (click)="page(-1)" [disabled]="offset() === 0">Previous</button>
              <button class="btn outline sm" (click)="page(1)" [disabled]="offset() + entries().length >= total()">Next</button>
            </div>
          }
        </div>
      </div>
    } @else {
      @if (problem(); as p) { <app-problem [problem]="p" /> } @else { <div class="panel muted">Loading…</div> }
    }
  `,
  styles: `
    .grid-side { display: grid; grid-template-columns: minmax(280px, 380px) minmax(0, 1fr); gap: var(--gap); }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    .stack { display: flex; flex-direction: column; gap: 12px; }
    .stats { gap: 14px; align-items: baseline; }
    .pager { justify-content: flex-end; gap: 10px; margin-top: 10px; align-items: center; }
    .sm { padding: 4px 10px; font-size: 12.5px; }
    textarea { font-size: 12px; }
    .btn.danger { color: var(--danger, #d33); }
    input[type=search] { max-width: 260px; }
  `,
})
export class HashSets {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly router = inject(Router);
  readonly id = input<string | undefined>(undefined);
  readonly ui = CATEGORY_UI;
  readonly categories: HashSetCategory[] = ['KNOWN_BAD', 'WATCH', 'KNOWN_GOOD'];

  readonly canCreate = computed(() => this.auth.hasRole('INVESTIGATOR') || this.auth.hasRole('ADMIN'));
  readonly sets = signal<HashSet[]>([]);
  readonly matches = signal<EvidenceHashMatch[]>([]);
  readonly set = signal<HashSet | null>(null);
  readonly entries = signal<HashEntryRow[]>([]);
  readonly total = signal(0);
  readonly offset = signal(0);
  readonly q = signal('');
  readonly name = signal('');
  readonly category = signal<HashSetCategory>('KNOWN_BAD');
  readonly description = signal('');
  readonly paste = signal('');
  readonly pasteCount = computed(() => countSha256(this.paste()));
  readonly imported = signal<HashImportResult | null>(null);
  readonly busy = signal(false);
  readonly problem = signal<Problem | null>(null);
  private searchTimer: ReturnType<typeof setTimeout> | undefined;

  constructor() {
    effect(() => {
      const id = this.id();
      this.problem.set(null);
      this.imported.set(null);
      if (id) {
        this.set.set(null);
        this.offset.set(0);
        this.q.set('');
        this.api.hashset(id).subscribe({ next: (s) => this.set.set(s), error: (e) => this.problem.set(toProblem(e)) });
        this.loadEntries(id);
      } else {
        this.loadList();
      }
    });
  }

  private fail = (e: unknown) => { this.problem.set(toProblem(e)); this.busy.set(false); };

  loadList(): void {
    this.api.hashsets().subscribe({ next: (r) => this.sets.set(r.results), error: this.fail });
    this.api.hashMatches().subscribe({ next: (r) => this.matches.set(r.results), error: () => this.matches.set([]) });
  }

  loadEntries(id: string): void {
    this.api.hashEntries(id, this.q().trim(), this.offset()).subscribe({
      next: (r) => { this.entries.set(r.results); this.total.set(r.count); },
      error: this.fail,
    });
  }

  create(): void {
    this.busy.set(true);
    this.problem.set(null);
    this.api.createHashset({ name: this.name().trim(), category: this.category(), description: this.description().trim() })
      .subscribe({
        next: (s) => { this.busy.set(false); this.name.set(''); this.description.set(''); void this.router.navigate(['/hashsets', s.id]); },
        error: this.fail,
      });
  }

  private afterImport(s: HashSet) {
    return {
      next: (r: HashImportResult) => {
        this.imported.set(r);
        this.set.set({ ...s, entry_count: r.entry_count });
        this.paste.set('');
        this.busy.set(false);
        this.loadEntries(s.id);
      },
      error: this.fail,
    };
  }

  importText(s: HashSet): void {
    this.busy.set(true);
    this.problem.set(null);
    this.api.importHashes(s.id, { text: this.paste() }).subscribe(this.afterImport(s));
  }

  importFile(s: HashSet, e: Event): void {
    const input = e.target as HTMLInputElement;
    const f = input.files?.[0];
    input.value = '';
    if (!f) return;
    const fd = new FormData();
    fd.append('file', f);
    this.busy.set(true);
    this.problem.set(null);
    this.api.importHashes(s.id, fd).subscribe(this.afterImport(s));
  }

  toggle(s: HashSet): void {
    this.busy.set(true);
    this.api.updateHashset(s.id, { active: !s.active }).subscribe({
      next: (n) => { this.set.set(n); this.busy.set(false); }, error: this.fail });
  }

  remove(s: HashSet): void {
    if (!confirm(`Delete the hash set "${s.name}" and its ${s.entry_count} entries? Existing match records for it are removed too.`)) return;
    this.busy.set(true);
    this.api.deleteHashset(s.id).subscribe({
      next: () => { this.busy.set(false); void this.router.navigate(['/hashsets']); }, error: this.fail });
  }

  removeEntry(s: HashSet, e: HashEntryRow): void {
    this.api.deleteHashEntry(s.id, e.sha256).subscribe({
      next: () => { this.set.set({ ...s, entry_count: Math.max(0, s.entry_count - 1) }); this.loadEntries(s.id); },
      error: this.fail,
    });
  }

  search(v: string): void {
    this.q.set(v);
    this.offset.set(0);
    clearTimeout(this.searchTimer);
    this.searchTimer = setTimeout(() => { const id = this.id(); if (id) this.loadEntries(id); }, 250);
  }

  page(dir: number): void {
    this.offset.set(Math.max(0, this.offset() + dir * PAGE));
    const id = this.id();
    if (id) this.loadEntries(id);
  }
}
