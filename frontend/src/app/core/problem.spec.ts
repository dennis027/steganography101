import { HttpErrorResponse } from '@angular/common/http';
import { problemMessages, toProblem } from './problem';

describe('toProblem', () => {
  it('passes through RFC 7807 bodies', () => {
    const p = toProblem(new HttpErrorResponse({ status: 422, error: { code: 'CAPACITY_EXCEEDED', title: 't', detail: 'd', status: 422, type: 'x' } }));
    expect(p.code).toBe('CAPACITY_EXCEEDED');
  });
  it('maps network failures', () => {
    expect(toProblem(new HttpErrorResponse({ status: 0 })).code).toBe('NETWORK_ERROR');
  });
  it('maps nginx 413 without a JSON body', () => {
    expect(toProblem(new HttpErrorResponse({ status: 413, error: '<html>' })).code).toBe('PAYLOAD_TOO_LARGE');
  });
});

describe('problemMessages', () => {
  it('flattens nested DRF validation errors', () => {
    const msgs = problemMessages({ type: '', title: '', status: 400, code: 'VALIDATION_ERROR', detail: '',
      errors: { password: ['Too short.'], non_field_errors: ['Provide one of text or file.'] } });
    expect(msgs).toEqual(['password: Too short.', 'Provide one of text or file.']);
  });
});
