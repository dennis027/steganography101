import { DecimalPipe } from '@angular/common';
import { Component, OnDestroy, computed, effect, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Subscription, debounceTime, Subject, switchMap, catchError, of } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { AlgorithmInfo, CapacityReport, EmbedPreset, EmbedResponse, Problem } from '../../core/models';
import { problemMessages, toProblem } from '../../core/problem';
import { CapacityMeter } from '../../shared/capacity-meter';
import { CompareSlider } from '../../shared/compare-slider';
import { PasswordTools } from '../../shared/password-tools';
import { Dropzone } from '../../shared/dropzone';
import { ProblemAlert } from '../../shared/problem-alert';
import { bytes } from '../../shared/format';
import { groupAlgorithms } from './algorithm-groups';
import { MEDIA_UI, Media } from '../../shared/media-ui';
import { Waveform } from '../../shared/waveform';
import { ParsedWav, parseWav } from '../../shared/wav';

type Mode = 'text' | 'file';

@Component({
  selector: 'app-embed',
  imports: [FormsModule, DecimalPipe, RouterLink, Dropzone, CapacityMeter, CompareSlider, ProblemAlert, Waveform, PasswordTools],
  template: `
    <div class="panel-header">
      <div><h1>{{ ui.title }}</h1>
        <div class="muted">{{ ui.description }}</div></div>
    </div>

    <div class="grid-2">
      <section class="stack">
        <div class="panel">
          <h3>1 · Cover {{ ui.noun }}</h3>
          <app-dropzone [label]="ui.coverLabel" [hint]="ui.coverHint"
                        [accept]="ui.accept" [maxBytes]="ui.maxBytes" (fileChange)="setCover($event)" />
          @if (coverUrl()) {
            @if (media === 'video') {
              @if (coverInfo(); as v) {
                <dl class="kv top" data-testid="video-info">
                  <dt>Frames</dt><dd>{{ v['frames'] | number }} × {{ v['width'] }}×{{ v['height'] }} at {{ v['fps'] }} fps ({{ v['duration_s'] }} s)</dd>
                  <dt>Source</dt><dd>{{ v['source_codec'] }} in {{ v['source_container'] }}{{ v['audio']?.length ? ' · audio ' + v['audio'].join(', ') : ' · no audio' }}</dd>
                </dl>
              }
              <p class="muted small">No preview: browsers cannot play lossless FFV1. The details come from the server's probe.</p>
            } @else if (media === 'audio') {
              <audio class="player" controls [src]="coverUrl()" aria-label="Cover audio"></audio>
              @if (coverWav(); as w) { <app-waveform [wav]="w" /> }
              @if (wavError()) { <p class="muted small">Waveform preview unavailable: {{ wavError() }}</p> }
            } @else {
              <img class="preview" [src]="coverUrl()" alt="Cover preview" />
            }
          }
        </div>

        <div class="panel">
          <h3>2 · Payload</h3>
          <div class="seg" role="group" aria-label="Payload type">
            <button type="button" [class.on]="mode() === 'text'" (click)="mode.set('text')">Text message</button>
            <button type="button" [class.on]="mode() === 'file'" (click)="mode.set('file')">File</button>
          </div>
          @if (mode() === 'text') {
            <label class="field top">Message
              <textarea [ngModel]="text()" (ngModelChange)="text.set($event)" name="text"
                        placeholder="Type the message to hide"></textarea></label>
            <div class="muted small">{{ payloadSize() | number }} bytes (UTF-8)</div>
          } @else {
            <div class="top"><app-dropzone label="Drop the file to hide" hint="PDF, ZIP, images, documents · executables are refused"
                          [maxBytes]="16 * 1048576" (fileChange)="payloadFile.set($event)" /></div>
          }
        </div>

        <div class="panel">
          <div class="panel-header"><h3>3 · Protection</h3>
            <div class="row presets">
              <select aria-label="Apply a saved preset" [value]="''" (change)="applyPreset($any($event.target).value); $any($event.target).value = ''"
                      data-testid="preset-select">
                <option value="">{{ presets().length ? 'Apply preset…' : 'No saved presets' }}</option>
                @for (p of presets(); track p.id) { <option [value]="p.id">{{ p.name }}</option> }
              </select>
              @if (savingPreset()) {
                <input type="text" [value]="presetName()" (input)="presetName.set($any($event.target).value)" maxlength="60"
                       placeholder="Preset name" aria-label="Preset name" (keydown.enter)="$event.preventDefault(); savePreset()" />
                <button type="button" class="btn sm" (click)="savePreset()" [disabled]="!presetName().trim()">Save</button>
                <button type="button" class="btn ghost sm" (click)="savingPreset.set(false)">Cancel</button>
              } @else {
                <button type="button" class="btn ghost sm" (click)="savingPreset.set(true)" data-testid="preset-save">Save as preset</button>
                @if (activePreset(); as ap) {
                  <button type="button" class="btn ghost sm" (click)="deletePreset(ap)" [attr.aria-label]="'Delete preset ' + ap.name">Delete “{{ ap.name }}”</button>
                }
              }
            </div>
          </div>
          @if (presetNote()) { <div class="muted small" role="status">{{ presetNote() }}</div> }
          <div class="grid-2">
            <label class="field">Algorithm
              <select [ngModel]="algorithm()" (ngModelChange)="algorithm.set($event)" name="algorithm">
                @for (g of algorithmGroups(); track g.label) {
                  <optgroup [label]="g.label">
                    @for (a of g.items; track a.id) {
                      <option [value]="a.id" [disabled]="a.status !== 'available'">{{ a.name }}{{ a.status !== 'available' ? ' (planned)' : a.requires_password ? ' · password' : '' }}</option>
                    }
                  </optgroup>
                }
              </select></label>
            <label class="field">Profile
              <select [ngModel]="profile()" (ngModelChange)="profile.set($event)" name="profile">
                <option value="marked">Marked (identifiable header)</option>
                <option value="stealth">Stealth (no visible structure, password required)</option>
              </select></label>
          </div>
          @if (selectedAlgo(); as a) {
            <p class="muted small">{{ a.summary }}
              <a routerLink="/stego/compare">Compare algorithms →</a></p>
            @if (a.requires_password) {
              <p class="small row"><span class="badge info">Keyed</span>
                <span class="muted">Embedding positions are derived from the password, so encryption is required.</span></p>
            }
          }
          <label class="check"><input type="checkbox" [ngModel]="encrypt()" (ngModelChange)="encrypt.set($event)"
                 name="encrypt" [disabled]="encryptLocked()" /> Encrypt with AES-256-GCM (Argon2id key derivation)</label>
          @if (encrypt() || profile() === 'stealth') {
            <div class="grid-2 top">
              <label class="field">Password
                <input [type]="showPw() ? 'text' : 'password'" [ngModel]="password()" (ngModelChange)="password.set($event)" name="pw"
                       autocomplete="new-password" /></label>
              <label class="field">Confirm password
                <input [type]="showPw() ? 'text' : 'password'" [ngModel]="confirm()" (ngModelChange)="confirm.set($event)" name="pw2"
                       autocomplete="new-password" /></label>
            </div>
            <div class="top"><app-password-tools [value]="password()"
                 (generated)="password.set($event); confirm.set($event); showPw.set(true)" /></div>
            <div class="row small top">
              @if (confirm() && confirm() !== password()) { <span class="badge danger">Passwords differ</span> }
              <span class="muted">The password is never stored. Without it, the payload cannot be recovered.</span>
            </div>
          }
          <label class="check top"><input type="checkbox" [ngModel]="compress()" (ngModelChange)="compress.set($event)"
                 name="compress" /> Compress payload when it reduces size</label>
          <label class="field top">Error correction (Reed–Solomon)
            <select [ngModel]="ecc()" (ngModelChange)="ecc.set($event)" name="ecc" [disabled]="eccLocked()">
              <option value="none">None (container v1)</option>
              <option value="low">Low: 16 parity bytes per 255</option>
              <option value="medium">Medium: 32 parity bytes per 255</option>
              <option value="high">High: 64 parity bytes per 255</option>
            </select></label>
          <p class="muted small">
            @if (eccLocked()) { Not available with keyed algorithms or the stealth profile. }
            @else { Adds a triple-copied, RS-protected header and corrects damaged bytes. It helps only when the
              algorithm itself survives the processing: see the <a routerLink="/stego/robustness">robustness matrix</a>. }
          </p>
        </div>
      </section>

      <section class="stack">
        <div class="panel">
          <div class="panel-header"><h3>Capacity</h3>
            @if (capacityBusy()) { <span class="muted small">calculating…</span> }</div>
          <app-capacity-meter [report]="capacity()" />
          @if (compress()) { <p class="muted small">Capacity is shown for the uncompressed size; compressible payloads may use less.</p> }
          <app-problem [problem]="capacityProblem()" />
        </div>

        <div class="panel">
          <button class="btn primary wide" (click)="embed()" [disabled]="!canEmbed() || busy()">
            {{ busy() ? 'Embedding…' : 'Embed payload' }}</button>
          <app-problem [problem]="problem()" />
        </div>

        @if (result(); as r) {
          <div class="panel">
            <div class="panel-header"><h2>Stego {{ ui.noun }} created</h2>
              <span class="badge ok">Success</span></div>
            @if (media === 'audio') {
            <div class="grid-4 stats">
              <div class="stat"><div class="label">SNR</div><div class="value">{{ r.quality.snr_db === null ? '∞' : (r.quality.snr_db | number:'1.1-1') }}</div><div class="sub">dB, signal / embedding noise</div></div>
              <div class="stat"><div class="label">PSNR</div><div class="value">{{ r.quality.psnr_db === null ? '∞' : (r.quality.psnr_db | number:'1.1-1') }}</div><div class="sub">dB re full scale</div></div>
              <div class="stat"><div class="label">Changed samples</div><div class="value">{{ r.quality.changed_values | number }}</div><div class="sub">of {{ r.quality.total_values | number }}</div></div>
              <div class="stat"><div class="label">Max change</div><div class="value">±{{ r.quality.max_abs_change }}</div><div class="sub">LSB steps</div></div>
            </div>
            } @else if (media === 'video') {
            <div class="grid-4 stats">
              <div class="stat"><div class="label">PSNR</div><div class="value">{{ r.quality.psnr_db === null ? '∞' : (r.quality.psnr_db | number:'1.1-2') }}</div><div class="sub">dB, all frames</div></div>
              <div class="stat"><div class="label">Frames changed</div><div class="value">{{ vq(r)['frames_changed'] | number }}</div><div class="sub">of {{ vq(r)['frames_total'] | number }}</div></div>
              <div class="stat"><div class="label">Changed values</div><div class="value">{{ r.quality.changed_values | number }}</div><div class="sub">of {{ r.quality.total_values | number }}</div></div>
              <div class="stat"><div class="label">Max change</div><div class="value">±{{ r.quality.max_abs_change }}</div><div class="sub">grey levels</div></div>
            </div>
            } @else {
            <div class="grid-4 stats">
              <div class="stat"><div class="label">PSNR</div><div class="value">{{ r.quality.psnr_db === null ? '∞' : (r.quality.psnr_db | number:'1.1-2') }}</div><div class="sub">dB</div></div>
              <div class="stat"><div class="label">SSIM</div><div class="value">{{ r.quality.ssim | number:'1.4-4' }}</div><div class="sub">1.0 = identical</div></div>
              <div class="stat"><div class="label">Changed values</div><div class="value">{{ r.quality.changed_values | number }}</div><div class="sub">of {{ r.quality.total_values | number }}</div></div>
              <div class="stat"><div class="label">Max change</div><div class="value">±{{ r.quality.max_abs_change }}</div><div class="sub">grey levels</div></div>
            </div>
            }
            <dl class="kv top">
              <dt>Operation</dt><dd><a [routerLink]="['/operations', r.operation_id]">{{ r.operation_id }}</a></dd>
              <dt>Algorithm</dt><dd>{{ r.algorithm }} · {{ r.profile }}</dd>
              <dt>Protection</dt><dd>{{ r.encrypted ? 'AES-256-GCM + Argon2id' : 'None (plaintext)' }}{{ r.compressed ? ' · zlib' : '' }}</dd>
              <dt>Error correction</dt><dd>{{ r.ecc_nsym ? 'Reed–Solomon, ' + r.ecc_nsym + ' parity bytes per codeword (container v2)' : 'None' }}</dd>
              <dt>Payload</dt><dd>{{ fmt(r.payload_bytes) }} · {{ r.payload_type }}</dd>
              <dt>Payload SHA-256</dt><dd class="hash">{{ r.payload_sha256 }}</dd>
              <dt>Cover SHA-256</dt><dd class="hash">{{ r.cover_file.sha256 }}</dd>
              <dt>Stego SHA-256</dt><dd class="hash">{{ r.stego_file.sha256 }}</dd>
              <dt>Frame</dt><dd>{{ r.frame_bytes | number }} bytes embedded · {{ r.capacity.embedding_rate_bpc | number:'1.0-4' }} bpc</dd>
            </dl>
            @if (!r.encrypted) { <div class="alert warn small top">The payload is not encrypted. Anyone who extracts it can read it.</div> }
            <div class="row top">
              <a class="btn primary" [href]="downloadUrl()" download>Download stego {{ ui.output }}</a>
              <a class="btn" [routerLink]="ui.extractRoute">Test extraction</a>
            </div>
          </div>
          @if (media === 'audio' && stegoUrl()) {
            <div class="panel"><h3>Listen and compare</h3>
              <div class="grid-2">
                <label class="field">Cover<audio class="player" controls [src]="coverUrl()"></audio></label>
                <label class="field">Stego<audio class="player" controls [src]="stegoUrl()"></audio></label>
              </div>
              @if (coverWav() && stegoWav()) { <app-waveform [wav]="coverWav()" [compareTo]="stegoWav()" /> }
              <p class="muted small">Each changed sample moved by one quantisation step (about −98 dBFS for 16-bit audio).
                The strip shows where changes are: sequential embedding fills the start; keyed embedding spreads them out.</p>
            </div>
          }
          @if (media === 'image' && coverUrl() && stegoUrl()) {
            <div class="panel"><h3>Visual comparison</h3>
              <app-compare-slider [before]="coverUrl()!" [after]="stegoUrl()!" />
              <p class="muted small">Each channel value changed by at most ±{{ r.quality.max_abs_change }} grey level(s). Zoom to inspect pixels.</p>
            </div>
          }
        }
      </section>
    </div>
  `,
  styles: `
    .presets { gap: 8px; } .presets select { width: auto; min-width: 170px; } .presets input { width: 160px; }
    .sm { padding: 5px 10px; font-size: 12.5px; }
    .player { width: 100%; margin: 12px 0 8px; display: block; }
    .preview { margin-top: 12px; max-width: 100%; max-height: 260px; border-radius: var(--radius); border: 1px solid var(--line); }
    .top { margin-top: 12px; display: block; }
    .row.top { display: flex; }
    .wide { width: 100%; padding: 12px; font-size: 15px; }
    .stats .value { font-size: 18px; }
  `,
})
export class Embed implements OnDestroy {
  private readonly api = inject(ApiService);
  protected readonly media: Media = (inject(ActivatedRoute).snapshot.data['media'] as Media) ?? 'image';
  protected readonly ui = MEDIA_UI[this.media];

  protected readonly algorithms = signal<AlgorithmInfo[]>([]);
  protected readonly algorithm = signal(this.ui.defaultAlgorithm);
  protected readonly coverWav = signal<ParsedWav | null>(null);
  protected readonly stegoWav = signal<ParsedWav | null>(null);
  protected readonly wavError = signal('');
  protected readonly cover = signal<File | null>(null);
  protected readonly coverUrl = signal<string | null>(null);
  protected readonly mode = signal<Mode>('text');
  protected readonly text = signal('');
  protected readonly payloadFile = signal<File | null>(null);
  protected readonly encrypt = signal(true);
  protected readonly password = signal('');
  protected readonly showPw = signal(false);
  protected readonly confirm = signal('');
  protected readonly profile = signal<'marked' | 'stealth'>('marked');
  protected readonly compress = signal(true);
  protected readonly ecc = signal<'none' | 'low' | 'medium' | 'high'>('none');
  protected readonly presets = signal<EmbedPreset[]>([]);
  protected readonly activePreset = signal<EmbedPreset | null>(null);
  protected readonly savingPreset = signal(false);
  protected readonly presetName = signal('');
  protected readonly presetNote = signal('');

  protected readonly capacity = signal<CapacityReport | null>(null);
  /** Server-probed cover properties (video has no in-browser preview). */
  protected readonly coverInfo = signal<Record<string, any> | null>(null);
  protected readonly capacityBusy = signal(false);
  protected readonly capacityProblem = signal<Problem | null>(null);
  protected readonly busy = signal(false);
  protected readonly problem = signal<Problem | null>(null);
  protected readonly result = signal<EmbedResponse | null>(null);
  protected readonly stegoUrl = signal<string | null>(null);

  protected readonly selectedAlgo = computed(() => this.algorithms().find((a) => a.id === this.algorithm()));
  protected readonly algorithmGroups = computed(() => groupAlgorithms(this.algorithms()));
  protected readonly encryptLocked = computed(() =>
    this.profile() === 'stealth' || !!this.selectedAlgo()?.requires_password);
  protected readonly payloadSize = computed(() =>
    this.mode() === 'text' ? new TextEncoder().encode(this.text()).length : (this.payloadFile()?.size ?? 0));
  protected readonly eccLocked = computed(() => this.profile() === 'stealth' || !!this.selectedAlgo()?.requires_password);
  protected readonly needsPassword = computed(() => this.encrypt() || this.profile() === 'stealth');
  protected readonly canEmbed = computed(() => {
    if (!this.cover()) return false;
    if (this.mode() === 'file' && !this.payloadFile()) return false;
    if (this.needsPassword() && (!this.password() || this.password() !== this.confirm())) return false;
    return this.capacity()?.fits !== false;
  });
  protected readonly downloadUrl = computed(() => {
    const r = this.result();
    return r ? this.api.downloadUrl(r.stego_file.id) : '';
  });
  protected readonly fmt = bytes;
  /** Video quality carries frame counts that the image quality type does not declare. */
  protected vq(r: EmbedResponse): Record<string, number> {
    return r.quality as unknown as Record<string, number>;
  }

  private readonly capacityTrigger = new Subject<void>();
  private readonly sub: Subscription;

  constructor() {
    this.loadPresets();
    this.api.algorithms().subscribe({
      next: (r) => this.algorithms.set(r.algorithms.filter((a) => a.media === this.media)),
    });
    this.sub = this.capacityTrigger.pipe(
      debounceTime(250),
      switchMap(() => {
        const cover = this.cover();
        if (!cover) return of(null);
        const fd = new FormData();
        fd.append('cover', cover);
        fd.append('algorithm', this.algorithm());
        fd.append('payload_bytes', String(this.payloadSize()));
        fd.append('payload_kind', this.mode());
        if (this.mode() === 'file' && this.payloadFile()) fd.append('payload_filename', this.payloadFile()!.name);
        fd.append('encrypted', String(this.needsPassword()));
        fd.append('profile', this.profile());
        fd.append('ecc', this.eccLocked() ? 'none' : this.ecc());
        this.capacityBusy.set(true);
        return this.api.capacity(fd, this.media).pipe(catchError((e) => {
          this.capacityProblem.set(toProblem(e));
          return of(null);
        }));
      }),
    ).subscribe((r) => {
      this.capacityBusy.set(false);
      if (r) { this.capacityProblem.set(null); this.capacity.set(r.capacity); this.coverInfo.set(r.image ?? null); }
    });
    effect(() => {
      this.cover(); this.algorithm(); this.payloadSize(); this.needsPassword(); this.profile(); this.mode(); this.payloadFile();
      this.ecc();
      this.capacityTrigger.next();
    });
    effect(() => { if (this.encryptLocked()) this.encrypt.set(true); });
  }

  protected setCover(f: File | null): void {
    this.revoke(this.coverUrl());
    this.cover.set(f);
    this.coverUrl.set(f ? URL.createObjectURL(f) : null);
    if (!f) { this.capacity.set(null); this.coverInfo.set(null); }
    this.coverWav.set(null);
    this.wavError.set('');
    if (f && this.media === 'audio') {
      f.arrayBuffer().then((b) => this.coverWav.set(parseWav(b))).catch((e: Error) => this.wavError.set(e.message));
    }
  }

  protected embed(): void {
    const cover = this.cover();
    if (!cover) return;
    const fd = new FormData();
    fd.append('cover', cover);
    fd.append('algorithm', this.algorithm());
    fd.append('profile', this.profile());
    fd.append('compress', String(this.compress()));
    fd.append('ecc', this.eccLocked() ? 'none' : this.ecc());
    if (this.mode() === 'text') fd.append('text', this.text());
    else if (this.payloadFile()) fd.append('payload_file', this.payloadFile()!);
    if (this.needsPassword()) fd.append('password', this.password());
    this.busy.set(true);
    this.problem.set(null);
    this.result.set(null);
    this.revoke(this.stegoUrl());
    this.stegoUrl.set(null);
    this.stegoWav.set(null);
    this.api.embed(fd, this.media).subscribe({
      next: (r) => {
        this.result.set(r);
        this.busy.set(false);
        this.password.set('');
        this.confirm.set('');
        this.api.fileBlob(r.stego_file.id).subscribe((b) => {
          this.stegoUrl.set(URL.createObjectURL(b));
          if (this.media === 'audio') b.arrayBuffer().then((buf) => this.stegoWav.set(parseWav(buf))).catch(() => undefined);
        });
      },
      error: (e) => { this.problem.set(toProblem(e)); this.busy.set(false); },
    });
  }

  private revoke(url: string | null): void {
    if (url) URL.revokeObjectURL(url);
  }

  private loadPresets(): void {
    this.api.presets(this.media).subscribe({ next: (r) => this.presets.set(r.results), error: () => this.presets.set([]) });
  }

  protected applyPreset(id: string): void {
    const p = this.presets().find((x) => x.id === id);
    if (!p) return;
    this.algorithm.set(p.algorithm_id);
    this.profile.set(p.profile);
    this.encrypt.set(p.encrypt);
    this.compress.set(p.compress);
    this.ecc.set(p.ecc);
    this.activePreset.set(p);
    this.presetNote.set(`Applied “${p.name}”. Passwords are never saved in presets.`);
    this.capacityTrigger.next();
  }

  protected savePreset(): void {
    const name = this.presetName().trim();
    this.api.savePreset({ name, media: this.media as EmbedPreset['media'], algorithm_id: this.algorithm(),
      profile: this.profile(), encrypt: this.encrypt(), compress: this.compress(), ecc: this.ecc() }).subscribe({
      next: (p) => {
        this.savingPreset.set(false);
        this.presetName.set('');
        this.activePreset.set(p);
        this.presetNote.set(`Saved preset “${p.name}”.`);
        this.loadPresets();
      },
      error: (e) => this.presetNote.set(problemMessages(toProblem(e)).join(' ') || toProblem(e).title),
    });
  }

  protected deletePreset(p: EmbedPreset): void {
    this.api.deletePreset(p.id).subscribe(() => {
      this.activePreset.set(null);
      this.presetNote.set(`Deleted preset “${p.name}”.`);
      this.loadPresets();
    });
  }

  ngOnDestroy(): void {
    this.sub.unsubscribe();
    this.revoke(this.coverUrl());
    this.revoke(this.stegoUrl());
  }
}
