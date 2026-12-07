import { Component, inject, input, signal } from '@angular/core';
import { ApiService } from '../core/api.service';
import { blobProblem, problemMessages } from '../core/problem';
import { filenameFrom, saveBlob } from './download';
import { Icon } from './icon';

/** Downloads a server-side CSV export with the page's current filters. */
@Component({
  selector: 'app-export-button',
  imports: [Icon],
  template: `
    <button class="btn outline" type="button" (click)="run()" [disabled]="busy()" [attr.data-testid]="testId()">
      <app-icon name="download" [size]="16" />{{ busy() ? 'Exporting…' : label() }}</button>
    @if (note()) { <span class="muted small note" role="status">{{ note() }}</span> }
  `,
  styles: `:host { display: inline-flex; align-items: center; gap: 10px; } .note { max-width: 260px; }`,
})
export class ExportButton {
  private readonly api = inject(ApiService);
  readonly path = input.required<string>();
  readonly params = input<Record<string, string>>({});
  readonly label = input('Export CSV');
  readonly testId = input('export-csv');
  readonly busy = signal(false);
  readonly note = signal('');

  run(): void {
    this.busy.set(true);
    this.note.set('');
    this.api.exportCsv(this.path(), this.params()).subscribe({
      next: (r) => {
        saveBlob(r.body!, filenameFrom(r.headers.get('Content-Disposition'), 'umbra-export.csv'));
        const rows = r.headers.get('X-Umbra-Rows');
        this.note.set(r.headers.get('X-Umbra-Truncated') === 'true'
          ? `Exported the first ${rows} rows; narrow the filters for the rest.`
          : `${rows} row${rows === '1' ? '' : 's'} exported.`);
        this.busy.set(false);
      },
      error: async (e: unknown) => {
        const p = await blobProblem(e);
        this.note.set([p.title, ...problemMessages(p)].join(' '));
        this.busy.set(false);
      },
    });
  }
}
