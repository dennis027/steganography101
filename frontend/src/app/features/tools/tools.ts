import { copyText } from '../../core/clipboard';
import { DecimalPipe, KeyValuePipe } from '@angular/common';
import { Component, inject, signal } from '@angular/core';
import { ApiService } from '../../core/api.service';
import {
  BitPlaneResult, DiffResult, ElaResult, HiddenFinding, HiddenResult, JpegResult, MetadataResult, Problem, ProfileResult,
  SpectrumResult } from '../../core/models';
import { blobProblem, toProblem } from '../../core/problem';
import { filenameFrom, saveBlob } from '../../shared/download';
import { Dropzone } from '../../shared/dropzone';
import { bytes } from '../../shared/format';
import { FileHashes, hashBytes } from '../../shared/hash';
import { ProblemAlert } from '../../shared/problem-alert';
import { JpegResultView, ProfileResultView, SpectrumResultView } from './inspect-results';

export type ToolTab = 'metadata' | 'scrub' | 'ela' | 'bitplane' | 'hidden' | 'profile' | 'jpeg' | 'spectrum' | 'diff' | 'hashes';

export const TOOL_TABS: { id: ToolTab; label: string; blurb: string }[] = [
  { id: 'metadata', label: 'Metadata', blurb: 'EXIF, GPS, text chunks and XMP, with privacy findings.' },
  { id: 'scrub', label: 'Scrub', blurb: 'Remove metadata losslessly: PNG/JPEG are rewritten at the byte level, pixels untouched.' },
  { id: 'ela', label: 'ELA', blurb: 'Error level analysis: regions that recompress differently from their surroundings stand out.' },
  { id: 'bitplane', label: 'Bit planes', blurb: 'Render one bit of one channel. LSB embedding often shows as noise or a band in bit 0.' },
  { id: 'hidden', label: 'Hidden data', blurb: 'Find bytes appended after the end marker and embedded file signatures; carve them out.' },
  { id: 'profile', label: 'File profile', blurb: 'Real file type from its content, extension mismatch, entropy map and printable strings. Any file.' },
  { id: 'jpeg', label: 'JPEG', blurb: 'Quantization tables, estimated quality, chroma subsampling and segments: clues to which software last saved it.' },
  { id: 'spectrum', label: 'Spectrogram', blurb: 'Frequency content of a WAV file over time. Images, tones and carriers hidden in audio show up here.' },
  { id: 'diff', label: 'Diff', blurb: 'Pixel-exact difference of two same-sized images, amplified so tiny changes are visible.' },
  { id: 'hashes', label: 'Hashes', blurb: 'MD5, SHA-1, SHA-256 and SHA-512 computed in your browser. The file is not uploaded.' },
];

const FINDING_CLS: Record<string, string> = { high: 'danger', medium: 'warn', info: 'info', ok: 'ok' };


@Component({
  selector: 'app-tools',
  imports: [DecimalPipe, KeyValuePipe, Dropzone, ProblemAlert, ProfileResultView, JpegResultView, SpectrumResultView],
  template: `
    <div class="panel-header"><div><h1>Forensic Tools</h1>
      <div class="muted">Quick, single-file checks for images, audio and any other file. Each result is an indication to review, not proof.
        Uploads are analysed in memory, never stored, and every use is audited by file hash.</div></div></div>

    <div class="seg tabs" role="tablist" aria-label="Tool">
      @for (t of tabs; track t.id) {
        <button role="tab" [class.on]="tab() === t.id" [attr.aria-selected]="tab() === t.id"
                (click)="select(t.id)">{{ t.label }}</button>
      }
    </div>
    <p class="muted small">{{ blurb() }}</p>

    <div class="grid-side">
      <section class="stack">
        <div class="panel">
          @if (tab() === 'diff') {
            <h3>Image A</h3>
            <app-dropzone label="Drop the original" accept="image/*" [maxBytes]="maxBytes" (fileChange)="fileA.set($event)" />
            <h3 class="top">Image B</h3>
            <app-dropzone label="Drop the suspect copy" accept="image/*" [maxBytes]="maxBytes" (fileChange)="fileB.set($event)" />
          } @else {
            <h3>{{ inputLabel() }}</h3>
            <app-dropzone [label]="'Drop ' + (inputLabel() === 'Image' ? 'an image' : inputLabel() === 'Audio' ? 'a WAV file' : 'any file')"
                          [accept]="acceptFor()"
                          [maxBytes]="tab() === 'hashes' ? null : tab() === 'spectrum' ? maxAudioBytes : maxBytes" (fileChange)="pick($event)" />
          }
          @if (tab() === 'ela') {
            <label class="field top">Resave quality ({{ quality() }})
              <input type="range" min="50" max="99" [value]="quality()" (input)="quality.set(+$any($event.target).value)" /></label>
          }
          @if (tab() === 'spectrum') {
            <label class="field top">Frequency resolution
              <select [value]="fftSize()" (change)="fftSize.set(+$any($event.target).value)" aria-label="FFT size">
                @for (n of [256, 512, 1024, 2048]; track n) { <option [value]="n">FFT {{ n }}{{ n === 1024 ? ' (default)' : '' }}</option> }
              </select></label>
          }
          @if (tab() === 'bitplane') {
            <div class="row top">
              <label class="field">Channel
                <select [value]="channel()" (change)="channel.set($any($event.target).value)" aria-label="Channel">
                  @for (c of channels(); track c) { <option [value]="c">{{ c }}</option> }
                </select></label>
              <label class="field">Bit
                <select [value]="bit()" (change)="bit.set(+$any($event.target).value)" aria-label="Bit">
                  @for (b of [0,1,2,3,4,5,6,7]; track b) { <option [value]="b">{{ b }}{{ b === 0 ? ' (LSB)' : b === 7 ? ' (MSB)' : '' }}</option> }
                </select></label>
            </div>
          }
          <button class="btn primary wide" (click)="run()" [disabled]="!ready() || busy()" data-testid="run-tool">
            {{ busy() ? 'Working…' : actionLabel() }}</button>
          @if (problem(); as p) { <div class="top"><app-problem [problem]="p" /></div> }
        </div>
      </section>

      <section class="stack" data-testid="tool-result">
        @switch (tab()) {
          @case ('metadata') {
            @if (meta(); as m) {
              <div class="panel">
                <div class="panel-header"><div><h2>{{ m.format }} · {{ m.width }}×{{ m.height }}</h2>
                  <div class="muted small">{{ m.mode }} · ICC {{ m.icc_profile ? 'yes' : 'no' }} · XMP {{ m.xmp ? 'yes' : 'no' }}</div></div></div>
                @for (f of m.findings; track f.text) {
                  <div class="alert small finding" [class]="findingCls(f.level)">{{ f.text }}</div>
                }
                @if (m.location; as loc) {
                  <p class="top">Location: <span class="mono">{{ loc.latitude | number:'1.5-5' }}, {{ loc.longitude | number:'1.5-5' }}</span>
                    · <a [href]="'https://www.openstreetmap.org/?mlat=' + loc.latitude + '&mlon=' + loc.longitude + '#map=15/' + loc.latitude + '/' + loc.longitude"
                         target="_blank" rel="noopener noreferrer">Open map</a></p>
                }
              </div>
              @for (sec of [['EXIF', m.exif], ['GPS', m.gps], ['Text chunks', m.text]]; track sec[0]) {
                @if (count(sec[1]) > 0) {
                  <div class="panel"><h3>{{ sec[0] }} ({{ count(sec[1]) }})</h3>
                    <div class="scroll"><table class="data"><tbody>
                      @for (kv of $any(sec[1]) | keyvalue; track kv.key) {
                        <tr><td>{{ kv.key }}</td><td class="mono wrap">{{ show(kv.value) }}</td></tr>
                      }
                    </tbody></table></div></div>
                }
              }
            } @else { <div class="panel empty muted">Choose an image and run the inspector.</div> }
          }
          @case ('scrub') {
            @if (scrubbed(); as s) {
              <div class="panel">
                <h2>Scrubbed copy downloaded</h2>
                <p class="muted small">{{ s.name }} · {{ bytes(s.size) }} (was {{ bytes(s.before) }})</p>
                @if (s.removed.length) {
                  <h3>Removed</h3><ul>@for (r of s.removed; track r) { <li>{{ r }}</li> }</ul>
                } @else { <div class="alert ok small">Nothing to remove: no metadata was present.</div> }
                <button class="btn outline" (click)="save(s.blob, s.name)">Download again</button>
              </div>
            } @else { <div class="panel empty muted">Scrubbing keeps pixels and colour profile, and removes EXIF, GPS, XMP, comments and trailing data.</div> }
          }
          @case ('ela') {
            @if (ela(); as e) {
              <div class="panel">
                <div class="row stats">
                  <span>Max error <strong>{{ e.max_error }}</strong></span>
                  <span>Mean <strong>{{ e.mean_error }}</strong></span>
                  <span>Amplified ×<strong>{{ e.scale }}</strong></span>
                  <span>Quality <strong>{{ e.quality }}</strong></span>
                </div>
                @for (n of e.notes; track n) { <div class="alert warn small">{{ n }}</div> }
                <img class="result" [src]="e.image" alt="Error level analysis map" />
                <p class="muted small">Bright regions recompress with more error. Uniform brightness is normal; a
                  bright patch with sharp edges on a darker background is worth a closer look. Text and high-contrast
                  edges are naturally bright.</p>
              </div>
            } @else { <div class="panel empty muted">ELA works best on JPEG photographs.</div> }
          }
          @case ('bitplane') {
            @if (plane(); as p) {
              <div class="panel">
                <div class="row stats">
                  <span>Channel <strong>{{ p.channel }}</strong></span><span>Bit <strong>{{ p.bit }}</strong></span>
                  <span>Ones <strong>{{ p.ones_ratio * 100 | number:'1.1-1' }} %</strong></span>
                  <span>{{ p.width }}×{{ p.height }}</span>
                </div>
                <img class="result pixelated" [src]="p.image" [attr.alt]="'Bit plane ' + p.bit + ' of channel ' + p.channel" />
                <p class="muted small">Natural images show structure in high bits and fine noise in bit 0. A sharp
                  boundary between noise and structure in bit 0, or a ones ratio pinned at 50 %, suggests embedding.</p>
              </div>
            } @else { <div class="panel empty muted">Pick a channel and bit, then render.</div> }
          }
          @case ('hidden') {
            @if (hidden(); as h) {
              <div class="panel">
                <div class="panel-header"><div><h2>{{ h.verdict }}</h2>
                  <div class="muted small">{{ h.format ?? 'Unknown format' }} · {{ bytes(h.size) }}
                    @if (h.structural_end !== null) { · structure ends at <span class="mono">0x{{ hex(h.structural_end) }}</span> }</div></div>
                  <span class="badge" [class]="h.findings.length ? (trailing(h) ? 'danger' : 'warn') : 'ok'">
                    {{ h.findings.length }} finding{{ h.findings.length === 1 ? '' : 's' }}</span></div>
                @if (h.findings.length) {
                  <div class="scroll"><table class="data">
                    <thead><tr><th>Offset</th><th>Length</th><th>What</th><th>Where</th><th></th></tr></thead>
                    <tbody>
                      @for (f of h.findings; track f.offset + f.kind) {
                        <tr>
                          <td class="mono">0x{{ hex(f.offset) }}</td><td class="mono">{{ f.length | number }}</td>
                          <td>{{ f.label }}@if (f.note) { <div class="muted small">{{ f.note }}</div> }</td>
                          <td><span class="badge" [class]="f.where === 'trailing' ? 'danger' : 'info'">{{ f.where }}</span></td>
                          <td><button class="btn outline sm" (click)="carve(f)" [disabled]="busy()">Carve</button></td>
                        </tr>
                      }
                    </tbody></table></div>
                  <p class="muted small">Carved bytes download as inert binary. They are never opened or executed here;
                    inspect them in an isolated environment.</p>
                }
              </div>
            } @else { <div class="panel empty muted">Accepts any file; image formats get structural end-of-file checks.</div> }
          }
          @case ('profile') {
            @if (profile(); as p) { <app-profile-result [result]="p" /> }
            @else { <div class="panel empty muted">Accepts any file up to 40 MB. Nothing is opened or executed.</div> }
          }
          @case ('jpeg') {
            @if (jpegInfo(); as j) { <app-jpeg-result [result]="j" /> }
            @else { <div class="panel empty muted">Reads the JPEG's marker structure only; pixels are not decoded.</div> }
          }
          @case ('spectrum') {
            @if (spectrum(); as s) { <app-spectrum-result [result]="s" /> }
            @else { <div class="panel empty muted">PCM WAV, up to 10 minutes. The channels are mixed to mono.</div> }
          }
          @case ('diff') {
            @if (diff(); as d) {
              <div class="panel">
                <div class="panel-header"><div><h2>{{ d.identical ? 'Pixel-identical' : (d.changed_pixels | number) + ' pixels differ' }}</h2>
                  <div class="muted small">{{ d.width }}×{{ d.height }} · {{ d.changed_ratio * 100 | number:'1.2-4' }} % changed ·
                    max Δ {{ d.max_diff }} · PSNR {{ d.psnr_db === null ? '∞' : d.psnr_db + ' dB' }}</div></div>
                  <span class="badge" [class]="d.identical ? 'ok' : 'warn'">{{ d.identical ? 'identical' : 'changed' }}</span></div>
                <div class="grid-2">
                  <figure><img class="result pixelated" [src]="d.image" alt="Amplified difference" />
                    <figcaption class="muted small">Difference ×{{ d.gain }}</figcaption></figure>
                  <figure><img class="result pixelated" [src]="d.mask" alt="Changed-pixel mask" />
                    <figcaption class="muted small">Every changed pixel</figcaption></figure>
                </div>
              </div>
            } @else { <div class="panel empty muted">Both images must have the same size and channels.</div> }
          }
          @case ('hashes') {
            @if (hashes(); as h) {
              <div class="panel">
                <h2>{{ hashName() }}</h2>
                <p class="muted small">{{ bytes(hashSize()) }} · computed locally, nothing uploaded</p>
                <dl class="kv hashes">
                  @for (k of hashKeys; track k) {
                    <dt>{{ k.toUpperCase() }}</dt>
                    <dd><span class="mono wrap" [attr.data-testid]="'hash-' + k">{{ h[k] }}</span>
                      <button class="btn icon sm" (click)="copy(h[k])" [attr.aria-label]="'Copy ' + k">⧉</button></dd>
                  }
                </dl>
                <label class="field top">Compare with a known hash
                  <input type="text" [value]="expected()" (input)="expected.set($any($event.target).value)" placeholder="paste a hex digest" /></label>
                @if (expected().trim()) {
                  @if (matchOf(h); as m) { <div class="alert ok small top" data-testid="hash-match">Matches {{ m }}.</div> }
                  @else { <div class="alert danger small top" data-testid="hash-match">No match with any digest above.</div> }
                }
                <p class="muted small top">MD5 and SHA-1 are collision-prone; use SHA-256 for evidence integrity.</p>
              </div>
            } @else { <div class="panel empty muted">Hash any file without uploading it.</div> }
          }
        }
      </section>
    </div>
  `,
  styles: `
    .tabs { margin: 4px 0 6px; flex-wrap: wrap; }
    .grid-side { display: grid; grid-template-columns: minmax(280px, 360px) minmax(0, 1fr); gap: var(--gap); margin-top: 8px; }
    @media (max-width: 960px) { .grid-side { grid-template-columns: 1fr; } }
    .wide { width: 100%; padding: 11px; margin-top: 12px; }
    .top { margin-top: 12px; display: block; }
    .row.top { display: flex; }
    .empty { padding: 40px; text-align: center; }
    .finding { margin-top: 8px; }
    .stats { gap: 18px; margin-bottom: 10px; color: var(--text-1); strong { color: var(--text-0); } }
    .result { display: block; max-width: 100%; max-height: 560px; margin: 8px 0; border: 1px solid var(--line); border-radius: 8px; background: #000; }
    .pixelated { image-rendering: pixelated; }
    figure { margin: 0; }
    .wrap { word-break: break-all; }
    .hashes dd { display: flex; gap: 8px; align-items: center; justify-content: space-between; }
    .sm { padding: 4px 10px; font-size: 12.5px; }
  `,
})
export class Tools {
  private readonly api = inject(ApiService);
  readonly tabs = TOOL_TABS;
  readonly hashKeys: (keyof FileHashes)[] = ['md5', 'sha1', 'sha256', 'sha512'];
  readonly maxBytes = 40 * 1024 * 1024;
  readonly maxAudioBytes = 128 * 1024 * 1024;
  readonly bytes = bytes;
  readonly save = saveBlob;

  readonly tab = signal<ToolTab>('metadata');
  readonly file = signal<File | null>(null);
  readonly fileA = signal<File | null>(null);
  readonly fileB = signal<File | null>(null);
  readonly busy = signal(false);
  readonly problem = signal<Problem | null>(null);

  readonly quality = signal(90);
  readonly channel = signal('R');
  readonly bit = signal(0);
  readonly channels = signal<string[]>(['R', 'G', 'B']);
  readonly expected = signal('');

  readonly meta = signal<MetadataResult | null>(null);
  readonly ela = signal<ElaResult | null>(null);
  readonly plane = signal<BitPlaneResult | null>(null);
  readonly hidden = signal<HiddenResult | null>(null);
  readonly diff = signal<DiffResult | null>(null);
  readonly profile = signal<ProfileResult | null>(null);
  readonly jpegInfo = signal<JpegResult | null>(null);
  readonly spectrum = signal<SpectrumResult | null>(null);
  readonly fftSize = signal(1024);
  readonly hashes = signal<FileHashes | null>(null);
  readonly hashName = signal('');
  readonly hashSize = signal(0);
  readonly scrubbed = signal<{ blob: Blob; name: string; size: number; before: number; removed: string[] } | null>(null);

  blurb(): string { return TOOL_TABS.find((t) => t.id === this.tab())!.blurb; }
  actionLabel(): string {
    return { metadata: 'Inspect', scrub: 'Scrub & download', ela: 'Run ELA', bitplane: 'Render plane',
      hidden: 'Scan', profile: 'Profile file', jpeg: 'Analyse JPEG', spectrum: 'Render spectrogram', diff: 'Compare',
      hashes: 'Compute hashes' }[this.tab()];
  }
  inputLabel(): 'Image' | 'Audio' | 'File' {
    const t = this.tab();
    return t === 'spectrum' ? 'Audio' : t === 'hashes' || t === 'hidden' || t === 'profile' ? 'File' : 'Image';
  }
  acceptFor(): string | null {
    const t = this.tab();
    return t === 'spectrum' ? '.wav,audio/wav,audio/x-wav' : t === 'jpeg' ? '.jpg,.jpeg,image/jpeg' : this.inputLabel() === 'File' ? null : 'image/*';
  }
  ready(): boolean { return this.tab() === 'diff' ? !!this.fileA() && !!this.fileB() : !!this.file(); }

  select(t: ToolTab): void {
    this.tab.set(t);
    this.problem.set(null);
  }
  pick(f: File | null): void {
    this.file.set(f);
    this.problem.set(null);
    this.channels.set(['R', 'G', 'B']);
  }

  findingCls(level: string): string { return FINDING_CLS[level] ?? 'info'; }
  count(o: unknown): number { return o && typeof o === 'object' ? Object.keys(o).length : 0; }
  show(v: unknown): string { return typeof v === 'string' ? v : JSON.stringify(v); }
  hex(n: number): string { return n.toString(16).padStart(6, '0'); }
  trailing(h: HiddenResult): boolean { return h.findings.some((f) => f.where === 'trailing'); }
  matchOf(h: FileHashes): string | null {
    const want = this.expected().trim().toLowerCase();
    return this.hashKeys.find((k) => h[k] === want)?.toUpperCase() ?? null;
  }
  copy(text: string): void { void copyText(text); }

  private form(): FormData {
    const fd = new FormData();
    fd.append('file', this.file()!);
    return fd;
  }

  private done = <T>(set: (v: T) => void) => ({
    next: (v: T) => { set(v); this.busy.set(false); },
    error: (e: unknown) => { this.problem.set(toProblem(e)); this.busy.set(false); },
  });

  async run(): Promise<void> {
    if (!this.ready()) return;
    this.busy.set(true);
    this.problem.set(null);
    const t = this.tab();
    if (t === 'hashes') {
      const f = this.file()!;
      try {
        this.hashes.set(await hashBytes(new Uint8Array(await f.arrayBuffer())));
        this.hashName.set(f.name);
        this.hashSize.set(f.size);
      } catch (e) { this.problem.set(toProblem(e)); }
      this.busy.set(false);
      return;
    }
    if (t === 'metadata') this.api.tool<MetadataResult>('metadata', this.form()).subscribe(this.done((v) => this.meta.set(v)));
    else if (t === 'ela') {
      const fd = this.form();
      fd.append('quality', String(this.quality()));
      this.api.tool<ElaResult>('ela', fd).subscribe(this.done((v) => this.ela.set(v)));
    } else if (t === 'bitplane') {
      const fd = this.form();
      fd.append('channel', this.channel());
      fd.append('bit', String(this.bit()));
      this.api.tool<BitPlaneResult>('bitplane', fd).subscribe(this.done((v: BitPlaneResult) => {
        this.plane.set(v);
        this.channels.set(v.channels);
      }));
    } else if (t === 'profile') this.api.tool<ProfileResult>('profile', this.form()).subscribe(this.done((v) => this.profile.set(v)));
    else if (t === 'jpeg') this.api.tool<JpegResult>('jpeg', this.form()).subscribe(this.done((v) => this.jpegInfo.set(v)));
    else if (t === 'spectrum') {
      const fd = this.form();
      fd.append('fft_size', String(this.fftSize()));
      this.api.tool<SpectrumResult>('spectrogram', fd).subscribe(this.done((v) => this.spectrum.set(v)));
    } else if (t === 'hidden') this.api.tool<HiddenResult>('hidden', this.form()).subscribe(this.done((v) => this.hidden.set(v)));
    else if (t === 'diff') {
      const fd = new FormData();
      fd.append('a', this.fileA()!);
      fd.append('b', this.fileB()!);
      this.api.tool<DiffResult>('diff', fd).subscribe(this.done((v) => this.diff.set(v)));
    } else if (t === 'scrub') {
      const before = this.file()!.size;
      this.api.toolBlob('scrub', this.form()).subscribe({
        next: (r) => {
          const blob = r.body!;
          const name = filenameFrom(r.headers.get('Content-Disposition'), 'clean.png');
          const removed = (r.headers.get('X-Umbra-Removed') ?? '').split('; ').filter((x) => x);
          this.scrubbed.set({ blob, name, size: blob.size, before, removed });
          saveBlob(blob, name);
          this.busy.set(false);
        },
        error: async (e: unknown) => { this.problem.set(await blobProblem(e)); this.busy.set(false); },
      });
    }
  }

  carve(f: HiddenFinding): void {
    const fd = this.form();
    fd.append('offset', String(f.offset));
    fd.append('length', String(f.length));
    this.busy.set(true);
    this.api.toolBlob('carve', fd).subscribe({
      next: (r) => {
        saveBlob(r.body!, filenameFrom(r.headers.get('Content-Disposition'), `carved-${this.hex(f.offset)}.bin`));
        this.busy.set(false);
      },
      error: async (e: unknown) => { this.problem.set(await blobProblem(e)); this.busy.set(false); },
    });
  }
}
