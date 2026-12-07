import { DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { MEDIA_UI, Media } from '../../shared/media-ui';
import { ApiService } from '../../core/api.service';
import { AlgorithmInfo, ExtractResponse, Problem } from '../../core/models';
import { toProblem } from '../../core/problem';
import { Dropzone } from '../../shared/dropzone';
import { ProblemAlert } from '../../shared/problem-alert';

const HINTS: Record<string, string> = {
  NO_PAYLOAD_FOUND: 'No marked Umbra payload was found. If the file used the stealth profile, enter its password.',
  PASSWORD_REQUIRED: 'This payload is encrypted. Enter the password used when it was embedded.',
  AUTHENTICATION_FAILED: 'The password is wrong or the payload was tampered with. No plaintext was released.',
  NO_PAYLOAD_OR_WRONG_PASSWORD: 'Either there is no stealth payload in this file or the password is wrong. These cases are indistinguishable by design.',
  PAYLOAD_CORRUPT: 'The embedded data is damaged (for example because {damage}).',
  HEADER_CORRUPT: 'The payload header is damaged.',
};

@Component({
  selector: 'app-extract',
  imports: [FormsModule, DecimalPipe, RouterLink, Dropzone, ProblemAlert],
  template: `
    <div class="panel-header"><div><h1>{{ ui.extractTitle }}</h1>
      <div class="muted">Recover a hidden payload and verify its integrity. Extracted files are never opened or executed by the platform.</div></div></div>
    <div class="grid-2">
      <section class="stack">
        <div class="panel">
          <h3>Stego {{ media === 'audio' ? 'audio' : 'image' }}</h3>
          <app-dropzone [label]="ui.stegoLabel" [accept]="ui.accept" [maxBytes]="ui.maxBytes"
                        (fileChange)="stego.set($event)" />
        </div>
        <div class="panel">
          <h3>Parameters</h3>
          <div class="grid-2">
            <label class="field">Algorithm
              <select [ngModel]="algorithm()" (ngModelChange)="algorithm.set($event)" name="algorithm">
                <option value="">Auto-detect</option>
                @for (a of algorithms(); track a.id) {
                  <option [value]="a.id" [disabled]="a.status !== 'available'">{{ a.name }}</option>
                }
              </select></label>
            <label class="field">Profile
              <select [ngModel]="profile()" (ngModelChange)="profile.set($event)" name="profile">
                <option value="auto">Auto (marked, then stealth)</option>
                <option value="marked">Marked</option>
                <option value="stealth">Stealth</option>
              </select></label>
          </div>
          <label class="field top">Password (if encrypted)
            <input type="password" [ngModel]="password()" (ngModelChange)="password.set($event)" name="pw"
                   autocomplete="off" /></label>
          <button class="btn primary wide top" (click)="extract()" [disabled]="!stego() || busy()">
            {{ busy() ? 'Extracting…' : 'Extract payload' }}</button>
          @if (problem(); as p) {
            <div class="top"><app-problem [problem]="p" /></div>
            @if (hint()) { <p class="muted small">{{ hint() }}</p> }
          }
        </div>
      </section>

      <section class="stack">
        @if (result(); as r) {
          <div class="panel">
            <div class="panel-header"><h2>Payload recovered</h2>
              @if (r.integrity_verified) { <span class="badge ok">SHA-256 verified</span> }
              @else { <span class="badge danger">Integrity not verified</span> }
            </div>
            <dl class="kv">
              <dt>Content</dt><dd>{{ r.content_type === 'TEXT' ? 'Text message' : 'File' }} · {{ r.size_bytes | number }} bytes</dd>
              <dt>Algorithm</dt><dd>{{ r.algorithm }} · {{ r.profile }} profile</dd>
              <dt>Protection</dt><dd>{{ r.encrypted ? 'Encrypted (authenticated)' : 'Not encrypted' }}{{ r.compressed ? ' · compressed' : '' }}</dd>
              @if (r.container_version === 2) {
                <dt>Error correction</dt><dd>Container v2 · {{ r.ecc_corrections }} damaged bytes repaired</dd>
              }
              <dt>SHA-256</dt><dd class="hash">{{ r.sha256 }}</dd>
              <dt>Operation</dt><dd><a [routerLink]="['/operations', r.operation_id]">{{ r.operation_id }}</a></dd>
            </dl>
            @if (r.text !== undefined) {
              <h3 class="top">Message</h3>
              <pre class="message">{{ r.text }}</pre>
            }
            @if (r.file; as f) {
              <h3 class="top">File</h3>
              <dl class="kv">
                <dt>Filename</dt><dd>{{ f.filename }}</dd>
                <dt>Detected type</dt><dd>{{ f.detected_label }} ({{ f.detected_type }})</dd>
                <dt>Declared type</dt><dd>{{ f.declared_mime || '—' }} <span class="muted">(informational, not trusted)</span></dd>
                <dt>Available until</dt><dd>{{ f.expires_at }}</dd>
              </dl>
              <div class="alert warn small top">Treat recovered files as untrusted. Open them only in an isolated environment.</div>
              <a class="btn primary top-inline" [href]="downloadUrl()" download>Download file</a>
            }
          </div>
        } @else {
          <div class="panel muted">The recovered payload and its verification details will appear here.</div>
        }
      </section>
    </div>
  `,
  styles: `
    .top { margin-top: 12px; display: block; }
    .wide { width: 100%; padding: 11px; }
    .message { background: var(--bg-0); border: 1px solid var(--line); border-radius: var(--radius); padding: 12px;
      white-space: pre-wrap; word-break: break-word; font-family: var(--font-mono); font-size: 13px; max-height: 360px; overflow: auto; }
    .top-inline { margin-top: 12px; }
  `,
})
export class Extract {
  private readonly api = inject(ApiService);
  protected readonly media: Media = (inject(ActivatedRoute).snapshot.data['media'] as Media) ?? 'image';
  protected readonly ui = MEDIA_UI[this.media];
  protected readonly algorithms = signal<AlgorithmInfo[]>([]);
  protected readonly stego = signal<File | null>(null);
  protected readonly algorithm = signal('');
  protected readonly profile = signal('auto');
  protected readonly password = signal('');
  protected readonly busy = signal(false);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly result = signal<ExtractResponse | null>(null);
  protected readonly hint = computed(() => (HINTS[this.problem()?.code ?? ''] ?? '').replace('{damage}', this.ui.damage));
  protected readonly downloadUrl = computed(() => {
    const f = this.result()?.file;
    return f ? this.api.downloadUrl(f.id) : '';
  });

  constructor() {
    this.api.algorithms().subscribe((r) => this.algorithms.set(r.algorithms.filter((a) => a.media === this.media)));
  }

  protected extract(): void {
    const s = this.stego();
    if (!s) return;
    const fd = new FormData();
    fd.append('stego', s);
    if (this.algorithm()) fd.append('algorithm', this.algorithm());
    fd.append('profile', this.profile());
    if (this.password()) fd.append('password', this.password());
    this.busy.set(true);
    this.problem.set(null);
    this.result.set(null);
    this.api.extract(fd, this.media).subscribe({
      next: (r) => { this.result.set(r); this.busy.set(false); },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }
}
