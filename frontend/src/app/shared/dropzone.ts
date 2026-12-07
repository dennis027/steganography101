import { DecimalPipe } from '@angular/common';
import { Component, input, output, signal } from '@angular/core';

/** Drag-and-drop file picker. Client checks are advisory; the server is authoritative. */
@Component({
  selector: 'app-dropzone',
  template: `
    <div class="dz" [class.over]="over()" [class.has]="!!file()"
         role="button" tabindex="0" [attr.aria-label]="label()"
         (click)="picker.click()"
         (keydown.enter)="picker.click()" (keydown.space)="picker.click()"
         (dragover)="$event.preventDefault(); over.set(true)" (dragleave)="over.set(false)"
         (drop)="onDrop($event)">
      <input #picker type="file" class="sr-only" [attr.accept]="accept()" (change)="onPick($event)" />
      @if (file(); as f) {
        <div class="name">{{ f.name }}</div>
        <div class="muted small mono">{{ f.size | number }} bytes · {{ f.type || 'unknown type' }}</div>
        <div class="muted small">Click or drop to replace</div>
      } @else {
        <div class="icon" aria-hidden="true">⇪</div>
        <div>{{ label() }}</div>
        <div class="muted small">{{ hint() }}</div>
      }
    </div>
    @if (error()) { <div class="alert warn small" role="alert">{{ error() }}</div> }
  `,
  styles: `
    .dz { border: 1.5px dashed var(--line-strong); border-radius: var(--radius-lg); padding: 22px;
      text-align: center; cursor: pointer; background: var(--bg-0); transition: border-color .15s, background .15s; }
    .dz:hover, .dz.over { border-color: var(--accent); background: rgba(76,194,255,.05); }
    .dz.has { border-style: solid; }
    .icon { font-size: 26px; color: var(--accent); }
    .name { font-weight: 600; word-break: break-all; }
    .alert { margin-top: 8px; }
  `,
  imports: [DecimalPipe],
})
export class Dropzone {
  readonly label = input('Drop a file here or click to browse');
  readonly hint = input('');
  readonly accept = input<string | null>(null);
  readonly maxBytes = input<number | null>(null);
  readonly fileChange = output<File | null>();

  protected readonly over = signal(false);
  protected readonly file = signal<File | null>(null);
  protected readonly error = signal('');

  protected onDrop(ev: DragEvent): void {
    ev.preventDefault();
    this.over.set(false);
    this.set(ev.dataTransfer?.files?.[0] ?? null);
  }

  protected onPick(ev: Event): void {
    const el = ev.target as HTMLInputElement;
    this.set(el.files?.[0] ?? null);
    el.value = '';
  }

  reset(): void {
    this.file.set(null);
    this.error.set('');
  }

  private set(f: File | null): void {
    this.error.set('');
    const max = this.maxBytes();
    if (f && max && f.size > max) {
      this.error.set(`File is larger than the ${Math.round(max / 1048576)} MB limit.`);
      f = null;
    }
    this.file.set(f);
    this.fileChange.emit(f);
  }
}
