import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import {
  AlgorithmInfo, AuditEntry, ModelCard, ChainVerification, CompareResponse, EmbedResponse, ExtractResponse, Operation, Page, User,
} from './models';

const API = '/api/v1';

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  csrf(): Observable<{ csrfToken: string }> {
    return this.http.get<{ csrfToken: string }>(`${API}/auth/csrf`);
  }
  login(username: string, password: string): Observable<User> {
    return this.http.post<User>(`${API}/auth/login`, { username, password });
  }
  logout(): Observable<void> {
    return this.http.post<void>(`${API}/auth/logout`, {});
  }
  me(): Observable<User> {
    return this.http.get<User>(`${API}/auth/me`);
  }

  algorithms(): Observable<{ algorithms: AlgorithmInfo[] }> {
    return this.http.get<{ algorithms: AlgorithmInfo[] }>(`${API}/algorithms`);
  }

  capacity(form: FormData, media: 'image' | 'audio' = 'image'): Observable<any> {
    return this.http.post(`${API}/stego/${media}/capacity`, form);
  }
  compare(form: FormData): Observable<CompareResponse> {
    return this.http.post<CompareResponse>(`${API}/stego/image/compare`, form);
  }

  embed(form: FormData, media: 'image' | 'audio' = 'image'): Observable<EmbedResponse> {
    return this.http.post<EmbedResponse>(`${API}/stego/${media}/embed`, form);
  }
  extract(form: FormData, media: 'image' | 'audio' = 'image'): Observable<ExtractResponse> {
    return this.http.post<ExtractResponse>(`${API}/stego/${media}/extract`, form);
  }

  /** Queue steganalysis; returns the QUEUED operation (202). Poll operation(id) for the result. */
  analyze(form: FormData, media: 'image' | 'audio'): Observable<Operation> {
    return this.http.post<Operation>(`${API}/analysis/${media}`, form);
  }

  robustnessOptions(): Observable<{ attacks: { id: string; label: string }[]; ecc_levels: { id: string; parity_bytes: number }[] }> {
    return this.http.get<{ attacks: { id: string; label: string }[]; ecc_levels: { id: string; parity_bytes: number }[] }>(
      `${API}/stego/robustness/options`);
  }
  /** Queue a robustness matrix; returns the QUEUED operation (202). */
  robustness(form: FormData): Observable<Operation> {
    return this.http.post<Operation>(`${API}/stego/image/robustness`, form);
  }

  mlModels(): Observable<{ default: string; models: ModelCard[] }> {
    return this.http.get<{ default: string; models: ModelCard[] }>(`${API}/ml/models`);
  }
  /** Queue ML classification; returns the QUEUED operation (202). */
  classify(form: FormData): Observable<Operation> {
    return this.http.post<Operation>(`${API}/ml/classify`, form);
  }

  operations(params: Record<string, string> = {}, cursorUrl?: string): Observable<Page<Operation>> {
    if (cursorUrl) return this.http.get<Page<Operation>>(this.relative(cursorUrl));
    return this.http.get<Page<Operation>>(`${API}/operations`, { params: new HttpParams({ fromObject: params }) });
  }
  operation(id: string): Observable<Operation> {
    return this.http.get<Operation>(`${API}/operations/${id}`);
  }

  fileBlob(id: string): Observable<Blob> {
    return this.http.get(`${API}/files/${id}/download`, { responseType: 'blob' });
  }
  downloadUrl(id: string): string {
    return `${API}/files/${id}/download`;
  }

  audit(params: Record<string, string> = {}, cursorUrl?: string): Observable<Page<AuditEntry>> {
    if (cursorUrl) return this.http.get<Page<AuditEntry>>(this.relative(cursorUrl));
    return this.http.get<Page<AuditEntry>>(`${API}/audit`, { params: new HttpParams({ fromObject: params }) });
  }
  verifyAudit(): Observable<ChainVerification> {
    return this.http.get<ChainVerification>(`${API}/audit/verify`);
  }

  /** Cursor links come back absolute; keep requests same-origin. */
  relative(url: string): string {
    try {
      const u = new URL(url, window.location.origin);
      return u.pathname + u.search;
    } catch {
      return url;
    }
  }
}
