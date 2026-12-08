import { copyText } from './clipboard';

// Plain HTTP on a LAN address: no secure context, so no Clipboard API.
function insecure(): void {
  Object.defineProperty(window, 'isSecureContext', { value: false, configurable: true });
}

describe('copyText', () => {
  afterEach(() => vi.restoreAllMocks());

  it('falls back to execCommand when the Clipboard API is unavailable (plain HTTP)', async () => {
    insecure();
    let copied = '';
    (document as any).execCommand = vi.fn(() => {
      copied = (document.activeElement as HTMLTextAreaElement | null)?.value
        ?? document.querySelector('textarea')?.value ?? '';
      return true;
    });
    const text = 'Hi​‌‍there';
    expect(await copyText(text)).toBe(true);
    expect(copied).toBe(text); // zero-width characters are copied intact
    expect(document.querySelector('textarea')).toBeNull(); // helper cleans up
  });

  it('reports failure instead of pretending to copy', async () => {
    insecure();
    (document as any).execCommand = vi.fn(() => false);
    expect(await copyText('x')).toBe(false);
  });
});
