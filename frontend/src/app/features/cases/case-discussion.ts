import { DatePipe } from '@angular/common';
import { Component, computed, effect, inject, input, output, signal } from '@angular/core';
import { ApiService } from '../../core/api.service';
import { CaseComment, PersonRef, Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { ProblemAlert } from '../../shared/problem-alert';

export interface Segment { text: string; mention: boolean }

/** Split a comment into plain text and @mentions of the given usernames (rendered as text, never HTML). */
export function segments(body: string, mentioned: string[]): Segment[] {
  if (!mentioned.length) return [{ text: body, mention: false }];
  const names = new Set(mentioned.map((m) => m.toLowerCase()));
  const out: Segment[] = [];
  const rx = /(?<![\w@])@([A-Za-z0-9_.-]{1,150})/g;
  let last = 0;
  for (const m of body.matchAll(rx)) {
    const name = m[1].replace(/\.+$/, '');
    if (!names.has(name.toLowerCase())) continue;
    const start = m.index ?? 0;
    if (start > last) out.push({ text: body.slice(last, start), mention: false });
    out.push({ text: '@' + name, mention: true });
    last = start + 1 + name.length;
  }
  if (last < body.length) out.push({ text: body.slice(last), mention: false });
  return out;
}

/** The partial @name being typed at the end of the text, if any. */
export function mentionQuery(text: string): string | null {
  const m = /(?:^|\s)@([A-Za-z0-9_.-]{0,40})$/.exec(text);
  return m ? m[1] : null;
}

@Component({
  selector: 'app-case-discussion',
  imports: [DatePipe, ProblemAlert],
  template: `
    <div class="panel">
      <div class="panel-header"><div><h3>Discussion</h3>
        <div class="muted small">Notes between case members. Comments cannot be edited or deleted, so write them as you would a
          case note. Mention a member with &#64;username to notify them.</div></div></div>
      @if (!comments().length) { <p class="muted">No comments yet.</p> }
      <ol class="thread" data-testid="comments">
        @for (c of comments(); track c.id) {
          <li>
            <span class="avatar" aria-hidden="true">{{ initials(c.author.display_name) }}</span>
            <div class="bubble">
              <div class="meta"><strong>{{ c.author.display_name }}</strong>
                <span class="muted small">{{ c.created_at | date:'yyyy-MM-dd HH:mm' }}</span></div>
              <p class="body">@for (s of segs(c); track $index) {<span [class.mention]="s.mention">{{ s.text }}</span>}</p>
            </div>
          </li>
        }
      </ol>
      @if (canPost() && writable()) {
        <div class="composer">
          <textarea rows="3" maxlength="4000" [value]="draft()" (input)="draft.set($any($event.target).value)"
                    (keydown.control.enter)="post()" placeholder="Write a comment… (Ctrl+Enter to post)" data-testid="comment-input"
                    aria-label="Comment"></textarea>
          @if (suggestions().length) {
            <div class="suggest" role="listbox" aria-label="Mention a member">
              @for (m of suggestions(); track m.username) {
                <button type="button" role="option" (click)="pick(m)">{{ m.display_name }} <span class="muted mono">&#64;{{ m.username }}</span></button>
              }
            </div>
          }
          <div class="row end">
            <span class="muted small">{{ draft().length }} / 4000</span>
            <button class="btn primary" (click)="post()" [disabled]="!draft().trim() || busy()" data-testid="comment-post">Post comment</button>
          </div>
        </div>
      } @else if (!canPost()) {
        <p class="muted small">Only case members can post. You have read-only oversight.</p>
      } @else {
        <p class="muted small">The case is closed; reopen it to continue the discussion.</p>
      }
      @if (problem(); as p) { <app-problem [problem]="p" /> }
    </div>
  `,
  styles: `
    h3 { margin: 0; }
    .thread { list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-direction: column; gap: 14px; }
    .thread li { display: flex; gap: 10px; align-items: flex-start; }
    .avatar { flex: none; width: 32px; height: 32px; border-radius: 50%; display: grid; place-items: center; font-size: 12px;
      font-weight: 600; background: var(--accent-dim); color: var(--accent-text); }
    .bubble { flex: 1; min-width: 0; background: var(--bg-2); border: 1px solid var(--line); border-radius: 10px; padding: 8px 12px; }
    .meta { display: flex; gap: 10px; align-items: baseline; }
    .body { margin: 4px 0 0; white-space: pre-wrap; word-break: break-word; }
    .mention { color: var(--accent-text); background: var(--accent-dim); border-radius: 4px; padding: 0 3px; font-weight: 500; }
    .composer { margin-top: 16px; position: relative; display: flex; flex-direction: column; gap: 8px; }
    .composer textarea { font-family: inherit; font-size: 14px; min-height: 80px; }
    .suggest { position: absolute; top: 100%; left: 0; z-index: 5; background: var(--bg-1); border: 1px solid var(--line);
      border-radius: 8px; box-shadow: var(--shadow-pop); display: flex; flex-direction: column; min-width: 240px; margin-top: -40px; }
    .suggest button { text-align: left; padding: 8px 12px; background: none; border: 0; color: var(--text-0); cursor: pointer; font: inherit; }
    .suggest button:hover { background: var(--bg-2); }
    .end { justify-content: space-between; align-items: center; }
  `,
})
export class CaseDiscussion {
  private readonly api = inject(ApiService);
  readonly caseId = input.required<string>();
  readonly writable = input(true);
  readonly countChange = output<number>();
  readonly comments = signal<CaseComment[]>([]);
  readonly members = signal<PersonRef[]>([]);
  readonly canPost = signal(false);
  readonly draft = signal('');
  readonly busy = signal(false);
  readonly problem = signal<Problem | null>(null);
  readonly suggestions = computed(() => {
    const q = mentionQuery(this.draft());
    if (q === null) return [];
    const ql = q.toLowerCase();
    return this.members().filter((m) => m.username.toLowerCase().startsWith(ql) || m.display_name.toLowerCase().includes(ql)).slice(0, 6);
  });

  constructor() {
    effect(() => this.load(this.caseId()));
  }

  segs(c: CaseComment): Segment[] { return segments(c.body, c.mentions); }
  initials(name: string): string { return name.split(/\s+/).map((p) => p[0] ?? '').join('').slice(0, 2).toUpperCase(); }

  load(id: string): void {
    this.api.caseComments(id).subscribe({
      next: (r) => { this.comments.set(r.results); this.members.set(r.members); this.canPost.set(r.can_post); this.countChange.emit(r.results.length); },
      error: (e) => this.problem.set(toProblem(e)),
    });
  }

  pick(m: PersonRef): void {
    this.draft.update((d) => d.replace(/@([A-Za-z0-9_.-]{0,40})$/, `@${m.username} `));
  }

  post(): void {
    const body = this.draft().trim();
    if (!body || this.busy()) return;
    this.busy.set(true);
    this.problem.set(null);
    this.api.postComment(this.caseId(), body).subscribe({
      next: () => { this.draft.set(''); this.busy.set(false); this.load(this.caseId()); },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }
}
