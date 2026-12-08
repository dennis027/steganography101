import { DecimalPipe } from '@angular/common';
import { copyText } from '../../core/clipboard';
import { Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { ApiService } from '../../core/api.service';
import { AuthService } from '../../core/auth.service';
import { Problem, TextEmbedResult, TextExtractResult } from '../../core/models';
import { toProblem } from '../../core/problem';
import { PasswordTools } from '../../shared/password-tools';
import { ProblemAlert } from '../../shared/problem-alert';

/** Zero-width characters used by text.zerowidth.v1 (and by most other tools of this kind). */
const ZW = /[​‌‍⁠﻿]/g;

export function countZeroWidth(s: string): number {
  return (s.match(ZW) ?? []).length;
}

@Component({
  selector: 'app-text-stego',
  imports: [DecimalPipe, RouterLink, ProblemAlert, PasswordTools],
  template: `
    <div class="panel-header"><div><h1>Text Steganography</h1>
      <div class="muted">Hide an encrypted message in ordinary text as invisible zero-width characters. The text reads
        and looks the same, but it survives copy and paste only where those characters are kept: many chat apps,
        e-mail clients and editors strip or normalise them.</div></div></div>

    <div class="seg" role="tablist" aria-label="Mode">
      @if (canEmbed()) {
        <button role="tab" [class.on]="mode() === 'embed'" [attr.aria-selected]="mode() === 'embed'" (click)="mode.set('embed')">Hide</button>
      }
      <button role="tab" [class.on]="mode() === 'extract'" [attr.aria-selected]="mode() === 'extract'" (click)="mode.set('extract')">Reveal</button>
    </div>

    @if (mode() === 'embed') {
      <div class="grid-2 top">
        <div class="panel stack">
          <label class="field">Cover text
            <textarea rows="6" [value]="cover()" (input)="cover.set($any($event.target).value)" data-testid="cover"
                      placeholder="The visible text, e.g. a short note or paragraph"></textarea></label>
          <label class="field">Secret message
            <textarea rows="4" [value]="message()" (input)="message.set($any($event.target).value)" data-testid="message"></textarea></label>
          <label class="field">Password (recommended)
            <input [type]="showPw() ? 'text' : 'password'" autocomplete="new-password" [value]="password()" (input)="password.set($any($event.target).value)" /></label>
          <app-password-tools [value]="password()" (generated)="password.set($event); showPw.set(true)" />
          @if (!password()) { <div class="alert warn small">Without a password the message is only hidden, not encrypted:
            anyone with an extractor can read it.</div> }
          <button class="btn primary" (click)="embed()" [disabled]="!cover().trim() || !message() || busy()" data-testid="hide">
            {{ busy() ? 'Hiding…' : 'Hide message' }}</button>
          @if (problem(); as p) { <app-problem [problem]="p" /> }
        </div>
        <div class="panel stack">
          @if (embedded(); as r) {
            <div class="panel-header"><div><h3>Stego text</h3>
              <div class="muted small">{{ r.visible_chars | number }} visible + {{ r.hidden_chars | number }} hidden characters ·
                {{ r.payload_bytes | number }} byte payload · {{ r.encrypted ? 'encrypted' : 'not encrypted' }}</div></div>
              <span class="badge ok">ready</span></div>
            <textarea rows="8" readonly [value]="r.stego_text" data-testid="stego-text"></textarea>
            <div class="row">
              <button class="btn primary" (click)="copy(r.stego_text)">{{ copied() ? 'Copied' : 'Copy to clipboard' }}</button>
              <button class="btn outline" (click)="download(r.stego_text)">Download .txt</button>
              <a class="small" [routerLink]="['/operations', r.operation_id]">Operation record</a>
            </div>
            @if (copyFailed()) {
              <div class="alert warn small" data-testid="copy-failed">This browser blocked clipboard access. Click in the
                text above, press Ctrl+A then Ctrl+C, or use Download .txt.</div>
            }
            <p class="muted small">Payload SHA-256 <span class="mono">{{ r.payload_sha256.slice(0, 16) }}…</span></p>
          } @else { <p class="muted empty">The result appears here. It looks identical to the cover text.</p> }
        </div>
      </div>
    } @else {
      <div class="grid-2 top">
        <div class="panel stack">
          <label class="field">Suspect text
            <textarea rows="8" [value]="suspect()" (input)="suspect.set($any($event.target).value)" data-testid="suspect"
                      placeholder="Paste text that may carry a hidden message"></textarea></label>
          <div class="muted small" data-testid="zw-count">{{ zwCount() | number }} zero-width character{{ zwCount() === 1 ? '' : 's' }} found</div>
          <label class="field">Password (if one was used)
            <input type="password" autocomplete="off" [value]="password()" (input)="password.set($any($event.target).value)" /></label>
          <button class="btn primary" (click)="extract()" [disabled]="!suspect() || busy()" data-testid="reveal">
            {{ busy() ? 'Revealing…' : 'Reveal message' }}</button>
          @if (problem(); as p) { <app-problem [problem]="p" /> }
        </div>
        <div class="panel stack">
          @if (extracted(); as r) {
            <div class="panel-header"><div><h3>Hidden message</h3>
              <div class="muted small">{{ r.payload_bytes | number }} bytes · {{ r.encrypted ? 'decrypted' : 'was not encrypted' }}</div></div>
              <span class="badge" [class]="r.integrity_verified ? 'ok' : 'warn'">{{ r.integrity_verified ? 'integrity verified' : 'unverified' }}</span></div>
            @if (r.is_text) { <pre class="msg" data-testid="revealed">{{ r.message }}</pre> }
            @else { <div class="alert info small">The payload is binary data, not text. It is not displayed or opened.</div> }
            <p class="muted small">Payload SHA-256 <span class="mono">{{ r.payload_sha256.slice(0, 16) }}…</span> ·
              <a [routerLink]="['/operations', r.operation_id]">Operation record</a></p>
          } @else {
            <p class="muted empty">Revealed messages appear here.
              @if (suspect() && zwCount() === 0) { <br />This text has no zero-width characters, so it carries no message of this kind. }</p>
          }
        </div>
      </div>
    }
  `,
  styles: `
    .top { margin-top: 14px; }
    .stack { display: flex; flex-direction: column; gap: 12px; }
    .empty { padding: 30px; text-align: center; }
    .msg { white-space: pre-wrap; word-break: break-word; background: var(--bg-2); border: 1px solid var(--line);
      border-radius: 8px; padding: 12px; margin: 0; font-family: var(--font-mono); font-size: 13px; }
    @media (max-width: 900px) { .grid-2 { grid-template-columns: 1fr; } }
  `,
})
export class TextStego {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthService);

  readonly canEmbed = computed(() => this.auth.hasRole('OPERATOR'));
  readonly mode = signal<'embed' | 'extract'>(this.auth.hasRole('OPERATOR') ? 'embed' : 'extract');
  readonly cover = signal('');
  readonly message = signal('');
  readonly password = signal('');
  readonly showPw = signal(false);
  readonly suspect = signal('');
  readonly zwCount = computed(() => countZeroWidth(this.suspect()));
  readonly busy = signal(false);
  readonly copied = signal(false);
  readonly copyFailed = signal(false);
  readonly problem = signal<Problem | null>(null);
  readonly embedded = signal<TextEmbedResult | null>(null);
  readonly extracted = signal<TextExtractResult | null>(null);

  embed(): void {
    this.busy.set(true);
    this.problem.set(null);
    this.copied.set(false);
    this.copyFailed.set(false);
    const body = { cover: this.cover(), message: this.message(), ...(this.password() ? { password: this.password() } : {}) };
    this.api.textEmbed(body).subscribe({
      next: (r) => { this.embedded.set(r); this.busy.set(false); },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }

  extract(): void {
    this.busy.set(true);
    this.problem.set(null);
    this.extracted.set(null);
    const body = { text: this.suspect(), ...(this.password() ? { password: this.password() } : {}) };
    this.api.textExtract(body).subscribe({
      next: (r) => { this.extracted.set(r); this.busy.set(false); },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }

  copy(text: string): void {
    this.copyFailed.set(false);
    void copyText(text).then((ok) => (ok ? this.copied.set(true) : this.copyFailed.set(true)));
  }

  download(text: string): void {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'message.txt';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
