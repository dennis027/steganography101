import { ExportButton } from '../../shared/export-button';
import { DatePipe } from '@angular/common';
import { Component, DestroyRef, computed, effect, inject, input, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import {
  CaseDetail, CaseMember, CaseReport, CaseRole, CaseStatus, EvidenceItem, EvidenceOperation, Finding, FindingKind, Problem,
} from '../../core/models';
import { pollOperation } from '../../core/poll';
import { toProblem } from '../../core/problem';
import { Dropzone } from '../../shared/dropzone';
import { bytes, shortHash } from '../../shared/format';
import { ProblemAlert } from '../../shared/problem-alert';
import { VERDICT_UI } from '../analysis/analysis-util';
import { CaseDiscussion } from './case-discussion';
import { CaseTasks } from './case-tasks';
import { CaseTimeline } from './case-timeline';
import { KIND_UI, STATUS_UI, canManage, canWrite, findingThreads } from './cases-util';

type Tab = 'evidence' | 'findings' | 'tasks' | 'discussion' | 'reports' | 'timeline' | 'members';
const TABS: Tab[] = ['evidence', 'findings', 'tasks', 'discussion', 'reports', 'timeline', 'members'];

@Component({
  selector: 'app-case-detail',
  imports: [DatePipe, FormsModule, RouterLink, Dropzone, ProblemAlert, ExportButton, CaseTasks, CaseDiscussion, CaseTimeline],
  template: `
    @if (c(); as c) {
      <div class="panel-header">
        <div>
          <div class="muted small"><a routerLink="/cases">Cases</a> / <span class="mono">{{ c.case_number }}</span></div>
          <h1>{{ c.title }}</h1>
          <div class="row small">
            <span [class]="'badge ' + statusUi[c.status].cls" data-testid="case-status">{{ statusUi[c.status].label }}</span>
            <span class="muted">opened {{ c.created_at | date:'yyyy-MM-dd HH:mm' }} by {{ c.created_by.display_name }}</span>
            @if (c.my_role) { <span class="badge info">{{ c.my_role }}</span> }
            @else { <span class="badge planned">oversight · read-only</span> }
          </div>
        </div>
        <div class="row">
          <div class="bundle">
            <a class="btn outline" [href]="api.caseBundleUrl(c.id, bundleOriginals())" download data-testid="case-bundle"
               title="ZIP of the case record with a SHA256SUMS manifest">Export bundle</a>
            @if (c.my_role) {
              <label class="small muted"><input type="checkbox" [checked]="bundleOriginals()" (change)="bundleOriginals.set($any($event.target).checked)" />
                include originals</label>
            }
          </div>
        @if (manage()) {
            @if (c.status !== 'OPEN') { <button class="btn" (click)="setStatus('OPEN')">Reopen</button> }
            @if (c.status === 'OPEN') { <button class="btn" (click)="setStatus('ON_HOLD')">Put on hold</button> }
            @if (c.status !== 'CLOSED') { <button class="btn danger" (click)="setStatus('CLOSED')">Close case</button> }
        }
        </div>
      </div>
      @if (c.description) { <p class="muted desc">{{ c.description }}</p> }
      @if (c.status === 'CLOSED') {
        <div class="alert info small">This case is closed. Its record is read-only until the lead reopens it; reports can still be downloaded.</div>
      }
      @if (problem(); as p) { <app-problem [problem]="p" /> }

      <div class="seg tabs" role="tablist">
        @for (t of tabs; track t.id) {
          <button type="button" role="tab" [class.on]="tab() === t.id" [attr.aria-selected]="tab() === t.id" (click)="tab.set(t.id)">
            {{ t.label }} <span class="muted">{{ count(t.id) }}</span></button>
        }
      </div>

      <!-- Evidence -->
      @if (tab() === 'evidence') {
        <div class="grid-side">
          @if (write()) {
            <form class="panel stack" (ngSubmit)="register()">
              <h3>Register evidence</h3>
              <app-dropzone label="Drop the original file" hint="Stored unchanged; SHA-256 fixed at registration"
                            [maxBytes]="200 * 1024 * 1024" (fileChange)="evFile.set($event)" />
              <label class="field">Source and acquisition
                <textarea name="source" [(ngModel)]="evSource" required maxlength="2000" rows="3"
                          placeholder="Where and how the file was obtained (device, path, seizure reference)"></textarea></label>
              <label class="field">Acquired at (optional)
                <input type="datetime-local" name="acq" [(ngModel)]="evAcquired" /></label>
              <button class="btn primary" type="submit" [disabled]="!evFile() || !evSource.trim() || busy()">Register</button>
            </form>
          }
          <div class="panel" [class.span]="!write()">
            <div class="panel-header"><h3>Evidence register</h3>
              @if (evidence().length) { <app-export-button [path]="'/cases/' + id() + '/evidence.csv'" testId="export-evidence" /> }</div>
            @if (!evidence().length) { <div class="muted">No evidence registered.</div> }
            @else {
              <table class="data">
                <thead><tr><th>Item</th><th>File</th><th>SHA-256</th><th>Integrity</th><th>Registered</th></tr></thead>
                <tbody>
                  @for (e of evidence(); track e.id) {
                    <tr>
                      <td class="mono"><a [routerLink]="['/evidence', e.id]" [attr.data-testid]="'ev-' + e.evidence_number">{{ e.evidence_number }}</a>
                        @for (m of e.hashset_matches ?? []; track m.hashset_id) {
                          <span class="badge" [class]="m.category === 'KNOWN_GOOD' ? 'ok' : m.category === 'KNOWN_BAD' ? 'danger' : 'warn'"
                                [title]="'Matches hash set ' + m.hashset">{{ m.category === 'KNOWN_GOOD' ? 'known good' : 'hash match' }}</span>
                        }</td>
                      <td>{{ e.file.filename || '(unnamed)' }}<div class="muted small">{{ e.file.detected_mime }} · {{ fmtBytes(e.file.size_bytes) }}</div></td>
                      <td class="mono" [title]="e.registered_sha256">{{ short(e.registered_sha256, 16) }}</td>
                      <td><span class="badge" [class.ok]="e.integrity_status === 'VERIFIED'" [class.danger]="e.integrity_status === 'MISMATCH'">
                        {{ e.integrity_status }}</span></td>
                      <td class="small">{{ e.registered_at | date:'yyyy-MM-dd HH:mm' }}<div class="muted">{{ e.registered_by.username }}</div></td>
                    </tr>
                  }
                </tbody>
              </table>
            }
          </div>
        </div>
      }

      <!-- Findings -->
      @if (tab() === 'findings') {
        <div class="grid-side">
          @if (write()) {
            <form class="panel stack" (ngSubmit)="addFinding()">
              <h3>{{ supersedes() ? 'Correct finding' : 'Record finding' }}</h3>
              @if (supersedes(); as s) {
                <div class="alert warn small">Corrections never edit the original: it stays in the record, marked as superseded.
                  <div class="top"><button type="button" class="btn ghost" (click)="cancelCorrection()">Cancel correction</button></div></div>
              }
              <div class="seg" role="radiogroup" aria-label="Finding type">
                @for (k of kinds; track k) {
                  <button type="button" role="radio" [attr.aria-checked]="fKind() === k" [class.on]="fKind() === k" (click)="fKind.set(k)">{{ kindUi[k].label }}</button>
                }
              </div>
              <div class="muted small">{{ kindUi[fKind()].hint }}</div>
              @if (fKind() === 'AUTOMATED_RESULT') {
                <label class="field">Analysis cited
                  <select name="op" [(ngModel)]="fOperation" required>
                    <option value="">Select an analysis…</option>
                    @for (o of citable(); track o.id) {
                      <option [value]="o.id">{{ o.evidence_number }} · {{ opLabel(o) }} · {{ o.created_at | date:'MM-dd HH:mm' }}</option>
                    }
                  </select></label>
                @if (!citable().length) { <div class="muted small">Run an analysis from an evidence item first.</div> }
              } @else {
                <label class="field">About evidence (optional)
                  <select name="ev" [(ngModel)]="fEvidence">
                    <option value="">The case as a whole</option>
                    @for (e of evidence(); track e.id) { <option [value]="e.id">{{ e.evidence_number }} · {{ e.file.filename }}</option> }
                  </select></label>
              }
              <label class="field">Finding
                <textarea name="text" [(ngModel)]="fText" required maxlength="5000" rows="5"></textarea></label>
              <button class="btn primary" type="submit"
                      [disabled]="!fText.trim() || busy() || (fKind() === 'AUTOMATED_RESULT' && !fOperation)">
                {{ supersedes() ? 'Record correction' : 'Record finding' }}</button>
            </form>
          }
          <div class="stack" [class.span]="!write()">
            @if (!threads().length) { <div class="panel muted">No findings recorded.</div> }
            @for (t of threads(); track t.current.id) {
              <article class="panel finding" [attr.data-testid]="'finding-' + t.current.id">
                <div class="row">
                  <span [class]="'badge ' + kindUi[t.current.kind].cls">{{ kindUi[t.current.kind].label }}</span>
                  @if (t.current.evidence_number) { <span class="mono small">{{ t.current.evidence_number }}</span> }
                  <span class="spacer"></span>
                  <span class="muted small">{{ t.current.author.display_name }} · {{ t.current.created_at | date:'yyyy-MM-dd HH:mm' }}</span>
                  @if (write()) { <button type="button" class="btn ghost small" (click)="correct(t.current)">Correct</button> }
                </div>
                <p class="text">{{ t.current.text }}</p>
                @if (t.current.operation_id) {
                  <div class="small">Cites <a [routerLink]="['/operations', t.current.operation_id]" class="mono">{{ short(t.current.operation_id, 8) }}</a></div>
                }
                @if (t.history.length) {
                  <details class="small top"><summary>{{ t.history.length }} earlier {{ t.history.length === 1 ? 'version' : 'versions' }}</summary>
                    @for (h of t.history; track h.id) {
                      <div class="old"><span class="muted">{{ h.author.username }} · {{ h.created_at | date:'yyyy-MM-dd HH:mm' }}</span>
                        <div class="text">{{ h.text }}</div></div>
                    }
                  </details>
                }
              </article>
            }
          </div>
        </div>
      }

      <!-- Reports -->
      @if (tab() === 'reports') {
        <div class="grid-side">
          @if (write()) {
            <form class="panel stack" (ngSubmit)="generate()">
              <h3>Generate report</h3>
              <div class="field small">Evidence to include</div>
              @for (e of evidence(); track e.id) {
                <label class="check"><input type="checkbox" [checked]="included().has(e.id)" (change)="toggle(e.id)" />
                  <span class="mono">{{ e.evidence_number }}</span> <span class="muted small">{{ e.file.filename }}</span></label>
              }
              @if (!evidence().length) { <div class="muted small">No evidence yet; the report will cover findings only.</div> }
              <label class="field">Analyst conclusion
                <textarea name="concl" [(ngModel)]="conclusion" maxlength="10000" rows="5"
                          placeholder="Your conclusion, in your own words. It is printed as written."></textarea></label>
              <button class="btn primary" type="submit" [disabled]="busy()">{{ rendering() ? 'Rendering…' : 'Generate PDF + JSON' }}</button>
              <div class="muted small">Each evidence item's hash is re-checked while rendering; the inclusion is logged in its custody.</div>
            </form>
          }
          <div class="stack" [class.span]="!write()">
            @if (!reports().length) { <div class="panel muted">No reports generated.</div> }
            @for (r of reports(); track r.id) {
              <article class="panel" [attr.data-testid]="'report-' + r.report_number">
                <div class="panel-header">
                  <div><h3 class="mono">{{ r.report_number }}</h3>
                    <div class="muted small">{{ r.generated_at | date:'yyyy-MM-dd HH:mm' }} · {{ r.generated_by }} ·
                      {{ r.evidence_numbers.length }} evidence {{ r.evidence_numbers.length === 1 ? 'item' : 'items' }}</div></div>
                  @if (r.status === 'READY') {
                    <div class="row">
                      <a class="btn primary" [href]="api.reportDownloadUrl(r.id, 'pdf')" download>PDF</a>
                      <a class="btn" [href]="api.reportDownloadUrl(r.id, 'json')" download>JSON</a>
                    </div>
                  } @else {
                    <span class="badge" [class.danger]="r.status === 'FAILED'" [class.info]="r.status === 'QUEUED'">{{ r.status }}</span>
                  }
                </div>
                @if (r.status === 'READY') {
                  <dl class="kv small">
                    <dt>PDF SHA-256</dt><dd>{{ r.sha256_pdf }}</dd>
                    <dt>JSON SHA-256</dt><dd>{{ r.sha256_json }}</dd>
                    <dt>Audit chain head</dt><dd>{{ r.audit_head_hash }}</dd>
                  </dl>
                }
              </article>
            }
          </div>
        </div>
      }

      @if (tab() === 'tasks') {
        <app-case-tasks [caseId]="c.id" [writable]="write()" [manage]="manage()" [members]="members()" [evidence]="evidence()"
                        (countChange)="openTasks.set($event)" />
      }
      @if (tab() === 'discussion') {
        <app-case-discussion [caseId]="c.id" [writable]="c.status !== 'CLOSED'" (countChange)="commentCount.set($event)" />
      }
      @if (tab() === 'timeline') { <app-case-timeline [caseId]="c.id" /> }

      <!-- Members -->
      @if (tab() === 'members') {
        <div class="grid-side">
          @if (manage() && c.status !== 'CLOSED') {
            <form class="panel stack" (ngSubmit)="addMember()">
              <h3>Add investigator</h3>
              <label class="field">Investigator
                <select name="cand" [(ngModel)]="mUser" required>
                  <option value="">Select…</option>
                  @for (u of candidates(); track u.username) { <option [value]="u.username">{{ u.display_name }} ({{ u.username }})</option> }
                </select></label>
              <label class="field">Role in case
                <select name="mrole" [(ngModel)]="mRole">
                  <option value="ANALYST">Analyst: can add evidence, findings and reports</option>
                  <option value="VIEWER">Viewer: read-only</option>
                  <option value="LEAD">Lead: also manages members and status</option>
                </select></label>
              <button class="btn primary" type="submit" [disabled]="!mUser || busy()">Add</button>
            </form>
          }
          <div class="panel" [class.span]="!(manage() && c.status !== 'CLOSED')">
            <table class="data">
              <thead><tr><th>Member</th><th>Role</th><th>Added</th><th></th></tr></thead>
              <tbody>
                @for (m of members(); track m.user.id) {
                  <tr>
                    <td>{{ m.user.display_name }} <span class="muted small mono">{{ m.user.username }}</span></td>
                    <td><span class="badge info">{{ m.role_in_case }}</span></td>
                    <td class="small">{{ m.added_at | date:'yyyy-MM-dd' }} · {{ m.added_by.username }}</td>
                    <td>@if (manage() && c.status !== 'CLOSED') {
                      <button class="btn ghost small" (click)="removeMember(m)">Remove</button> }</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        </div>
      }
    } @else if (problem(); as p) { <app-problem [problem]="p" /> }
    @else { <div class="muted">Loading…</div> }
  `,
  styles: `
    .tabs { margin: 6px 0 14px; flex-wrap: wrap; }
    .bundle { display: flex; flex-direction: column; gap: 2px; align-items: flex-end; }
    .bundle label { display: flex; gap: 5px; align-items: center; }
    .desc { white-space: pre-wrap; margin-top: 0; }
    .grid-side { display: grid; grid-template-columns: minmax(260px, 360px) minmax(0, 1fr); gap: var(--gap); align-items: start; }
    .span { grid-column: 1 / -1; }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    .finding .text { white-space: pre-wrap; margin: 8px 0 4px; }
    .old { border-left: 2px solid var(--line-strong); padding-left: 10px; margin-top: 8px; color: var(--text-2); }
    .old .text { text-decoration: line-through; text-decoration-color: var(--text-2); white-space: pre-wrap; }
    .top { margin-top: 8px; }
    .btn.small { padding: 3px 9px; font-size: 12px; }
    h3 { margin: 0; }
  `,
})
export class CaseDetailPage {
  readonly id = input.required<string>();
  protected readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly statusUi = STATUS_UI;
  protected readonly kindUi = KIND_UI;
  protected readonly kinds: FindingKind[] = ['OBSERVED_FACT', 'ANALYST_INTERPRETATION', 'AUTOMATED_RESULT'];
  protected readonly tabs: { id: Tab; label: string }[] = [
    { id: 'evidence', label: 'Evidence' }, { id: 'findings', label: 'Findings' }, { id: 'tasks', label: 'Tasks' },
    { id: 'discussion', label: 'Discussion' }, { id: 'reports', label: 'Reports' }, { id: 'timeline', label: 'Timeline' },
    { id: 'members', label: 'Members' }];
  /** ?tab=… from notification links. */
  readonly tabParam = input<string | undefined>(undefined, { alias: 'tab' });
  protected readonly openTasks = signal(0);
  protected readonly commentCount = signal(0);
  protected readonly bundleOriginals = signal(false);
  protected readonly fmtBytes = bytes;
  protected readonly short = shortHash;

  protected readonly c = signal<CaseDetail | null>(null);
  protected readonly evidence = signal<EvidenceItem[]>([]);
  protected readonly findings = signal<Finding[]>([]);
  protected readonly ops = signal<EvidenceOperation[]>([]);
  protected readonly reports = signal<CaseReport[]>([]);
  protected readonly members = signal<CaseMember[]>([]);
  protected readonly candidates = signal<{ username: string; display_name: string }[]>([]);
  protected readonly tab = signal<Tab>('evidence');
  protected readonly busy = signal(false);
  protected readonly rendering = signal(false);
  protected readonly problem = signal<Problem | null>(null);

  protected readonly write = computed(() => {
    const c = this.c();
    return !!c && canWrite(c.my_role, c.status, this.auth.user()?.roles ?? []);
  });
  protected readonly manage = computed(() => {
    const c = this.c();
    return !!c && canManage(c.my_role, this.auth.user()?.roles ?? []);
  });
  protected readonly threads = computed(() => findingThreads(this.findings()));
  protected readonly citable = computed(() => this.ops().filter((o) => o.status === 'SUCCEEDED'));

  // forms
  protected readonly evFile = signal<File | null>(null);
  protected evSource = '';
  protected evAcquired = '';
  protected readonly fKind = signal<FindingKind>('OBSERVED_FACT');
  protected readonly supersedes = signal<Finding | null>(null);
  protected fText = '';
  protected fEvidence = '';
  protected fOperation = '';
  protected readonly included = signal(new Set<string>());
  protected conclusion = '';
  protected mUser = '';
  protected mRole: CaseRole = 'ANALYST';

  constructor() {
    effect(() => this.load(this.id()));
    effect(() => {
      const t = this.tabParam();
      if (t && (TABS as string[]).includes(t)) this.tab.set(t as Tab);
    });
  }

  count(t: Tab): string {
    const n = { evidence: this.evidence().length, findings: this.threads().length, reports: this.reports().length,
      members: this.members().length, tasks: this.openTasks(), discussion: this.commentCount(), timeline: 0 }[t];
    return n ? String(n) : '';
  }

  opLabel(o: EvidenceOperation): string {
    if (o.kind === 'ML_CLASSIFY') return `ML ${o.probability !== undefined ? (o.probability * 100).toFixed(1) + ' %' : ''}`;
    return `Statistical ${o.verdict ? VERDICT_UI[o.verdict].short : ''}`;
  }

  private fail(e: unknown): void {
    this.problem.set(toProblem(e));
    this.busy.set(false);
  }

  load(id: string): void {
    this.api.case(id).subscribe({ next: (c) => { this.c.set(c); this.members.set(c.members); }, error: (e) => this.fail(e) });
    this.api.evidenceList(id).subscribe((r) => {
      this.evidence.set(r.results);
      this.included.set(new Set(r.results.map((e) => e.id)));
    });
    this.api.findings(id).subscribe((r) => this.findings.set(r.results));
    this.api.caseOperations(id).subscribe((r) => this.ops.set(r.results));
    this.api.reports(id).subscribe((r) => this.reports.set(r.results));
    this.api.members(id).subscribe((r) => { this.members.set(r.members); this.candidates.set(r.candidates); });
    this.api.caseTasks(id).subscribe((r) => this.openTasks.set(r.results.filter((t) => t.status !== 'DONE').length));
    this.api.caseComments(id).subscribe((r) => this.commentCount.set(r.results.length));
  }

  setStatus(s: CaseStatus): void {
    this.problem.set(null);
    this.api.setCaseStatus(this.id(), s).subscribe({ next: () => this.load(this.id()), error: (e) => this.fail(e) });
  }

  register(): void {
    const f = this.evFile();
    if (!f) return;
    const form = new FormData();
    form.append('file', f, f.name);
    form.append('source_description', this.evSource.trim());
    if (this.evAcquired) form.append('acquired_at', new Date(this.evAcquired).toISOString());
    this.busy.set(true);
    this.problem.set(null);
    this.api.registerEvidence(this.id(), form).subscribe({
      next: () => { this.busy.set(false); this.evSource = ''; this.evAcquired = ''; this.load(this.id()); },
      error: (e) => this.fail(e),
    });
  }

  correct(f: Finding): void {
    this.supersedes.set(f);
    this.fKind.set(f.kind);
    this.fText = f.text;
    this.fEvidence = f.evidence_item_id ?? '';
    this.fOperation = f.operation_id ?? '';
  }

  cancelCorrection(): void {
    this.supersedes.set(null);
    this.fText = '';
  }

  addFinding(): void {
    const auto = this.fKind() === 'AUTOMATED_RESULT';
    const body: Record<string, unknown> = {
      kind: this.fKind(), text: this.fText.trim(),
      evidence_id: !auto && this.fEvidence ? this.fEvidence : null,
      operation_id: auto ? this.fOperation : null,
      supersedes: this.supersedes()?.id ?? null,
    };
    this.busy.set(true);
    this.problem.set(null);
    this.api.addFinding(this.id(), body).subscribe({
      next: () => {
        this.busy.set(false); this.fText = ''; this.fOperation = ''; this.fEvidence = ''; this.supersedes.set(null);
        this.api.findings(this.id()).subscribe((r) => this.findings.set(r.results));
      },
      error: (e) => this.fail(e),
    });
  }

  toggle(id: string): void {
    const s = new Set(this.included());
    if (s.has(id)) s.delete(id); else s.add(id);
    this.included.set(s);
  }

  generate(): void {
    this.busy.set(true);
    this.rendering.set(true);
    this.problem.set(null);
    this.api.generateReport(this.id(), { evidence_ids: [...this.included()], analyst_conclusion: this.conclusion }).subscribe({
      next: (r) => {
        this.api.reports(this.id()).subscribe((x) => this.reports.set(x.results));
        pollOperation(this.api, r.operation_id).pipe(takeUntilDestroyed(this.destroyRef)).subscribe({
          next: (op) => {
            if (op.status === 'SUCCEEDED' || op.status === 'FAILED') {
              this.busy.set(false);
              this.rendering.set(false);
              if (op.status === 'FAILED') this.problem.set({ type: 'about:blank', code: op.error_code || 'FAILED', title: 'Report generation failed',
                  detail: op.error_message, status: 500 });
              this.api.reports(this.id()).subscribe((x) => this.reports.set(x.results));
            }
          },
          error: (e) => { this.rendering.set(false); this.fail(e); },
        });
      },
      error: (e) => { this.rendering.set(false); this.fail(e); },
    });
  }

  addMember(): void {
    this.busy.set(true);
    this.api.addMember(this.id(), this.mUser, this.mRole).subscribe({
      next: () => { this.busy.set(false); this.mUser = ''; this.load(this.id()); },
      error: (e) => this.fail(e),
    });
  }

  removeMember(m: CaseMember): void {
    this.api.removeMember(this.id(), m.user.username).subscribe({ next: () => this.load(this.id()), error: (e) => this.fail(e) });
  }
}
